"""Связь Джарвиса со скриптами камеры (camera\\*.py): состояние, текущий кадр, снимок в файл.
Скрипты в режиме --embed отдают кадры на 127.0.0.1:8766 (camera/common.py). Используют plugins/camera.py и remote_link.py."""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CAM_DIR = ROOT / "camera"
PY = CAM_DIR / ".venv" / "Scripts" / "python.exe"
SHOTS = ROOT / "data" / "camera_shots"
URL = "http://127.0.0.1:8766"

_NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def installed() -> bool:
    return PY.exists()


def state() -> dict:
    """{"on": bool, "mode": "Jarvis camera - gestures" | …}."""
    try:
        with _NOPROXY.open(URL + "/state", timeout=0.8) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {"on": False}


MODES = {"gestures": "Жесты", "mesh": "Точки лица", "unlock": "Узнавание", "enroll": "Запись лица",
         "hands": "Жесты рук", "face": "Лицо"}


def mode_ru(mode: str) -> str:
    return next((v for k, v in MODES.items() if k in (mode or "")), "")


def frame() -> bytes:
    """Последний кадр (JPEG) работающей камеры или b''."""
    try:
        with _NOPROXY.open(URL + "/frame.jpg", timeout=2) as r:
            return r.read()
    except Exception:  # noqa: BLE001
        return b""


def snapshot() -> Path:
    """Снимок в data/camera_shots: с работающей камеры — текущий кадр, иначе камера включается на пару секунд."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    out = SHOTS / time.strftime("камера_%Y-%m-%d_%H-%M-%S.jpg")
    jpg = frame() if state().get("on") else b""
    if jpg:
        out.write_bytes(jpg)
        return out
    if not installed():
        raise RuntimeError("камера не установлена — запустите «Установить камеру.bat»")
    r = subprocess.run([str(PY), "snapshot.py", str(out)], cwd=str(CAM_DIR), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=40,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not out.exists():
        msg = (r.stdout + r.stderr).strip().splitlines()
        raise RuntimeError(next((l for l in msg if "амер" in l), msg[-1] if msg else "кадр не получен"))
    for old in sorted(SHOTS.glob("*.jpg"))[:-50]:   # храним последние 50 снимков
        old.unlink(missing_ok=True)
    return out
