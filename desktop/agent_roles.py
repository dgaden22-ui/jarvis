"""Именованные агенты Джарвиса: исследователь, разработчик и любые другие.

Агент — это роль: своя инструкция, свои права и свой способ отчитаться. Роли лежат в папке agents\\*.md
(по файлу на агента; как добавить своего — см. agents\\_КАК ДОБАВИТЬ АГЕНТА.md).

Что умеет этот модуль:
  • запустить агента сейчас — он работает в фоне, Джарвис остаётся свободен;
  • поставить задачу в ночную очередь — агент сделает её, пока вы спите (после «Джарвис, я спать» или в ночные
    часы), и к утру отчёт будет в чате и в папке «Документы → Отчёты Джарвиса»;
  • 31.12.2026: ночью готовый отчёт ждёт утра молча (data/agents/morning.json) и приходит, когда кончились тихие
    часы (alerts.quiet_hours) и режим сна; голосом — когда вы сели за компьютер. Сбой — повтор через 10 минут, третья
    попытка другим поиском (DeepSeek + Яндекс). Не успел за ночь — доделывает днём. Ссылки в отчёте проверяются;
  • хранить отчёты и показывать их по просьбе.

Задачу агенту может дать только сам пользователь — из окна Джарвиса или из приложения на телефоне.
Одновременно работает один агент (общая очередь с «Джарвис, агент: …»).

Настройки — config.json → "agents" (всё необязательно):
  "night_from": "00:30", "night_to": "06:30"   — ночные часы, когда выполняется очередь
  "on_sleep": true                             — начинать очередь через 5 минут после «я спать»
  "reports_dir": "…"                           — куда класть отчёты (по умолчанию Документы\\Отчёты Джарвиса)
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import agent

ROOT = Path(__file__).resolve().parent
ROLES_DIR = ROOT / "agents"
DATA = ROOT / "data" / "agents"
QUEUE = DATA / "queue.json"
HISTORY = DATA / "history.json"
RUNNING = DATA / "running.json"         # задача из очереди, которая сейчас выполняется (на случай перезапуска)
MORNING = DATA / "morning.json"         # готовые ночью отчёты: ждут утра, чтобы не разбудить
WORK = DATA / "work"                    # рабочая папка агентов без доступа к компьютеру (пустая)

ACCESS_TOOLS = {"web": "WebSearch,WebFetch", "none": ""}    # full — полный доступ, как у «агента»
CTX: dict = {}
_lock = threading.RLock()
_started = False
_last_start = 0.0
_drain = False                          # «выполни очередь сейчас»: не ждать ночи, пока очередь не опустеет
_pause_until = 0.0                      # лимит подписки исчерпан — очередь ждёт
LIMIT_RE = re.compile(r"usage limit|session limit|weekly limit|rate limit|limit reached|hit your limit|overloaded|лимит", re.I)
MAX_TRIES = 3                           # сколько раз пробуем задачу из очереди
RETRY_SEC = 10 * 60
VOICE_HOURS = 6                         # сколько ждём, пока вы сядете за компьютер, чтобы сказать про отчёт вслух


# ------------------------------------------------------------------ роли
def _parse_role(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    head, sep, body = text.partition("\n---")
    if not sep:
        return None
    meta = {}
    for line in head.splitlines():
        line = line.split("#", 1)[0]
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    body = body.lstrip("-").strip()
    access = meta.get("access", "web").lower()
    if access not in ("web", "none", "full"):
        access = "web"
    try:
        minutes = max(5.0, min(180.0, float(meta.get("max_minutes", 45))))
    except ValueError:
        minutes = 45.0
    names = [n.strip().lower() for n in meta.get("names", "").split(",") if n.strip()]
    return {"name": path.stem.lower(), "title": meta.get("title") or path.stem, "names": names,
            "about": meta.get("about", ""), "access": access, "model": meta.get("model", "sonnet"),
            "max_minutes": minutes, "report": meta.get("report", "yes").lower() in ("yes", "да", "true", "1"),
            "prompt": body}


def roles() -> dict[str, dict]:
    out = {}
    if ROLES_DIR.is_dir():
        for f in sorted(ROLES_DIR.glob("*.md")):
            if f.name.startswith("_"):
                continue
            r = _parse_role(f)
            if r and r["prompt"]:
                out[r["name"]] = r
    return out


def find_role(ref: str) -> dict | None:
    ref = (ref or "").strip().lower().replace("ё", "е")
    rs = roles()
    if ref in rs:
        return rs[ref]
    for r in rs.values():
        keys = [r["title"].lower().replace("ё", "е")] + [n.replace("ё", "е") for n in r["names"]]
        if any(ref == k or (len(ref) > 4 and (k.startswith(ref[:6]) or ref.startswith(k[:6]))) for k in keys):
            return r
    return None


def _profile(role: dict) -> dict:
    prompt = role["prompt"]
    p = {"name": role["name"], "title": role["title"], "model": role["model"], "max_minutes": role["max_minutes"]}
    if role["access"] == "full":
        p["prompt"] = agent.PROMPT + "\n" + prompt          # те же правила, что у обычного агента, плюс правила роли
    else:
        WORK.mkdir(parents=True, exist_ok=True)
        p.update(prompt=prompt, tools=ACCESS_TOOLS[role["access"]], cwd=str(WORK))
    return p


# ------------------------------------------------------------------ хранение
def _read(path: Path) -> list:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _write(path: Path, items: list):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _cfg() -> dict:
    return (CTX.get("config") or {}).get("agents") or {}


def _tz():
    """Пояс пользователь. Часы Windows не годятся: 31.12.2026 на ПК стояло время Сингапура (+3 ч), «утро» пришло бы в 4 ночи."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(str((CTX.get("config") or {}).get("timezone") or "Asia/Yekaterinburg"))
    except Exception:  # noqa: BLE001
        return timezone(timedelta(hours=5))


def _now() -> datetime:
    return datetime.now(_tz()).replace(tzinfo=None)


def reports_dir() -> Path:
    d = _cfg().get("reports_dir")
    return Path(d) if d else Path.home() / "Documents" / "Отчёты Джарвиса"


def queue() -> list[dict]:
    return _read(QUEUE)


def history(n: int = 10) -> list[dict]:
    return list(reversed(_read(HISTORY)))[:n]


def topic_of(task: str) -> str:
    t = re.sub(r"\s+", " ", task).strip()
    first = re.split(r"(?<=[.!?;])\s", t, maxsplit=1)[0]
    return (first if len(first) <= 70 else first[:67].rsplit(" ", 1)[0] + "…").rstrip(".:;")


# ------------------------------------------------------------------ запуск
def _task_text(role: dict, task: str) -> str:
    return f"Сегодня {_now():%d.%m.%Y, %H:%M}.\n\nЗадача:\n{task.strip()}"


def run_now(role: dict, task: str, source: str = "окно", queued: dict | None = None, engine: str | None = None) -> dict:
    """Запустить агента сейчас. Бросает RuntimeError с понятным текстом, если нельзя."""
    global _last_start
    brain, config = CTX.get("brain"), CTX.get("config") or {}
    if brain is None:
        raise RuntimeError("агенты ещё не запущены — перезапустите Джарвиса")
    prof = _profile(role)
    prof.update(role=role, task=task.strip(), queued=queued)     # чтобы _done знал, чья это задача
    try:
        job = agent.start(_task_text(role, task), brain, config, on_done=_done, source=source, profile=prof,
                          engine=engine, request=task.strip())     # request: иначе заголовком стала бы последняя реплика
    except TypeError:
        raise RuntimeError("чтобы агенты заработали, Джарвиса нужно перезапустить — скажите «Джарвис, перезапустись»")
    _last_start = time.time()
    return job


def drain(on: bool = True):
    """Выполнять очередь, не дожидаясь ночи (пока не опустеет)."""
    global _drain
    _drain = on


def enqueue(role: dict, task: str, source: str = "окно") -> int:
    with _lock:
        items = queue()
        items.append({"id": f"q{int(time.time() * 1000)}", "role": role["name"], "task": task.strip()[:6000],
                      "source": source, "added": time.time()})
        _write(QUEUE, items)
        return len(items)


def cancel(ref: str) -> dict | None:
    with _lock:
        items = queue()
        ref = ref.strip().lower()
        pick = None
        if ref.isdigit() and 1 <= int(ref) <= len(items):
            pick = items[int(ref) - 1]
        elif ref in ("all", "все", "всё"):
            _write(QUEUE, [])
            return {"task": "вся очередь", "all": len(items)}
        else:
            words = [w[:5] for w in re.findall(r"\w+", ref) if len(w) > 2]
            pick = next((it for it in items if words and all(w in it["task"].lower() for w in words)), None)
        if pick:
            items.remove(pick)
            _write(QUEUE, items)
        return pick


def _short(text: str) -> str:
    """Первые фразы отчёта — для голоса."""
    for para in re.split(r"\n\s*\n", text.strip()):
        p = para.strip()
        if not p or p.startswith(("#", "|", "```", "---")):
            continue
        p = re.sub(r"^\**(краткий\s+)?вывод\**\s*[:.—-]\s*", "", p, flags=re.I)
        p = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", p)
        p = re.sub(r"[*_`#>]+", "", p).replace("\n", " ").strip()
        if len(p) < 15:
            continue
        sents = re.split(r"(?<=[.!?])\s+", p)
        out = ""
        for s in sents[:3]:
            if len(out) + len(s) > 320:
                break
            out = (out + " " + s).strip()
        return out or p[:300]
    return ""


def _save_report(role: dict, task: str, text: str, path: Path | None = None) -> Path | None:
    """path — переписать уже сохранённый отчёт (после проверки ссылок)."""
    try:
        d = reports_dir()
        d.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", topic_of(task)).strip(" .…")[:60] or "отчёт"
        path = path or d / f"{_now():%Y-%m-%d %H-%M} {slug}.md"
        path.write_text(f"<!-- {role['title']} · {_now():%d.%m.%Y %H:%M}\nЗадача: {task.strip()}\n-->\n\n"
                        f"{text.strip()}\n", encoding="utf-8")
        return path
    except OSError as e:
        print(f"[агенты] отчёт не сохранился: {e}")
        return None


_URL = re.compile(r"https?://(?:[^\s<>\"'()\]]|\([^\s()]*\))+")       # скобки внутри адреса (Википедия) — часть адреса


def _url_state(url: str) -> str:
    """ok | dead (страницы или сайта точно нет) | unknown (сайт не ответил или не пускает программы — это не ошибка)."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    try:
        host = urlsplit(url).hostname or ""
        ip = ipaddress.ip_address(socket.getaddrinfo(host, None)[0][4][0])
        if not ip.is_global:                    # адреса домашней сети из отчёта не трогаем
            return "unknown"
    except socket.gaierror as e:
        return "dead" if e.errno in (socket.EAI_NONAME, 11001) else "unknown"
    except (OSError, ValueError, UnicodeError):
        return "unknown"
    try:
        import httpx
        import web_tools
        with httpx.stream("GET", url, headers=web_tools.UA, timeout=12, follow_redirects=False) as r:
            return "dead" if r.status_code in (404, 410) else "ok"
    except Exception:  # noqa: BLE001
        return "unknown"


def check_links(text: str) -> tuple[str, int, int]:
    """Проверить ссылки отчёта → (текст с пометками у мёртвых, всего ссылок, мёртвых)."""
    from concurrent.futures import ThreadPoolExecutor
    urls = list(dict.fromkeys(u.rstrip(".,;:!?*_") for u in _URL.findall(text)))
    if not urls:
        return text, 0, 0
    with ThreadPoolExecutor(8) as ex:
        states = dict(zip(urls[:60], ex.map(_url_state, urls[:60])))
    dead = [u for u, st in states.items() if st == "dead"]
    if dead and len(dead) == len(states):       # «мертвы» все сразу — это пропала сеть, а не ссылки
        return text, len(urls), 0
    for u in dead:
        text = re.sub(re.escape(u) + r"(?![\w/?&=%#-])\)?", lambda m: m.group(0) + " (ссылка не открылась)", text)
    return text, len(urls), len(dead)


def _weak(role: dict, job: dict, text: str) -> str:
    """Почему это не отчёт, хотя агент сказал «готово»; пусто — отчёт годится."""
    if role.get("access") != "web" or not role.get("report"):
        return ""
    if len(text) < 300:
        return "агент закончил без отчёта"
    if not any(str(x).startswith(("▸ Ищу в интернете", "▸ Открываю")) for x in job.get("steps") or []):
        return "агент не искал в интернете"
    if not _URL.search(text):
        return "в отчёте нет источников"
    return ""


def _quiet() -> bool:
    """Сейчас молчим: вы сказали «я спать» или идут тихие часы. Встали раньше и уже за компьютером — не молчим."""
    now = _now()
    try:
        import sleep_mode
        if sleep_mode.active():
            return True
        since = float(sleep_mode.STATE.get("since") or 0)
        # этой ночью был режим сна, он снят, и за компьютером кто-то есть
        woke = 1800 < time.time() - since < 16 * 3600 and 4 <= now.hour < 12 and _idle_sec() < 300
    except Exception:  # noqa: BLE001
        woke = False
    try:
        import alerts
        return alerts.quiet(now) and not woke
    except Exception:  # noqa: BLE001
        return now.hour >= 23 or now.hour < 7


def _idle_sec() -> float:
    """Сколько секунд никто не трогал мышь и клавиатуру."""
    if os.name != "nt":
        return 0.0
    try:
        import ctypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        i = Info(ctypes.sizeof(Info), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - i.dwTime) & 0xFFFFFFFF) / 1000
    except Exception:  # noqa: BLE001
        return 0.0


def _retry(job: dict, queued: dict, why: str) -> bool:
    """Задача из очереди сорвалась: вернуть её в начало очереди. False — попытки кончились."""
    global _pause_until
    n = int(queued.get("attempt", 0)) + 1
    if job.get("stopped") or n >= MAX_TRIES:
        return False
    limit = bool(LIMIT_RE.search(why))
    with _lock:
        _write(QUEUE, [{**queued, "attempt": n, "why": why[:300]}] + queue())
    other = n >= MAX_TRIES - 1 and _spare_engine(queued)
    _pause_until = time.time() + (2 * 3600 if limit and not other else RETRY_SEC)
    drain()
    print(f"[агенты] «{topic_of(queued['task'])}» сорвалась ({why[:200]}), повторю в "
          f"{datetime.fromtimestamp(_pause_until, _tz()):%H:%M}")
    if limit and not other and CTX.get("core") and not _quiet():
        CTX["core"].events.say(f"Упёрся в лимит подписки Claude. Задачу «{topic_of(queued['task'])}» продолжу через два часа.")
    return True


def _spare_engine(it: dict) -> str | None:
    """Для последней попытки: DeepSeek с поиском Яндекса, если он подключён и роли хватает интернета."""
    role = find_role(it.get("role", ""))
    try:
        import agent_deepseek
        cfg = CTX.get("config") or {}
        if role and role["access"] == "web" and agent_deepseek.web_ready(cfg) \
                and agent.settings(cfg, CTX.get("brain")).get("deepseek_ready"):
            return "deepseek"
    except Exception as e:  # noqa: BLE001
        print(f"[агенты] запасной движок: {e}")
    return None


def _done(job: dict):
    """Агент закончил: отчёт — в файл. Днём сразу в чат, вслух и на телефон; ночью — молча ждёт утра."""
    prof = job.get("profile") or {}
    role = prof.get("role") or job.get("agent_role") or {}
    task = prof.get("task") or job.get("agent_task") or job.get("task", "")
    res = (job.get("result") or "").strip() or "Готово."
    ok = bool(job.get("ok", True)) and job.get("status") == "done"
    queued = prof.get("queued")
    if job.get("notes") and res.startswith("("):    # служебная строка «(модель sonnet: …)» — не часть отчёта
        res = res.partition(")\n")[2].strip() or res
    if ok:
        bad = _weak(role, job, res)
        if bad:
            ok, res = False, f"Отчёта не получилось: {bad}.\n\n{res[:1500]}"
    if not ok and queued and _retry(job, queued, res):
        _forget_running()
        return
    title, topic = role.get("title", "Агент"), topic_of(task)
    if role.get("access") == "full" and CTX.get("reload_plugins"):
        try:
            CTX["reload_plugins"]()                 # разработчик мог написать новое умение
        except Exception as e:  # noqa: BLE001
            print(f"[агенты] умения не перечитались: {e}")
    # Сначала — на диск: перезапуск Джарвиса в эту минуту не должен стоить готового отчёта (31.12.2026).
    # Всё, что лежит в MORNING, доставит morning(), даже после перезапуска.
    path = _save_report(role, task, res) if ok and role.get("report") else None
    rec = {"id": f"r{time.time_ns()}", "title": title, "topic": topic, "task": task[:300], "ok": ok,
           "path": str(path) if path else "", "text": res, "t": time.time()}
    _HOLD.add(rec["id"])
    try:
        with _lock:
            _write(MORNING, _read(MORNING) + [rec])
        _forget_running()
        if ok and role.get("access") == "web":
            try:
                res, total, dead = check_links(res)
                print(f"[агенты] ссылок в отчёте: {total}, не открылось: {dead}")
                if dead:
                    res += f"\n\n_Проверка ссылок: из {total} не открылось {dead}, они помечены в тексте._"
                    rec["text"] = res
                    if path:
                        _save_report(role, task, res, path)
                    with _lock:
                        _write(MORNING, [rec if r.get("id") == rec["id"] else r for r in _read(MORNING)])
            except Exception as e:  # noqa: BLE001
                print(f"[агенты] ссылки не проверились: {e}")
        if path and job.get("thread"):
            try:
                import agent_threads
                agent_threads.add_file(job["thread"], path, "Отчёт файлом")
            except Exception as e:  # noqa: BLE001
                print(f"[агенты] отчёт не прикрепился к треду: {e}")
        with _lock:
            hist = _read(HISTORY)
            hist.append({"t": time.time(), "role": role.get("name", ""), "title": title, "task": task[:2000],
                         "topic": topic, "ok": ok, "path": str(path) if path else "",
                         "minutes": round((job.get("finished", time.time()) - job.get("started", time.time())) / 60, 1),
                         "result": "" if path else res[:4000]})
            _write(HISTORY, hist[-200:])
        if queued and _quiet():
            print(f"[агенты] «{topic}» готово, сообщу утром")
        else:
            with _lock:
                _write(MORNING, [r for r in _read(MORNING) if r.get("id") != rec["id"]])
            _announce([rec], voice=not _quiet())
    finally:
        _HOLD.discard(rec["id"])


_HOLD: set[str] = set()                 # отчёты, которые прямо сейчас дооформляет _done


def _forget_running():
    try:
        RUNNING.unlink()
    except OSError:
        pass


def _announce(recs: list[dict], voice: bool):
    """Отчёты — в чат целиком, главное из них — на телефон и (voice) вслух."""
    core, brain = CTX.get("core"), CTX.get("brain")
    sir = str((CTX.get("config") or {}).get("user_title", "сэр")).capitalize()
    for r in recs:
        try:
            if core:
                head = f"**{r['title']}: {r['topic']}**"
                if r["ok"]:
                    core.conversations.add("assistant", head + (f"\n\n_Файл: {r['path']}_" if r["path"] else "")
                                           + f"\n\n{r['text']}")
                else:
                    core.conversations.add("assistant", f"{head} — не получилось.\n\n{r['text']}")
            if brain and r["ok"]:
                brain.note(f"{r['title']} выполнил задачу «{r['task']}». Итог: {r['text'][:800]}"
                           + (f" Полный отчёт: {r['path']}" if r["path"] else ""))
        except Exception as e:  # noqa: BLE001
            print(f"[агенты] {e}")
    say = f"{sir}, " + " ".join(_phrase(r) for r in recs)
    try:
        if core:
            # окно перечитывает ленту разговора по событию «sleep» с текстом — так полный отчёт появляется в чате сразу
            core.events.push({"type": "sleep", "text": "report"})
            core.events.say(say, voice=voice)       # слушатели core.events отправят то же на телефон
        import remote_link
        if not remote_link.S.get("online"):
            tg = (CTX.get("plugins") or {}).get("tgbot")
            if tg and tg.configured():
                tg.send("🔎 " + say)
    except Exception as e:  # noqa: BLE001
        print(f"[агенты] {e}")


def _phrase(r: dict) -> str:
    if r["ok"]:
        return (f"{r['title'].lower()} закончил: {r['topic']}. {_short(r['text'])}"
                + (" Полный отчёт в чате." if r["path"] else ""))
    why = re.sub(r"\s+", " ", r["text"])[:200]
    return f"{r['title'].lower()} не справился с задачей «{r['topic']}». {why}"


_VOICE: dict = {}                       # утренний отчёт, который ещё не сказан вслух: {"text", "until"}


def morning():
    """Утром: отчёты, готовые за ночь, — в чат и на телефон; вслух, только когда вы у компьютера."""
    if _quiet():
        return
    with _lock:
        every = _read(MORNING)
        recs = [r for r in every if r.get("id") not in _HOLD]
        if recs:
            _write(MORNING, [r for r in every if r.get("id") in _HOLD])
    if recs:
        _announce(recs, voice=False)
        sir = str((CTX.get("config") or {}).get("user_title", "сэр")).capitalize()
        _VOICE.update(text=f"{sir}, " + " ".join(_phrase(r) for r in recs), until=time.time() + VOICE_HOURS * 3600)
    if _VOICE:
        if time.time() > _VOICE["until"]:
            _VOICE.clear()
        elif _idle_sec() < 60 and CTX.get("core"):
            CTX["core"].events.push({"type": "say", "text": _VOICE.pop("text"), "urgent": False})
            _VOICE.clear()


# ------------------------------------------------------------------ ночная очередь
def _hhmm(s: str, default: tuple[int, int]) -> tuple[int, int]:
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(s or ""))
    return (int(m.group(1)), int(m.group(2))) if m else default


def night_now() -> bool:
    c = _cfg()
    a = _hhmm(c.get("night_from"), (0, 30))
    b = _hhmm(c.get("night_to"), (6, 30))
    now = _now()
    t = (now.hour, now.minute)
    if (a <= t < b) if a < b else (t >= a or t < b):
        return True
    if c.get("on_sleep", True):
        try:
            import sleep_mode
            return sleep_mode.active() and time.time() - float(sleep_mode.STATE.get("since") or 0) > 300
        except Exception:  # noqa: BLE001
            return False
    return False


def overdue(it: dict) -> bool:
    """Ночь для этой задачи уже прошла (компьютер был выключен, не было связи) — делаем её днём."""
    h, m = _hhmm(_cfg().get("night_to"), (6, 30))
    now = datetime.now(_tz())
    end = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if end > now:
        end -= timedelta(days=1)
    return float(it.get("added") or 0) < end.timestamp()


_awake = False


def _keep_awake(on: bool):
    """Пока есть ночная работа, Windows не засыпает от бездействия (экран гаснет как обычно)."""
    global _awake
    if on == _awake or os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (1 if on else 0))   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        _awake = on
    except Exception as e:  # noqa: BLE001
        print(f"[агенты] сон компьютера: {e}")


def start_next(force: bool = False) -> dict | None:
    """Взять следующую задачу из очереди и запустить. None — нечего или нельзя сейчас."""
    with _lock:
        items = queue()
        if not items or agent.busy() or (not force and time.time() - _last_start < 60):
            return None
        if not force and time.time() < _pause_until:
            return None
        it = items.pop(0)
        _write(QUEUE, items)
        _write(RUNNING, [it])
    role = find_role(it["role"])
    try:
        if not role:
            raise RuntimeError(f"агента «{it['role']}» больше нет")
        engine = _spare_engine(it) if int(it.get("attempt", 0)) >= MAX_TRIES - 1 else None
        return run_now(role, it["task"], source=it.get("source", "очередь"), queued=it, engine=engine)
    except Exception as e:  # noqa: BLE001
        print(f"[агенты] очередь: {e}")
        _done({"agent_role": role or {"title": "Агент", "name": it["role"]}, "agent_task": it["task"],
               "profile": {"role": role, "task": it["task"], "queued": it} if role else {},
               "result": f"Не запустился: {e}", "ok": False, "status": "error"})
        return None


def _loop():
    while True:
        time.sleep(30)
        try:
            morning()
            items = queue()
            _keep_awake(bool(items) or RUNNING.exists())
            if not items:
                drain(False)
            elif not agent.busy() and (_drain or night_now() or overdue(items[0])):
                start_next()
        except Exception as e:  # noqa: BLE001
            print(f"[агенты] {e}")


def init(ctx: dict):
    global _started
    CTX.update(ctx)
    if _started:
        return
    _started = True
    left = _read(RUNNING)                   # Джарвиса перезапустили посреди задачи из очереди — вернём её в очередь
    if left and not agent.busy():
        with _lock:
            _write(QUEUE, [{**it, "attempt": int(it.get("attempt", 0)) + 1} for it in left
                           if int(it.get("attempt", 0)) < MAX_TRIES] + queue())
        try:
            RUNNING.unlink()
        except OSError:
            pass
    threading.Thread(target=_loop, daemon=True, name="agent_roles").start()
    n = len(queue())
    print(f"[агенты] готовы: {', '.join(r['title'] for r in roles().values()) or 'ролей нет'}"
          + (f"; в ночной очереди задач: {n}" if n else ""))
