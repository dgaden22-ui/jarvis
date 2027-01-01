"""Режим сна: «Джарвис, я спать» — до утра без уведомлений.

Пока вы спите:
  • уведомления в Телеграм (VPN, Synology, звонки, отзывы, поручения) придерживаются — утром придут одной сводкой;
  • Джарвис ничего не говорит сам (кроме ваших напоминаний и будильников) и не отзывается на слово «Джарвис» —
    случайный шум ночью его не разбудит; пробел или клик по шару по-прежнему работают;
  • на телефон тоже ничего не приходит.
Режим снимается сам в назначенное время (по умолчанию config.json → "sleep": {"until": "08:00"}),
или словами «доброе утро», «я проснулся», «выключи режим сна».
"""
from __future__ import annotations

import safe_io
import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "sleep.json"

START_RE = re.compile(
    r"^\s*(?:джарвис[\s,]+)?(?:я\s+)?(?:(?:иду|пошёл|пошел|пойду|ложусь|собираюсь|планирую|буду|хочу)\s+"
    r"(?:спать|поспать|посплю|ложиться\s+спать)|спать(?=\s*(?:[,.!]|$))|спокойной\s+ночи|включи\s+режим\s+сна|режим\s+сна|"
    r"доброй\s+ночи|отбой)\b(?P<rest>.*)$", re.I | re.S)
STOP_RE = re.compile(
    r"^\s*(?:джарвис[\s,]+)?(?:доброе\s+утро|я\s+проснул(?:ся|ась)|выключи\s+режим\s+сна|"
    r"отключи\s+режим\s+сна|режим\s+сна\s+(?:выключи|отключи|стоп)|подъём|подъем)\b", re.I)

STATE = {"until": 0.0, "since": 0.0, "held_tg": [], "held_say": []}
_lock = threading.Lock()
HOOKS: dict = {}          # server.py: on_end(summary_text, tg_text)


def _load():
    try:
        STATE.update(json.loads(FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass


def _save():
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(FILE, json.dumps(STATE, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def active() -> bool:
    return STATE["until"] > time.time()


def until_text() -> str:
    return datetime.fromtimestamp(STATE["until"]).strftime("%H:%M") if active() else ""


def parse_until(rest: str, default: str = "08:00") -> float:
    """«до 7», «в 7:30», «разбуди в 6», «на 2 часа» → время окончания."""
    now = datetime.now()
    rest = (rest or "").lower()
    m = re.search(r"на\s+(\d{1,2})\s*(?:час|ч)", rest)
    if m:
        return (now + timedelta(hours=int(m.group(1)))).timestamp()
    m = re.search(r"(?:до|в|к|на)\s+(\d{1,2})(?:[:.\s](\d{2}))?", rest)
    hh, mm = (int(m.group(1)), int(m.group(2) or 0)) if m else tuple(int(x) for x in default.split(":"))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        hh, mm = 8, 0
    t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if t <= now + timedelta(minutes=10):
        t += timedelta(days=1)
    return t.timestamp()


def start(until: float):
    with _lock:
        if not active():
            STATE.update(since=time.time(), held_tg=[], held_say=[])
        STATE["until"] = until
        _save()
    _ensure_watch()


def stop() -> str:
    """Снять режим и вернуть сводку того, что было придержано."""
    with _lock:
        was = active() or STATE["held_tg"] or STATE["held_say"]
        STATE["until"] = 0.0
        tg, say = STATE["held_tg"], STATE["held_say"]
        STATE.update(held_tg=[], held_say=[])
        _save()
    if not was:
        return ""
    items = []
    for x in say + tg:
        t = x["text"].strip()
        if t and t not in items:
            items.append(t)
    summary = ""
    if items:
        summary = "Пока вы спали:\n" + "\n".join(f"• {datetime.fromtimestamp(x['ts']):%H:%M} — {x['text'].strip()}"
                                                for x in sorted(say + tg, key=lambda x: x["ts"])
                                                if x["text"].strip())
    fn = HOOKS.get("on_end")
    if fn:
        try:
            fn(summary, len(items))
        except Exception as e:  # noqa: BLE001
            print(f"[сон] {e}")
    return summary


def hold_tg(text: str) -> bool:
    """Телеграм-уведомление во время сна — придержать. True — придержано (не отправлять)."""
    if not active():
        return False
    with _lock:
        STATE["held_tg"].append({"text": text, "ts": time.time()})
        STATE["held_tg"] = STATE["held_tg"][-60:]
        _save()
    return True


def hold_say(text: str) -> bool:
    """То, что Джарвис хотел сказать сам, — придержать до утра."""
    if not active():
        return False
    with _lock:
        STATE["held_say"].append({"text": text, "ts": time.time()})
        STATE["held_say"] = STATE["held_say"][-60:]
        _save()
    return True


_watching = False


def _ensure_watch():
    global _watching
    if _watching:
        return
    _watching = True

    @safe_io.keep_alive("сон")
    def loop():
        while True:
            time.sleep(20)
            if STATE["until"] and not active():
                print("[сон] утро — режим сна снят")
                stop()
    threading.Thread(target=loop, daemon=True, name="sleep").start()


def init():
    _load()
    if STATE["until"]:
        _ensure_watch()
