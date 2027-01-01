"""Питание: выключение, перезагрузка, сон — с задержкой, которую можно отменить."""
from __future__ import annotations

import subprocess
import threading

NAME = "power"
DESCRIPTION = ("питание компьютера. ВЫПОЛНЯЙ ТОЛЬКО ПОСЛЕ ЯВНОГО «ДА» ОТ ПОЛЬЗОВАТЕЛЯ: сначала спроси подтверждение. "
               "Аргумент: shutdown, restart или sleep, можно с задержкой в секундах через пробел "
               "(shutdown 3600 — выключить через час); cancel — отменить запланированное выключение или перезагрузку.")
EXAMPLE = "[[power: shutdown 3600]]"

_sleep_timer: threading.Timer | None = None
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _sleep():
    # Переводит в сон (если в Windows включена гибернация — может уйти в гибернацию)
    subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=FLAGS)


def run(arg: str, ctx: dict):
    global _sleep_timer
    parts = arg.strip().lower().split()
    if not parts:
        return "Не понял, что сделать с питанием."
    cmd = parts[0]
    delay = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0

    if cmd == "cancel":
        subprocess.run(["shutdown", "/a"], creationflags=FLAGS, capture_output=True)
        if _sleep_timer:
            _sleep_timer.cancel()
            _sleep_timer = None
        return "Отменено."

    if cmd in ("shutdown", "restart"):
        delay = max(delay, 20)   # минимум 20 секунд, чтобы успеть передумать
        flag = "/s" if cmd == "shutdown" else "/r"
        subprocess.run(["shutdown", flag, "/t", str(delay)], creationflags=FLAGS, capture_output=True)
        if delay <= 60:
            return f"Через {delay} секунд. Чтобы отменить, скажите: отмени выключение."
        return None

    if cmd == "sleep":
        if _sleep_timer:
            _sleep_timer.cancel()
        _sleep_timer = threading.Timer(max(delay, 5), _sleep)
        _sleep_timer.daemon = True
        _sleep_timer.start()
        return None

    return "Не понял, что сделать с питанием."
