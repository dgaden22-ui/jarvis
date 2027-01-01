"""Связь с прозрачным слоем поверх экрана (overlay.py): рамки, стрелки, плашка агента и экстренная пауза (18.12.2026).

Слой — отдельный фоновый процесс; если его нет, send(..., spawn=True) запускает его (pythonw, без окна консоли).
Все функции безопасны: нет Windows / слой не поднялся — возвращают None и ничего не ломают.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 8768
VERSION = 1                 # должна совпадать с overlay.VERSION; иначе старый слой перезапускается
_checked = False


def _raw(msg: dict, timeout: float = 1.0) -> dict | None:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
        return json.loads(buf.decode("utf-8")) if buf.strip() else None
    except (OSError, ValueError):
        return None


def _python() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def ensure() -> bool:
    """Слой запущен и нужной версии. Запускает/перезапускает при необходимости (до ~4 с)."""
    global _checked
    if os.name != "nt":
        return False
    hello = _raw({"cmd": "hello"}, 0.5)
    if hello and hello.get("version") == VERSION:
        _checked = True
        return True
    if hello:                                        # старая версия после обновления Джарвиса
        _raw({"cmd": "quit"}, 0.5)
        time.sleep(0.6)
    flags = 0x00000008 | 0x08000000 | 0x00000200     # DETACHED_PROCESS | CREATE_NO_WINDOW | NEW_PROCESS_GROUP
    try:
        subprocess.Popen([_python(), str(ROOT / "overlay.py")], cwd=str(ROOT), creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         close_fds=True)
    except OSError:
        return False
    for _ in range(40):
        time.sleep(0.1)
        if (_raw({"cmd": "hello"}, 0.3) or {}).get("version") == VERSION:
            _checked = True
            return True
    return False


def send(msg: dict, spawn: bool = True, timeout: float = 1.0) -> dict | None:
    if os.name != "nt":
        return None
    if spawn and not _checked and not ensure():
        return None
    r = _raw(msg, timeout)
    if r is None and spawn and ensure():           # слой упал или его закрыли — поднимем снова
        r = _raw(msg, timeout)
    return r


# ------------------------------------------------------------------ удобные обёртки
def show(items: list[dict], seconds: float = 8, add: bool = False) -> bool:
    """items: {"type": "box", "rect": [l, t, r, b], "label": "…"} | {"type": "dot", "at": [x, y], "label", "arrow"}
    | {"type": "arrow", "to": [x, y], "from": [x, y]?, "label"}. Координаты — настоящие пиксели экрана."""
    return bool((send({"cmd": "show", "items": items, "seconds": seconds, "add": add}) or {}).get("ok"))


def clear():
    send({"cmd": "clear"}, spawn=False)


def agent_active(action: str = "", inject_ms: int = 0) -> dict:
    """Агент работает с экраном: плашка + охрана. Возвращает статус (paused/stopped)."""
    return send({"cmd": "agent", "state": "active", "action": action, "inject_ms": inject_ms}) or {}


def agent_idle():
    send({"cmd": "agent", "state": "idle"}, spawn=False, timeout=0.5)


def status() -> dict:
    return send({"cmd": "status"}, spawn=False, timeout=0.5) or {}


def hold(on: bool):
    send({"cmd": "hold", "on": on}, spawn=False, timeout=0.5)


class capture:
    """with capture(): снимок экрана без рамок и плашки (если Windows не умеет исключать слой из снимков сам)."""

    def __enter__(self):
        self.r = send({"cmd": "capture_begin"}, spawn=False, timeout=1.0)
        return self

    def __exit__(self, *a):
        if self.r is not None:
            send({"cmd": "capture_end"}, spawn=False, timeout=0.5)
