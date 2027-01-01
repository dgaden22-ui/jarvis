"""Рейсы: Джарвис сам находит перелёты в Google Календаре (по номеру рейса в названии события, например
«SU 1405 Екатеринбург → Москва») и следит за статусом: за сутки, за 3 часа и за полтора часа до вылета
проверяет его в интернете (через Claude с поиском) и говорит, если рейс задерживается, отменён или назначен выход.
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
from datetime import datetime, timedelta
from pathlib import Path

NAME = "flights"
DESCRIPTION = ("рейсы и перелёты — это ТВОЯ проверка статуса рейса в интернете: не говори, что не можешь проверить рейс, "
               "и не открывай сайты — используй это действие. Аргумент: next — статус ближайшего рейса из календаря; "
               "all — проверить все рейсы из календаря на неделю; "
               "check | номер рейса | дата ГГГГ-ММ-ДД (необязательно) — проверить любой рейс; "
               "list — какие рейсы есть в календаре. Проверка идёт в интернете около минуты, результат Джарвис скажет сам. "
               "За рейсами из календаря Джарвис следит и без просьбы.")
EXAMPLE = "[[flights: next]]"

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "flights.json"
FLIGHT_RE = re.compile(r"\b([A-Z]{2}|[A-Z]\d|\d[A-Z])\s?-?(\d{2,4})\b")
NOT_FLIGHT = {"TV", "PC", "OK", "HD", "IP", "ID", "MB", "GB", "KB"}
STAGES = [("t24", 24 * 3600), ("t3", 3 * 3600), ("t90", 90 * 60)]
LOCK = threading.Lock()


# коды авиакомпаний, сказанные голосом по-русски: «су 1405», «эс 7 1234», «ю тэ 123»
TRANSLIT = {"А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Е": "E", "Ж": "J", "З": "Z", "И": "I", "К": "K",
            "Л": "L", "М": "M", "Н": "N", "О": "O", "П": "P", "Р": "R", "С": "S", "Т": "T", "У": "U", "Ф": "F",
            "Х": "H", "Ц": "C", "Ю": "U", "Я": "Y", "Ы": "Y", "Э": "E", "Й": "Y"}
SPOKEN = {"ЭС": "S", "ЮТ": "UT", "ЮТЭ": "UT", "ТЭ": "T", "ДЭ": "D", "ПЭ": "P", "ДЖЕЙ": "J", "ДЖЕЙЮ": "JU", "ЖУ": "JU",
          "ЮЗ": "U", "ЭФ": "F", "ВЭ": "V", "КА": "K", "ЭН": "N", "ЭМ": "M"}


def _latin(text: str) -> str:
    t = text.upper().replace("Ё", "Е")
    for k in sorted(SPOKEN, key=len, reverse=True):
        t = re.sub(rf"(?<![А-Я]){k}(?![А-Я])", SPOKEN[k], t)
    t = re.sub(r"(?<![А-Я])([А-Я]{1,2})\s*(?=\d)", lambda m: "".join(TRANSLIT.get(c, c) for c in m.group(1)), t)
    return re.sub(r"\b([A-Z0-9]{1,2})\s+([A-Z0-9])\s+(\d{2,4})\b", r"\1\2 \3", t)   # «S 7 1234» → «S7 1234»


def flight_number(title: str) -> str | None:
    for m in FLIGHT_RE.finditer(_latin(title)):
        if m.group(1) not in NOT_FLIGHT:
            return f"{m.group(1)} {m.group(2)}"
    return None


def _cal(ctx):
    return (ctx.get("plugins") or {}).get("calendar")


def upcoming(ctx, hours: float = 24 * 30) -> list[dict]:
    cal = _cal(ctx)
    if not cal or not cal.configured():
        return []
    now = datetime.now().astimezone()
    out = []
    for ev in cal.events(now - timedelta(hours=1), now + timedelta(hours=hours), limit=60):
        num = flight_number(ev["title"])
        if num and not ev["all_day"]:
            out.append(dict(ev, flight=num))
    return out


def _json_from(text: str | None) -> dict | None:
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def check(ctx, num: str, day: str, hint: str = "") -> dict | None:
    """Статус рейса из интернета. None — не удалось узнать."""
    lookup = ctx.get("lookup")
    if not lookup:
        return None
    prompt = (f"Найди в интернете актуальный статус рейса {num} с датой вылета {day} (если в этот день такого вылета нет — "
              "ближайшего следующего, и укажи его дату в note)"
              + (f" ({hint})" if hint else "") + ". Смотри онлайн-табло аэропорта вылета, сайт авиакомпании, "
              "flightradar24 или flightaware. Ответь ТОЛЬКО одной строкой JSON без пояснений: "
              '{"status": "по расписанию" | "задерживается" | "отменён" | "регистрация" | "посадка" | "вылетел" | '
              '"прибыл" | "неизвестно", "dep_sched": "ЧЧ:ММ", "dep_expected": "ЧЧ:ММ или пусто", '
              '"delay_min": число, "terminal": "", "gate": "", "note": "очень кратко по-русски, если есть что-то важное"}. '
              "Время — местное время аэропорта вылета. Если данных нет, status = \"неизвестно\".")
    return _json_from(lookup(prompt, web=True, model="sonnet", timeout=180))


def say_status(num: str, info: dict | None, when_word: str = "") -> str:
    if not info or info.get("status") in (None, "", "неизвестно"):
        return f"Не нашёл свежих данных о рейсе {num}" + (f" на {when_word}" if when_word else "") + "."
    st = info.get("status", "")
    parts = [f"Рейс {num}" + (f" {when_word}" if when_word else "") + f": {st}"]
    delay = int(info.get("delay_min") or 0)
    if st == "задерживается" and delay:
        parts[0] += f" на {_minutes(delay)}"
    if info.get("dep_expected") and info.get("dep_expected") != info.get("dep_sched"):
        parts.append(f"вылет в {info['dep_expected']}")
    elif info.get("dep_sched"):
        parts.append(f"вылет в {info['dep_sched']}")
    if info.get("terminal"):
        parts.append(f"терминал {info['terminal']}")
    if info.get("gate"):
        parts.append(f"выход {info['gate']}")
    text = ", ".join(parts) + "."
    if info.get("note"):
        text += " " + str(info["note"]).strip().rstrip(".") + "."
    return text


def _minutes(n: int) -> str:
    if n >= 60:
        h, m = divmod(n, 60)
        return f"{h} ч {m} мин" if m else f"{h} ч"
    return f"{n} мин"


def _when(ctx, ev) -> str:
    cal = _cal(ctx)
    st = ev["start"].astimezone()
    return (cal._when_word(st.date()) if cal else st.strftime("%d.%m")) + f" в {st:%H:%M}"


# ------------------------------------------------------------------ фоновое слежение
def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict):
    STATE.parent.mkdir(exist_ok=True)
    safe_io.write_text(STATE, json.dumps(d, ensure_ascii=False), encoding="utf-8")


def _important(old: dict | None, new: dict | None) -> bool:
    if not new or new.get("status") == "неизвестно":
        return False
    if not old:
        return True
    keys = ("status", "dep_expected", "gate", "terminal")
    return any((old.get(k) or "") != (new.get(k) or "") for k in keys) or \
        abs(int(old.get("delay_min") or 0) - int(new.get("delay_min") or 0)) >= 15


def _watch(ctx):
    title = ctx["config"].get("user_title", "сэр").capitalize()
    while True:
        try:
            state = _load()
            now = datetime.now().astimezone()
            for ev in upcoming(ctx, hours=25):
                left = (ev["start"] - now).total_seconds()
                if left < -1800:
                    continue
                key = f"{ev['flight']}|{ev['start'].date().isoformat()}"
                rec = state.setdefault(key, {"done": [], "last": None})
                due = [name for name, sec in STAGES if left <= sec and name not in rec["done"]]
                if not due:
                    continue
                stage = due[-1]                       # самая поздняя наступившая стадия
                night = now.hour >= 23 or now.hour < 7
                if stage == "t24" and night:          # ночью суточную проверку не озвучиваем — подождём утра
                    continue
                info = check(ctx, ev["flight"], ev["start"].date().isoformat(), ev["title"])
                rec["done"] += due
                speak = stage in ("t24", "t3") or _important(rec.get("last"), info)
                if info:
                    rec["last"] = info
                if speak and info:
                    ctx["core"].events.say(f"{title}, " + say_status(ev["flight"], info, _when(ctx, ev)))
                _save(state)
            # чистим старые записи
            cut = (now - timedelta(days=3)).date().isoformat()
            for k in [k for k in state if k.split("|")[-1] < cut]:
                state.pop(k)
            _save(state)
        except Exception as e:  # noqa: BLE001
            print(f"[рейсы] {e}")
        time.sleep(600)


def start(ctx: dict):
    threading.Thread(target=_watch, args=(ctx,), daemon=True).start()


# ------------------------------------------------------------------ команды
def _background(ctx, num, day, hint, when_word):
    def go():
        with LOCK:
            info = check(ctx, num, day, hint)
        ctx["core"].events.say(say_status(num, info, when_word))
    threading.Thread(target=go, daemon=True).start()


def run(arg: str, ctx: dict):
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()
    if not ctx.get("lookup"):
        return "Проверка рейсов недоступна."
    if cmd == "list":
        items = upcoming(ctx)
        if not items:
            return "Рейсов в календаре на ближайший месяц не вижу."
        return "В календаре: " + "; ".join(f"{e['flight']} {_when(ctx, e)}" for e in items[:5]) + "."
    if cmd in ("next", ""):
        items = upcoming(ctx)
        if not items:
            return "Рейсов в календаре на ближайший месяц не вижу. Назовите номер рейса — проверю."
        ev = items[0]
        _background(ctx, ev["flight"], ev["start"].date().isoformat(), ev["title"], _when(ctx, ev))
        return f"Проверяю рейс {ev['flight']}, это около минуты."
    if cmd == "all":
        items = [e for e in upcoming(ctx, hours=24 * 7)]
        if not items:
            return "Рейсов в календаре на ближайшую неделю не вижу. Назовите номер рейса — проверю."
        for ev in items[:4]:
            _background(ctx, ev["flight"], ev["start"].date().isoformat(), ev["title"], _when(ctx, ev))
        names = ", ".join(e["flight"] for e in items[:4])
        return f"Проверяю рейсы {names}, это около минуты."
    if cmd == "check" and len(parts) > 1:
        num = flight_number(parts[1]) or parts[1].upper()
        day = parts[2] if len(parts) > 2 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[2]) else ""
        hint, when = "", ""
        if not day:                           # такой рейс есть в календаре — берём его дату
            same = [e for e in upcoming(ctx) if e["flight"].replace(" ", "") == num.replace(" ", "")]
            if same:
                day, hint, when = same[0]["start"].date().isoformat(), same[0]["title"], _when(ctx, same[0])
        _background(ctx, num, day or datetime.now().date().isoformat(), hint, when)
        return f"Проверяю рейс {num}, это около минуты."
    return "Не понял, какой рейс проверить."
