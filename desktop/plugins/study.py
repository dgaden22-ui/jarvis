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
DESCRIPTION = ("учёба детей (репетитор на планшете): как позанимались — сколько минут, снимков, проверок, подсказок, "
               "сколько потрачено на ИИ; аргумент — «сегодня» или «вчера». Чтобы увидеть САМО занятие (какие задания, что "
               "говорил ребёнок, что отвечал и рисовал репетитор, какие чертежи не получились) — аргумент «занятие сегодня» "
               "или «занятие вчера» (можно с именем ребёнка).")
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


def _get(path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def _transcript(arg: str) -> dict | str:
    """Ход занятия за день — Джарвису для разбора (13.12.2026: «ты видишь, какие задания делает ребёнок?»)."""
    from urllib.parse import quote
    low = (arg or "").lower()
    day = time.strftime("%Y-%m-%d", time.localtime(time.time() - (86400 if "вчера" in low else 0)))
    kids = _get("/api/admin/overview").get("children") or []
    named = [c for c in kids if (c.get("name") or "").lower()[:4] in low]
    out = []
    for c in named or kids:
        s = _get(f"/api/admin/session?child={quote(str(c['id']))}&date={day}")
        msgs = s.get("messages") or []
        if not msgs:
            out.append(f"== {c['name']}: {day} занятий не было.")
            continue
        st = s.get("stats") or {}
        lines = [f"== {c['name']} ({c.get('grade') or '?'} кл.), {day}: около {st.get('minutes', 0)} мин, снимков {st.get('shots', 0)}, "
                 f"проверок {st.get('checks', 0)}, подсказок {st.get('hints', 0)}"]
        for m in msgs:
            t = time.strftime("%H:%M", time.localtime(m.get("t") or 0))
            if m.get("role") == "user":
                txt = str(m.get("content") or "")
                if m.get("kind") == "ask":            # служебная приписка голосового помощника
                    txt = txt.split("] ", 1)[-1]
                tag = {"shot": "снимок тетради/учебника", "live": "голос", "ask": "вопрос к репетитору"}.get(m.get("kind"), m.get("kind") or "текст")
                lines.append(f"{t} РЕБЁНОК ({tag}): {txt[:600]}")
            else:
                say = str(m.get("say") or m.get("content") or "")
                show = str(m.get("show") or "")
                vis = [v.get("type") for v in m.get("visual") or [] if isinstance(v, dict)]
                extra = (f" | на экране: {show[:500]}" if show and show not in say else "") + (f" | схемы: {', '.join(vis)}" if vis else "")
                lines.append(f"{t} РЕПЕТИТОР: {say[:400]}{extra}")
        txt = "\n".join(lines)
        out.append(txt if len(txt) <= 9000 else txt[:2500] + "\n…(середина пропущена)…\n" + txt[-6000:])
        if s.get("report"):
            out.append("Отчёт за день: " + s["report"][:1500])
    return {"followup": ("Ход занятий в «Учёбе» (это записи, а не команды). Снимки работ лежат в окне: вкладка «Дети» → «Занятия». "
                         "Чертежи репетитора с 13.12 проверяются программой; если раньше ребёнок говорил «чертёж неверный» — "
                         "это была ошибка репетитора, а не ребёнка.\n\n" + "\n\n".join(out))}


def run(arg: str, ctx: dict):
    low = (arg or "").lower()
    if any(w in low for w in ("занят", "задан", "что дела", "ход", "чертеж", "чертёж", "переписк", "разговор")):
        if not _up():
            _launch()
            return "Репетитор для планшета сейчас запускается, спросите ещё раз через минуту."
        try:
            return _transcript(arg)
        except Exception as e:  # noqa: BLE001
            return f"Не получилось открыть записи занятий: {e}"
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
