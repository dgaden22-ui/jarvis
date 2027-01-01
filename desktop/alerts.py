"""Единая доставка уведомлений Джарвиса с уровнями важности и тихими часами (16.12.2026, пункт 12).

alerts.send(текст, level, key=…) — из любого умения или наблюдателя:
  • urgent («срочно»)   — сразу: пуш на телефон и Телеграм-бот; голосом, если вы у компьютера и сейчас не ночь;
  • important («важно») — днём как срочное, но без Телеграма, если телефон на связи; в тихие часы копится
                          и приходит одной сводкой утром (deliver_digest, plugins/watchers.py);
  • info («к сведению») — только в журнал data/alerts.json: «Джарвис, что нового?» → [[alerts: list]].
Тихие часы — config.json → alerts.quiet_hours (по умолчанию [23, 7]); key + cooldown — не повторять одно и то же.
"""
from __future__ import annotations

import safe_io
import json
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "alerts.json"
LOCK = threading.Lock()
CTX: dict = {}                     # server.plugin_ctx(): config, core, plugins, ui_state, brain
LEVELS = {"urgent": "срочно", "important": "важно", "info": "к сведению"}
ICON = {"urgent": "🚨", "important": "❗", "info": "ℹ️"}


def init(ctx: dict):
    CTX.update(ctx)


def _cfg() -> dict:
    return (CTX.get("config") or {}).get("alerts") or {}


def quiet(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    a, b = (int(x) for x in (_cfg().get("quiet_hours") or [23, 7])[:2])
    return (now.hour >= a or now.hour < b) if a > b else (a <= now.hour < b)


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict):
    FILE.parent.mkdir(exist_ok=True)
    safe_io.write_text(FILE, json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")


def _at_pc() -> bool:
    st = (CTX.get("ui_state") or (lambda: {}))()
    return time.time() - float(st.get("at") or 0) < 90


def _push(text: str, level: str, title: str) -> bool:
    try:
        import remote_link
        if not remote_link.S.get("online"):
            return False
        remote_link.notify(text[:1500], title=title or ("Джарвис · " + LEVELS.get(level, "")), kind=level)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[уведомления] пуш не ушёл: {e}")
        return False


def _tg(text: str, urgent: bool = False) -> bool:
    tg = (CTX.get("plugins") or {}).get("tgbot")
    if not (tg and getattr(tg, "configured", lambda: False)()):
        return False
    try:
        try:
            return bool(tg.send(text, urgent=urgent))
        except TypeError:
            return bool(tg.send(text))
    except Exception as e:  # noqa: BLE001
        print(f"[уведомления] Телеграм не ушёл: {e}")
        return False


def _say(text: str):
    core = CTX.get("core")
    if core is None:
        return
    title = (CTX.get("config") or {}).get("user_title", "сэр")
    try:
        core.events.say(f"{title.capitalize()}, {text[0].lower() + text[1:]}" if text else text)
    except Exception:  # noqa: BLE001
        pass


def send(text: str, level: str = "important", key: str = "", cooldown_h: float = 6, title: str = "",
         source: str = "") -> bool:
    """Отправить уведомление. Возвращает True, если оно ушло (или отложено в утреннюю сводку); False — повтор."""
    text = " ".join(str(text or "").split())
    if not text:
        return False
    level = level if level in LEVELS else "important"
    now = time.time()
    with LOCK:
        d = _load()
        sent = d.setdefault("sent", {})
        k = key or f"{source}:{text[:80]}"
        if now - float(sent.get(k) or 0) < cooldown_h * 3600:
            return False
        sent[k] = now
        for old in [x for x, t in sent.items() if now - float(t) > 7 * 86400]:
            sent.pop(old, None)
        log = d.setdefault("log", [])
        log.append({"t": now, "level": level, "text": text[:1500], "source": source})
        del log[:-200]
        night = quiet()
        if level == "important" and night:
            d.setdefault("digest", []).append({"t": now, "text": text[:600], "source": source})
        _save(d)
    print(f"[уведомления] {LEVELS[level]}: {text[:200]}")
    brain = CTX.get("brain")
    if brain is not None and level != "info":
        try:
            brain.note(f"уведомление ({LEVELS[level]}): {text[:400]}")
        except Exception:  # noqa: BLE001
            pass
    if level == "info" or (level == "important" and night):
        return True
    icon = ICON[level]
    pushed = _push(text, level, title)
    if level == "urgent" or not pushed:
        _tg(f"{icon} {text}", urgent=(level == "urgent"))
    if _at_pc() and not night:
        _say(text)
    return True


def digest_pending() -> list[dict]:
    return list(_load().get("digest") or [])


def deliver_digest() -> str:
    """Утром: всё «важное», что накопилось за тихие часы, — одной сводкой (пуш, Телеграм, голосом у компьютера)."""
    with LOCK:
        d = _load()
        items = d.get("digest") or []
        if not items:
            return ""
        d["digest"] = []
        _save(d)
    lines = [f"{datetime.fromtimestamp(x['t']):%H:%M} — {x['text']}" for x in items[-12:]]
    text = "Пока были тихие часы: " + "; ".join(lines)
    if not _push(text, "important", "Джарвис · за ночь"):
        _tg("🌅 " + text)
    if _at_pc():
        _say(f"за ночь накопилось уведомлений: {len(items)}. Подробности на телефоне.")
    return text


def recent(hours: float = 24, levels=("urgent", "important", "info")) -> list[dict]:
    since = time.time() - hours * 3600
    return [x for x in (_load().get("log") or []) if x["t"] >= since and x["level"] in levels]
