"""Слежение камеры за рабочим местом и настроением (camera\\watch_user.py): запуск/остановка, события, тон ответов, статистика.
Используют plugins/presence.py, plugins/mood.py, plugins/doc_scan.py и карточка в окне (mood_core.py). Видео никуда не отправляется."""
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
DATA = ROOT / "data"
CFG, STATE, STATS, EVENTS = DATA / "watch_user.json", DATA / "watch_state.json", DATA / "mood_stats.json", DATA / "watch_events.jsonl"
RU = {"calm": "спокойствие", "smile": "улыбка", "tired": "усталость", "irritated": "раздражение", "surprised": "удивление"}
ORDER = ["calm", "smile", "tired", "irritated", "surprised"]
TONE = {
    "tired": "пользователь по камере выглядит уставшим: отвечай короче и мягче, без лишних подробностей, можно предложить сделать паузу",
    "irritated": "пользователь по камере выглядит раздражённым: отвечай спокойно и строго по делу, без шуток и лишних слов",
    "smile": "пользователь по камере в хорошем настроении: можно отвечать живее, с лёгкой шуткой",
    "surprised": "пользователь по камере выглядит удивлённым: ответь понятно и коротко, при необходимости поясни",
}
_LOCK = threading.Lock()
_STATE = {"proc": None, "ctx": None, "thread": None, "offset": None}


# ------------------------------------------------------------------ настройки и процесс
def cfg() -> dict:
    try:
        return json.loads(CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_flags(**kw) -> dict:
    d = cfg()
    d.update(kw)
    DATA.mkdir(exist_ok=True)
    safe_io.write_text(CFG, json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def running() -> bool:
    p = _STATE["proc"]
    if p is not None and p.poll() is None:
        return True
    st = state()
    return bool(st) and not st.get("off") and time.time() - float(st.get("ts") or 0) < 10


def installed() -> bool:
    return PY.exists() and (CAM / "faces").exists() and any((CAM / "faces").iterdir())


def start() -> bool:
    """Запустить слежение (если хотя бы один режим включён). Камера одна — остальные скрипты камеры останавливаем."""
    c = cfg()
    if not (c.get("presence") or c.get("emotions")) or running():
        return running()
    try:
        cam = ((_STATE["ctx"] or {}).get("plugins") or {}).get("camera")
        if cam:
            cam._stop_all()
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        STATE.unlink(missing_ok=True) if not running() else None
        log = open(CAM / "watch.log", "w", encoding="utf-8")
        _STATE["proc"] = subprocess.Popen([str(PY), "-X", "utf8", "-W", "ignore", "watch_user.py"], cwd=str(CAM), stdout=log,
                                          stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def stop() -> bool:
    """Остановить процесс слежения (флаги не трогает)."""
    was = running()
    p = _STATE["proc"]
    pid = (state() or {}).get("pid")
    if p is not None and p.poll() is None:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    elif pid and was:
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        time.sleep(0.5)
    _STATE["proc"] = None
    if was:                                   # убитый процесс сам «выключено» не запишет
        try:
            safe_io.write_text(STATE, json.dumps({"ts": time.time(), "off": True, "camera": False}), encoding="utf-8")
        except OSError:
            pass
    return was


def pause_for_scan() -> bool:
    """Камеру нужно отдать сканеру документов; True — слежение работало и его надо вернуть (resume)."""
    was = running()
    if was:
        stop()
        time.sleep(0.6)
    return was


def resume():
    try:
        start()
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ тон ответов и статистика
def tone_hint() -> str:
    """Строка для мозга: как подстроить тон ответа под настроение (пусто — ничего не добавлять)."""
    try:
        st = state()
        if not st.get("emotions") or time.time() - float(st.get("ts") or 0) > 20 or not st.get("owner_here"):
            return ""
        return TONE.get(st.get("mood90") or "", "")
    except Exception:  # noqa: BLE001
        return ""


def _day(d: str) -> dict:
    try:
        s = json.loads(STATS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return s.get(d) or {"seconds": {}, "hourly": {}}


def stats(days: int = 7) -> dict:
    """Статистика настроения за сегодня и неделю — для карточки и голоса."""
    try:
        all_ = json.loads(STATS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        all_ = {}
    today = time.strftime("%Y-%m-%d")
    day = all_.get(today) or {"seconds": {}, "hourly": {}}
    sec = {k: float(day["seconds"].get(k, 0)) for k in ORDER}
    total = sum(sec.values())
    week = []
    for i in range(days - 1, -1, -1):
        d = time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400))
        s = (all_.get(d) or {}).get("seconds", {})
        week.append({"date": d, "seconds": {k: float(s.get(k, 0)) for k in ORDER}})
    st = state()
    live = bool(st) and not st.get("off") and time.time() - float(st.get("ts") or 0) < 15
    return {"today": sec, "total": total, "hourly": day.get("hourly", {}), "week": week, "ru": RU,
            "on": running(), "emotions": bool(cfg().get("emotions")), "presence": bool(cfg().get("presence")),
            "now": st.get("emotion") if live else "", "owner_here": bool(st.get("owner_here")) if live else False,
            "camera": st.get("camera", False) if live else False}


def summary_text() -> str:
    s = stats()
    if s["total"] < 30:
        return "Статистики за сегодня пока нет: слежение за настроением включено недавно или вас не было в кадре."
    parts = []
    for k in sorted(ORDER, key=lambda x: -s["today"][x]):
        if s["today"][k] >= 30:
            m = round(s["today"][k] / 60)
            parts.append(f"{RU[k]} — {m} мин" if m else f"{RU[k]} — меньше минуты")
    return f"Настроение за сегодня (всего {round(s['total'] / 60)} мин в кадре): " + ", ".join(parts) + "."


# ------------------------------------------------------------------ события от слежения → Джарвис
def _tg_photo(ctx: dict, text: str, photo: str | None):
    tg = (ctx.get("plugins") or {}).get("tgbot")
    if not (tg and tg.configured()):
        return False
    try:
        if photo and Path(photo).exists():
            tg.api("sendPhoto", timeout=60, data={"chat_id": tg._owner(), "caption": text[:1000]},
                   files={"photo": ("kadr.jpg", Path(photo).read_bytes(), "image/jpeg")})
        else:
            tg.send(text, urgent=True)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[слежение] Телеграм не принял: {e}")
        return False


def _handle(ev: dict):
    ctx = _STATE["ctx"] or {}
    core = ctx.get("core")
    kind, text = ev.get("type"), ev.get("text", "")
    if kind == "stranger":
        _tg_photo(ctx, "🚨 " + text + " Снимок с камеры (хранится только на вашем компьютере и в этом чате).", ev.get("photo"))
        try:
            import remote_link
            if remote_link.configured():
                remote_link.notify(text, "Чужой за компьютером")
        except Exception:  # noqa: BLE001
            pass
    elif kind == "say" and core is not None:
        core.events.say(text)
    elif kind == "error" and core is not None:
        core.events.say(text)


def _loop():
    while True:
        try:
            if EVENTS.exists():
                size = EVENTS.stat().st_size
                if _STATE["offset"] is None or size < _STATE["offset"]:
                    _STATE["offset"] = size if _STATE["offset"] is None else 0
                if size > _STATE["offset"]:
                    with EVENTS.open("rb") as f:
                        f.seek(_STATE["offset"])
                        chunk = f.read()
                    _STATE["offset"] += len(chunk)
                    for ln in chunk.decode("utf-8", "replace").splitlines():
                        try:
                            _handle(json.loads(ln))
                        except ValueError:
                            pass
            elif _STATE["offset"] is None:
                _STATE["offset"] = 0
            c = cfg()
            if (c.get("presence") or c.get("emotions")) and not running() and installed() \
                    and time.time() - _STATE.get("last_try", 0) > 30:
                _STATE["last_try"] = time.time()
                start()                         # слежение было включено — после перезапуска Джарвиса поднимаем снова
        except Exception as e:  # noqa: BLE001
            print(f"[слежение] {type(e).__name__}: {e}")
        time.sleep(2)


def init(ctx: dict):
    """Вызывается из start(ctx) умений presence и mood: один раз запускает слушателя событий и подключает тон ответов к мозгу."""
    _STATE["ctx"] = ctx
    brain = ctx.get("brain")
    if brain is not None:
        brain.tone_hint = tone_hint
    if _STATE["thread"] is None:
        if EVENTS.exists():
            _STATE["offset"] = EVENTS.stat().st_size
        t = threading.Thread(target=_loop, daemon=True, name="camera-watch")
        _STATE["thread"] = t
        t.start()
