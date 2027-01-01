"""Поручения по расписанию и «наблюдатели».

«Каждый день в 21:00 рассказывай итоги дня клиники», «по будням в 8:00 — утренний брифинг»,
«каждые 30 минут с 9 до 20 проверяй, нет ли отмен на завтра, и скажи, если есть».
Поручение выполняет отдельный «мозг» без вас (опасные действия ему недоступны) — результат Джарвис скажет голосом,
а если вас нет у компьютера или сейчас ночь (23–7) — пришлёт в Телеграм-бота.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import json
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

NAME = "routines"
DESCRIPTION = (
    "поручения по расписанию и наблюдатели (Джарвис сам выполняет задачу в нужное время, без пользователя). "
    "Аргумент через «|»: add | расписание | что сделать (полная самостоятельная инструкция) | короткое название — "
    "создать. Расписание: daily ЧЧ:ММ; weekdays ЧЧ:ММ (пн–пт); weekly пн,пт ЧЧ:ММ; once ГГГГ-ММ-ДД ЧЧ:ММ; "
    "every 30m или every 2h (наблюдатель, не чаще 15 минут), можно с окном: every 30m 09:00-20:00. "
    "Для наблюдателя в инструкции напиши условие и «если условие не выполнено — ничего не сообщай». "
    "add_browser | расписание | задача для браузера (полная инструкция: какие сайты открыть, что найти и сравнить, что "
    "сообщить; «если ничего нового — ничего не сообщай») | короткое название — регулярное задание ВСТРОЕННОМУ БРАУЗЕРУ "
    "(цены у поставщиков, отзывы и рейтинг на ПроДокторов/2ГИС, сайты конкурентов); выполняет агент браузера "
    "(DeepSeek по умолчанию), итог — голосом или в Телеграм. "
    "list — список поручений; delete | номер или слова — удалить; pause | номер — приостановить; resume | номер — "
    "возобновить; run | номер — выполнить сейчас."
)
EXAMPLE = "[[routines: add | daily 21:00 | Расскажи итоги дня клиники из 1С: выручка, приёмы, неявки, что важно | Итоги дня]]"

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "routines.json"
LOG = ROOT / "data" / "routines_log.json"
LOCK = threading.Lock()
RUN_LOCK = threading.Lock()
CTX: dict = {}
DAYS = {"пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6,
        "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
DAYS_SAY = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]


def _load() -> list[dict]:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list[dict]):
    FILE.parent.mkdir(exist_ok=True)
    safe_io.write_text(FILE, json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ расписание
def parse_schedule(s: str) -> dict:
    t = s.strip().lower().replace("–", "-")
    m = re.fullmatch(r"(daily|weekdays|ежедневно|по будням)\s+(\d{1,2}):(\d{2})", t)
    if m:
        days = list(range(7)) if m.group(1) in ("daily", "ежедневно") else list(range(5))
        return {"kind": "at", "days": days, "time": f"{int(m.group(2)):02d}:{m.group(3)}"}
    m = re.fullmatch(r"weekly\s+([a-zа-я, ]+?)\s+(\d{1,2}):(\d{2})", t)
    if m:
        days = sorted({DAYS[d] for d in re.findall(r"[a-zа-я]+", m.group(1)) if d in DAYS})
        if not days:
            raise ValueError("дни")
        return {"kind": "at", "days": days, "time": f"{int(m.group(2)):02d}:{m.group(3)}"}
    m = re.fullmatch(r"once\s+(\d{4}-\d{2}-\d{2})[ t](\d{1,2}):(\d{2})", t)
    if m:
        return {"kind": "once", "at": f"{m.group(1)} {int(m.group(2)):02d}:{m.group(3)}"}
    m = re.fullmatch(r"every\s+(\d+)\s*(m|min|мин|h|ч)\w*(?:\s+(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2}))?", t)
    if m:
        mins = int(m.group(1)) * (60 if m.group(2) in ("h", "ч") else 1)
        sch = {"kind": "every", "minutes": max(15, mins)}
        if m.group(3):
            sch["window"] = [f"{int(m.group(3)):02d}:{m.group(4)}", f"{int(m.group(5)):02d}:{m.group(6)}"]
        return sch
    raise ValueError("расписание")


def next_run(sch: dict, after: datetime) -> datetime | None:
    if sch["kind"] == "once":
        at = datetime.strptime(sch["at"], "%Y-%m-%d %H:%M")
        return at if at > after else None
    if sch["kind"] == "at":
        hh, mm = map(int, sch["time"].split(":"))
        for i in range(0, 8):
            d = (after + timedelta(days=i)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if d > after and d.weekday() in sch["days"]:
                return d
        return None
    if sch["kind"] == "every":
        cand = after + timedelta(minutes=sch["minutes"])
        if "window" in sch:
            a, b = (datetime.strptime(x, "%H:%M").time() for x in sch["window"])
            if not (a <= cand.time() <= b):
                start = cand.replace(hour=a.hour, minute=a.minute, second=0, microsecond=0)
                if cand.time() > b:
                    start += timedelta(days=1)
                cand = start
        return cand
    return None


def describe(sch: dict) -> str:
    if sch["kind"] == "once":
        at = datetime.strptime(sch["at"], "%Y-%m-%d %H:%M")
        return f"{at:%d.%m} в {at:%H:%M}"
    if sch["kind"] == "at":
        days = sch["days"]
        when = ("каждый день" if len(days) == 7 else "по будням" if days == list(range(5))
                else "по " + ", ".join(DAYS_SAY[d] for d in days))
        return f"{when} в {sch['time']}"
    m = sch["minutes"]
    every = f"каждые {m // 60} ч" if m % 60 == 0 else f"каждые {m} мин"
    if "window" in sch:
        every += f" с {sch['window'][0]} до {sch['window'][1]}"
    return every


# ------------------------------------------------------------------ выполнение
def _quiet(now: datetime, ctx) -> bool:
    q = (ctx["config"].get("routines") or {}).get("quiet_hours", [23, 7])
    a, b = int(q[0]), int(q[1])
    return now.hour >= a or now.hour < b if a > b else a <= now.hour < b


def _deliver(ctx, title: str, text: str):
    now = datetime.now()
    st = (ctx.get("ui_state") or (lambda: {}))()
    at_pc = time.time() - float(st.get("at") or 0) < 60
    tg = (ctx.get("plugins") or {}).get("tgbot")
    msg = f"{title}: {text}" if title else text
    if at_pc and not _quiet(now, ctx):
        ctx["core"].events.say(text)           # голосом; Телеграм-бот продублирует сам, если вы недавно ему писали
    elif tg and tg.configured():
        tg.send("🗓 " + msg)
    else:
        ctx["core"].events.say(text, voice=not _quiet(now, ctx))
    try:
        log = json.loads(LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log = []
    log = (log + [{"t": time.time(), "title": title, "text": text}])[-50:]
    safe_io.write_text(LOG, json.dumps(log, ensure_ascii=False), encoding="utf-8")


_RT = threading.local()                 # какое поручение выполняется в этом потоке (для действия agent, 16.12.2026)


def current() -> dict | None:
    """Поручение, которое сейчас выполняется в этом потоке, — его завёл сам пользователь (plugins/agent_task.py)."""
    it = getattr(_RT, "item", None)
    if it is not None:
        _RT.agent = True
    return it


def agent_done(item: dict, job: dict):
    """Агент закончил задачу, которую запустило поручение: итог — голосом, в Телеграм или пушем (как у поручений)."""
    res = str(job.get("result") or "").strip()
    ok = bool(job.get("ok", True)) and job.get("status") != "error"
    if ok and (not res or re.fullmatch(r"\W*ничего\W*", res, re.I)):
        print(f"[поручения] {item['title']}: агенту сообщать нечего")
        return
    if not ok:
        res = "агент не справился: " + res
    try:
        _deliver(CTX, item["title"], res[:1500])
    except Exception as e:  # noqa: BLE001
        print(f"[поручения] итог агента не доставлен: {e}")


def execute(item: dict, ctx: dict, manual: bool = False):
    with RUN_LOCK:
        print(f"[поручения] выполняю: {item['title']}")
        _RT.item, _RT.agent = item, False
        try:
            text = (run_browser(item, ctx) if item.get("kind") == "browser"
                    else ctx["run_task"](item["task"], item["title"]))
        except Exception as e:  # noqa: BLE001
            print(f"[поручения] ошибка: {e}")
            text = f"не получилось выполнить поручение ({type(e).__name__})."
        finally:
            started_agent = bool(getattr(_RT, "agent", False))
            _RT.item, _RT.agent = None, False
        if started_agent and item.get("kind") != "browser":
            print(f"[поручения] «{item['title']}» передано агенту — итог придёт от него")
            return
        if not text:
            if manual:
                _deliver(ctx, item["title"], "проверил — сообщать нечего.")
            return
        norm = re.sub(r"\W+", " ", text.lower()).strip()
        if item["schedule"]["kind"] == "every" and not manual:   # наблюдатель не повторяет одно и то же
            if norm == item.get("last_text") and time.time() - item.get("last_said", 0) < 86400:
                return
        with LOCK:
            items = _load()
            for it in items:
                if it["id"] == item["id"]:
                    it["last_text"], it["last_said"] = norm, time.time()
            _save(items)
        _deliver(ctx, item["title"], text)


BROWSER_NOTE = ("Это регулярное задание по расписанию, пользователя рядом нет — ничего не покупай, не отправляй и не "
                "заполняй формы; только смотри, читай и сравнивай. Итог — коротко (до 10 строк), со ссылками на источники. "
                "Если по условию задачи сообщать нечего — итог ровно: НИЧЕГО.")


def run_browser(item: dict, ctx: dict) -> str:
    """Задание встроенному браузеру: агент браузера (выбран в окне браузера), ждём итог до 25 минут."""
    import agent
    import browser_core
    for _ in range(60):                       # агент занят другой задачей — подождём до 10 минут
        if not agent.busy():
            break
        time.sleep(10)
    else:
        return "агент был занят другой задачей — задание браузеру пропущено, попробую в следующий раз."
    config = dict(ctx.get("config") or {})
    eng = browser_core.settings()["engine"]
    done = threading.Event()
    browser_core.BR.quiet += 1                # окно пользователя в режим браузера само не переключаем
    try:
        return _run_browser(item, ctx, config, eng, done, agent)
    finally:
        browser_core.BR.quiet -= 1


def _run_browser(item, ctx, config, eng, done, agent) -> str:
    job = agent.start(item["task"] + "\n\n" + BROWSER_NOTE, ctx.get("brain"), config, on_done=lambda j: done.set(),
                      source="расписание", engine=eng, browser=True)
    done.wait(25 * 60)
    if job.get("status") == "running":
        agent.stop(job["id"])
        return "задание браузеру не уложилось в 25 минут — остановил."
    res = (job.get("result") or "").strip()
    if not res or re.fullmatch(r"\W*ничего\W*", res, re.I):
        return ""
    return res


def _loop():
    while True:
        try:
            now = datetime.now()
            due = []
            with LOCK:
                items = _load()
                changed = False
                for it in items:
                    if not it.get("enabled", True):
                        continue
                    nxt = datetime.fromisoformat(it["next"]) if it.get("next") else None
                    if nxt is None:
                        continue
                    if nxt <= now:
                        if now - nxt < timedelta(hours=2) or it["schedule"]["kind"] == "once":
                            due.append(dict(it))
                        nr = next_run(it["schedule"], now)
                        it["next"] = nr.isoformat(timespec="minutes") if nr else None
                        it["last_run"] = now.isoformat(timespec="minutes")
                        if it["schedule"]["kind"] == "once":
                            it["enabled"] = False
                        changed = True
                if changed:
                    _save(items)
            for it in due:
                threading.Thread(target=execute, args=(it, CTX), daemon=True).start()
        except Exception as e:  # noqa: BLE001
            print(f"[поручения] {e}")
        time.sleep(20)


def start(ctx: dict):
    CTX.update(ctx)
    threading.Thread(target=_loop, daemon=True).start()


# ------------------------------------------------------------------ команды
def _pick(items: list[dict], ref: str) -> dict | None:
    ref = ref.strip().lower()
    if ref.isdigit() and 1 <= int(ref) <= len(items):
        return items[int(ref) - 1]
    words = [w[:5] for w in re.findall(r"\w+", ref) if len(w) > 2]
    for it in items:
        text = (it["title"] + " " + it["task"]).lower()
        if words and all(w in text for w in words):
            return it
    return None


def run(arg: str, ctx: dict):
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()
    with LOCK:
        items = _load()
        if cmd in ("add", "add_browser") and len(parts) >= 3:
            try:
                sch = parse_schedule(parts[1])
            except ValueError:
                return "Не понял расписание поручения."
            nr = next_run(sch, datetime.now())
            if not nr:
                return "Это время уже прошло."
            title = parts[3] if len(parts) > 3 and parts[3] else parts[2][:40]
            items.append({"id": uuid.uuid4().hex[:8], "title": title[:60], "task": parts[2][:2000], "schedule": sch,
                          "enabled": True, "next": nr.isoformat(timespec="minutes"),
                          "created": datetime.now().isoformat(timespec="minutes"),
                          **({"kind": "browser"} if cmd == "add_browser" else {})})
            _save(items)
            tg = (ctx.get("plugins") or {}).get("tgbot")
            extra = "" if (tg and tg.configured()) else " Если меня не будет слышно, результат останется в ленте."
            return f"Запомнил поручение «{title}»: {describe(sch)}. Первый раз — {nr:%d.%m в %H:%M}.{extra}"
        if cmd == "list":
            if not items:
                return "Поручений по расписанию нет."
            return "Поручения: " + "; ".join(
                f"{i} — {it['title']}, {describe(it['schedule'])}" + ("" if it.get("enabled", True) else " (на паузе)")
                for i, it in enumerate(items, 1)) + "."
        if cmd in ("delete", "pause", "resume", "run") and len(parts) > 1:
            it = _pick(items, parts[1])
            if not it:
                return "Не нашёл такое поручение. Скажите «список поручений»."
            if cmd == "delete":
                items.remove(it)
                _save(items)
                return f"Удалил поручение «{it['title']}»."
            if cmd == "pause":
                it["enabled"] = False
                _save(items)
                return f"Поручение «{it['title']}» на паузе."
            if cmd == "resume":
                it["enabled"] = True
                nr = next_run(it["schedule"], datetime.now())
                it["next"] = nr.isoformat(timespec="minutes") if nr else None
                _save(items)
                return f"Поручение «{it['title']}» снова работает."
            threading.Thread(target=execute, args=(dict(it), ctx, True), daemon=True).start()
            return f"Выполняю «{it['title']}», скажу результат."
    return "Не понял, что сделать с поручениями."
