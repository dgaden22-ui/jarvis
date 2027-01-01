"""Путь до немецкого сервера через SSH (26.12.2026).

Обычные защищённые соединения (HTTPS) с сервером по дороге обрываются, а SSH проходит. Поэтому Джарвис держит фоновую
программу ssh, которая прокидывает два порта сервера на этот компьютер:
  127.0.0.1:18446 — прокси для Google (gemini-proxy/gproxy.py), 127.0.0.1:18443 — посредник телефона (relay-server).
Ключ data/ssh/gemini_tunnel (секрет, не показывать и не копировать) даёт на сервере право ТОЛЬКО на эти два порта:
пользователь jarvistun без командной строки. Ставит «Подключить Gemini через Германию.bat».
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEY = ROOT / "data" / "ssh" / "gemini_tunnel"
CONF = ROOT / "data" / "gemini_proxy.json"
USER = "jarvistun"
GOOGLE, RELAY = 18446, 18443               # порты на этом компьютере
_S: dict = {"thread": None, "proc": None}
_LOCK = threading.Lock()


def port_open(port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _conf() -> dict:
    try:
        return json.loads(CONF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def configured() -> bool:
    c = _conf()
    return bool(c.get("tunnel") and c.get("host") and KEY.exists())


def command(host: str) -> list[str]:
    return ["ssh", "-N", "-T", "-i", str(KEY), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
            "-o", "StrictHostKeyChecking=accept-new", "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3",
            "-L", f"127.0.0.1:{GOOGLE}:127.0.0.1:{GOOGLE}", "-L", f"127.0.0.1:{RELAY}:127.0.0.1:8443",
            f"{USER}@{host}"]


def _loop():
    delay, said = 3, ""
    while configured():
        if port_open(GOOGLE):                  # ssh остался от прошлого запуска Джарвиса и работает
            time.sleep(20)
            continue
        t0, err, up = time.time(), "", False
        try:
            p = _S["proc"] = subprocess.Popen(command(_conf()["host"]), stdin=subprocess.DEVNULL,
                                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                              encoding="utf-8", errors="replace",
                                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            while p.poll() is None and not up:
                up = port_open(GOOGLE)
                time.sleep(0.5)
            if up:
                print("[германия] соединение есть")
            err = ((p.communicate()[1] or "").strip().splitlines() or [""])[-1][:160]
        except OSError as e:
            err = str(e)[:160]
        lived = time.time() - t0
        delay = 3 if up else min(delay * 2, 30)
        if up or err != said:
            said = err
            print(f"[германия] ssh закрылся (прожил {lived:.0f} с): {err or 'без причины'} — подключаюсь снова",
                  file=sys.stderr)
        time.sleep(delay)
    _S["thread"] = None


def ensure():
    """Запустить и держать соединение (повторный вызов ничего не делает)."""
    with _LOCK:
        t = _S["thread"]
        if (t is None or not t.is_alive()) and configured():
            _S["thread"] = threading.Thread(target=_loop, daemon=True, name="ssh-tunnel")
            _S["thread"].start()


def wait(seconds: float = 20) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if port_open(GOOGLE):
            return True
        time.sleep(0.5)
    return False


def relay_socket() -> socket.socket | None:
    """Готовое соединение до посредника телефона через SSH или None."""
    if not configured():
        return None
    ensure()
    try:
        return socket.create_connection(("127.0.0.1", RELAY), timeout=5)
    except OSError:
        return None
