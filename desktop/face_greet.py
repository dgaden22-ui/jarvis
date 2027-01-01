"""Кто обращается к Джарвису: один взгляд в веб-камеру при первом сообщении в окне после перерыва (или после запуска).

Работает только для сообщений, пришедших на самом компьютере (окно Джарвиса / голос с его микрофона) —
сервер вызывает on_window_message() из /api/chat, и только если запрос с 127.0.0.1. Телефон, Телеграм, relay сюда не попадают.
Результат — пометка «[Камера: …]», которую brain._stamp добавляет в начало сообщения (один раз). Кадры не сохраняются.
Настройки (config.json → "face_greet"): enabled (по умолчанию true), gap_min (по умолчанию 60).
Состояние (время последнего сообщения) — data/face_greet.json, переживает перезапуск.
Откат: убрать вызовы из server.py/brain.py (копии — data/self_backups/20261203-face-greet).
"""
from __future__ import annotations

import safe_io
import json
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CAM = ROOT / "camera"
PY = CAM / ".venv" / "Scripts" / "python.exe"
STATE_FILE = ROOT / "data" / "face_greet.json"
WAIT_SEC = 8.0          # дольше этого ответ не ждёт камеру
PEEK_SEC = 3.5          # сколько камера смотрит
NOTE_TTL = 180          # пометка живёт столько секунд, потом считается устаревшей

_CONFIG: dict = {}
_LOCK = threading.Lock()
_P: dict = {"thread": None, "note": "", "t0": 0.0, "done": False}
_checked_this_run = False


def init(config: dict):
    global _CONFIG
    _CONFIG = config


def _cfg() -> tuple[bool, float]:
    c = (_CONFIG.get("face_greet") if isinstance(_CONFIG, dict) else None) or {}
    try:
        gap = float(c.get("gap_min", 60))
    except (TypeError, ValueError):
        gap = 60.0
    return bool(c.get("enabled", True)), max(1.0, gap)


def _last() -> float:
    try:
        return float(json.loads(STATE_FILE.read_text(encoding="utf-8")).get("last_msg") or 0)
    except (OSError, ValueError, TypeError):
        return 0.0


def _save(ts: float):
    try:
        STATE_FILE.parent.mkdir(exist_ok=True)
        safe_io.write_text(STATE_FILE, json.dumps({"last_msg": ts}), encoding="utf-8")
    except OSError:
        pass


def _owner() -> str:
    try:
        return str(json.loads((CAM / "camera.json").read_text(encoding="utf-8")).get("owner") or "")
    except (OSError, ValueError):
        return ""


def _compose(names: list[str], stranger: bool, faces: int) -> str:
    owner = _owner()
    if not faces and not names and not stranger:
        return "[Камера: лицо не видно]"
    parts = []
    if owner and owner in names:
        parts.append(f"сейчас перед компьютером {owner} (владелец)")
    others = [n for n in names if n != owner]
    if others:
        parts.append("в кадре известный человек: " + ", ".join(others) + (" (не владелец)" if owner not in names else ""))
    if stranger:
        parts.append("в кадре незнакомый человек — не раскрывай личные, финансовые и пациентские данные")
    return "[Камера: " + "; ".join(parts) + "]" if parts else ""


def _look() -> str:
    """Определить, кто перед камерой. Пустая строка — не получилось (камера занята, не установлена, ошибка)."""
    import camera_watch
    import camera_link
    if camera_watch.running():                           # камеру держит слежение — берём его свежие данные
        st = camera_watch.state()
        if st.get("camera") and time.time() - float(st.get("ts") or 0) < 10:
            owner = _owner()
            if st.get("owner_here"):
                return f"[Камера: сейчас перед компьютером {owner or 'владелец'} (владелец)]"
            if st.get("stranger"):
                return _compose([], True, 1)
            if not st.get("faces"):
                return "[Камера: лицо не видно]"
        return ""
    if camera_link.state().get("on"):                    # камеру занял другой скрипт (жесты, лицо…) — пропускаем
        return ""
    if not PY.exists() or not (CAM / "faces").exists() or not any((CAM / "faces").iterdir()):
        return ""
    r = subprocess.run([str(PY), "-X", "utf8", "-W", "ignore", "face_peek.py", str(PEEK_SEC)], cwd=str(CAM), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=WAIT_SEC + 6,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    line = next((l for l in reversed((r.stdout or "").splitlines()) if l.startswith("{")), "")
    if not line:
        return ""
    d = json.loads(line)
    return _compose(list(d.get("names") or []), bool(d.get("stranger")), int(d.get("faces") or 0))


def _worker():
    try:
        note = _look()
    except Exception as e:  # noqa: BLE001
        print(f"[камера-приветствие] пропущено: {e}")
        note = ""
    with _LOCK:
        _P["note"], _P["done"] = note, True
    if note:
        print(f"[камера-приветствие] {note}")


def on_window_message() -> bool:
    """Вызывать на каждое сообщение, пришедшее на компьютере. True — запущена проверка камеры."""
    global _checked_this_run
    now = time.time()
    enabled, gap = _cfg()
    last = _last()
    _save(now)                                           # таймер перерыва — по последнему сообщению на компьютере
    if not enabled:
        return False
    if _checked_this_run and last and now - last < gap * 60:
        return False
    _checked_this_run = True
    with _LOCK:
        _P.update(thread=None, note="", t0=now, done=False)
    t = threading.Thread(target=_worker, daemon=True, name="face-greet")
    _P["thread"] = t
    t.start()
    return True


def pending_note() -> str:
    """Для brain._stamp: пометка «[Камера: …]» (один раз). Ждёт камеру не дольше WAIT_SEC с начала проверки."""
    t = _P.get("thread")
    if t is None:
        return ""
    left = WAIT_SEC - (time.time() - _P["t0"])
    if not _P["done"] and left > 0:
        t.join(left)
    with _LOCK:
        note, fresh = _P["note"], time.time() - _P["t0"] < NOTE_TTL
        if _P["done"] or time.time() - _P["t0"] >= WAIT_SEC:
            _P["thread"], _P["note"] = None, ""
    return note if (note and fresh) else ""
