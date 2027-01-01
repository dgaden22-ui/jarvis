"""Учёба детей: запускает репетитора для планшета (study/study_server.py) вместе с Джарвисом и отвечает,
как дети позанимались. Сам репетитор — отдельная программа (порт 8790 в домашней сети), к 1С и клинике доступа не имеет.
Настройки, учебники и статистика — вкладка «Дети» в окне Джарвиса (static/kids_v1.js).
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

NAME = "study"
DESCRIPTION = ("учёба детей (репетитор на планшете): как позанимались сегодня — сколько минут, снимков, проверок, "
               "подсказок и сколько потрачено на ИИ; аргумент — «сегодня» или «вчера».")
EXAMPLE = "[[study: сегодня]]"

ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / "study"
PORT = 8790


def _up() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.7):
            return True
    except OSError:
        return False


def _launch():
    if _up() or not (STUDY / "study_server.py").exists():
        return
    venv = ROOT / ".venv" / "Scripts"
    py = str(venv / "pythonw.exe") if (venv / "pythonw.exe").exists() else str(Path(sys.executable))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([py, str(STUDY / "study_server.py")], cwd=str(STUDY), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=flags, env=env)
        print("[учёба] репетитор для планшета запущен (порт 8790)", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[учёба] не запустился: {e}")


def _watch():
    time.sleep(5)
    while True:                       # если репетитор упал — поднимаем снова (раз в минуту)
        try:
            _launch()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(60)


def start(ctx: dict):
    if os.getenv("JARVIS_NO_STUDY"):
        return
    threading.Thread(target=_watch, daemon=True, name="study-launcher").start()


def run(arg: str, ctx: dict):
    if not _up():
        _launch()
        return "Репетитор для планшета сейчас запускается, спросите ещё раз через минуту."
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/admin/overview", timeout=5) as r:
            ov = json.loads(r.read().decode("utf-8"))
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/admin/stats?days=2", timeout=5) as r:
            st = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return f"Не получилось узнать про учёбу: {e}"
    idx = 0 if "вчера" in (arg or "").lower() else 1
    when = "вчера" if idx == 0 else "сегодня"
    parts = []
    for c in ov.get("children") or []:
        rows = (st.get("children") or {}).get(str(c["id"])) or []
        if len(rows) <= idx:
            continue
        r = rows[idx]
        if not r.get("minutes"):
            parts.append(f"{c['name']} {when} не занимался.")
            continue
        parts.append(f"{c['name']}: около {r['minutes']} минут, снимков {r['shots']}, проверок {r['checks']}, "
                     f"подсказок {r['hints']}.")
    total = (st.get("total") or [{}, {}])[idx].get("rub", 0) if st.get("total") else 0
    if not parts:
        return "Детей в Учёбе пока нет — добавьте их во вкладке «Дети»."
    return " ".join(parts) + f" На ИИ потрачено {round(total)} рублей."
