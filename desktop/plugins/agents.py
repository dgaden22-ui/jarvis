"""Действие agents: именованные агенты (исследователь, разработчик…) — сейчас или в ночную очередь.

«Джарвис, пусть исследователь ночью сравнит интраоральные сканеры» → задача в очереди, утром отчёт.
«Исследуй сейчас, какие требования к рентген-кабинету» → агент работает в фоне, Джарвис свободен.
«Что в очереди агентов», «покажи последний отчёт», «убери из очереди вторую задачу».

Роли — в папке agents\\*.md, логика — в agent_roles.py. Задачу агенту даёт только сам пользователь
(окно Джарвиса или приложение на телефоне); из Телеграма и поручений по расписанию агенты не запускаются.
"""
from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path

try:
    import agent_roles as _ar
    _ROLES = "; ".join(f"{r['name']} — {r['title'].lower()}" + (f" ({r['about']})" if r["about"] else "")
                       for r in _ar.roles().values())
except Exception:  # noqa: BLE001
    _ROLES = ""

NAME = "agents"
DESCRIPTION = (
    # первая фраза попадает в короткий список умений мозга (server_parts/actions.py, COMPACT_ACTIONS) — до 170 знаков
    "исследователь: тему на ночь ставь [[agents:night|researcher|полная задача]], утром отчёт, сейчас — run "
    "вместо night, выполнить очередь сейчас — [[agents:go]]. Агенты-помощники работают в фоне сами, не мешая разговору. Агенты: "
    + (_ROLES or "researcher — исследователь") + ". "
    "Через «|»: night | агент | задача — поставить в ночную очередь (сделает, пока пользователь спит, утром отчёт); "
    "run | агент | задача — начать сейчас; queue — что в очереди; cancel | номер или слова (или all) — убрать из "
    "очереди; go — выполнить очередь сейчас, не дожидаясь ночи; reports — последние отчёты; "
    "show | номер (1 — последний) — отчёт придёт следующим сообщением, покажи его в блоке <экран>; list — какие есть "
    "агенты. Задача — полная самостоятельная формулировка со всеми подробностями из разговора (агент разговора не "
    "видит). «Изучи/сравни/найди и подготовь отчёт» без слова «сейчас» и на ночь глядя — night; срочно — run. "
    "Ставь сразу, без вопроса пользователю."
)
EXAMPLE = ("[[agents: night | researcher | Сравни интраоральные сканеры Medit i700, 3Shape Trios 5 и Shining Aoralscan 3 "
           "для клиники в Екатеринбурге: цена в России, точность, сервис, отзывы врачей]]")


def start(ctx: dict):
    import agent_roles
    agent_roles.init(ctx)


def _when(ts: float) -> str:
    tz = _ar._tz()
    d = datetime.fromtimestamp(ts, tz)
    return f"{d:%H:%M}" if d.date() == datetime.now(tz).date() else f"{d:%d.%m %H:%M}"


def run(arg: str, ctx: dict):
    import agent
    import agent_roles as ar
    ar.CTX.update(ctx)
    parts = [p.strip() for p in (arg or "").split("|")]
    cmd = parts[0].lower()
    if cmd == "run" and re.fullmatch(r"(вс[юя]\s+|ночн\w+\s+)*очередь\W*(сейчас|агентов|исследователя)?\W*", parts[-1], re.I):
        cmd = "go"                       # мозг иногда пишет run|researcher|очередь вместо go

    if cmd in ("list", ""):
        rs = ar.roles()
        if not rs:
            return "Агентов пока нет: папка agents пуста."
        return "Агенты: " + "; ".join(
            f"{r['title'].lower()} — {r['about'] or 'без описания'}"
            + (" (полный доступ к компьютеру)" if r["access"] == "full" else "") for r in rs.values()) + "."

    if cmd in ("run", "night") and len(parts) >= 3:
        ok, source = agent.allowed()
        if not ok:
            return "Задачу агенту можно дать только из окна Джарвиса или из приложения на телефоне."
        role = ar.find_role(parts[1])
        if not role:
            return f"Агента «{parts[1]}» нет. Есть: {', '.join(r['title'].lower() for r in ar.roles().values())}."
        task = " | ".join(parts[2:]).strip()
        if len(task) < 8:
            return "Не понял, что поручить агенту."
        if cmd == "run":
            try:
                ar.run_now(role, task, source=source or "окно")
            except Exception as e:  # noqa: BLE001
                busy = agent.busy()
                if busy:
                    n = ar.enqueue(role, task, source or "окно")
                    ar.drain()
                    return (f"Сейчас работает другой агент, поэтому поставил задачу в очередь, номер {n}. "
                            "Начну, как только он закончит.")
                return f"{role['title']} не запустился: {e}."
            return (f"{role['title']} взялся за задачу, до {int(role['max_minutes'])} минут. "
                    "Я свободен, о результате сообщу.")
        n = ar.enqueue(role, task, source or "окно")
        more = f" В очереди задач: {n}." if n > 1 else ""
        when = "начнёт прямо сейчас" if ar.night_now() else "начнёт ночью"
        return (f"{role['title']} {when}: «{ar.topic_of(task)}». Утром отчёт будет в чате и на телефоне. "
                f"Компьютер на ночь не выключайте.{more}")

    if cmd == "queue":
        items = ar.queue()
        busy = agent.busy()
        now = f"Сейчас работает: {busy.get('title') or 'агент'}. " if busy else ""
        if not items:
            return now + "Очередь агентов пуста."
        rs = ar.roles()
        return now + "В очереди: " + "; ".join(
            f"{i} — {(rs.get(it['role']) or {}).get('title', it['role']).lower()}, «{ar.topic_of(it['task'])}»"
            for i, it in enumerate(items, 1)) + "."

    if cmd == "cancel" and len(parts) > 1:
        it = ar.cancel(parts[1])
        if not it:
            return "Не нашёл такую задачу в очереди."
        return "Очистил очередь агентов." if it.get("all") is not None else f"Убрал из очереди: «{ar.topic_of(it['task'])}»."

    if cmd == "go":
        ok, _ = agent.allowed()
        if not ok:
            return "Очередь агентов запускается только по вашей просьбе из окна или с телефона."
        if not ar.queue():
            return "Очередь агентов пуста."
        ar.drain()
        if agent.busy():
            return "Сейчас работает агент — очередь начну, как только он закончит."
        job = ar.start_next(force=True)
        return ("Начал очередь агентов, о каждом результате сообщу." if job
                else "Не получилось начать задачу из очереди.")

    if cmd == "reports":
        hist = ar.history(6)
        if not hist:
            return "Отчётов агентов пока нет."
        return "Последние отчёты: " + "; ".join(
            f"{i} — {_when(h['t'])}, {h['title'].lower()}, «{h['topic']}»" + ("" if h.get("ok") else " (не получилось)")
            for i, h in enumerate(hist, 1)) + ". Папка с отчётами: " + str(ar.reports_dir()) + "."

    if cmd == "show":
        hist = ar.history(20)
        if not hist:
            return "Отчётов агентов пока нет."
        ref = parts[1].lower() if len(parts) > 1 else "1"
        h = None
        if ref.isdigit() and 1 <= int(ref) <= len(hist):
            h = hist[int(ref) - 1]
        else:
            words = [w[:5] for w in ref.split() if len(w) > 2]
            h = next((x for x in hist if words and all(w in x["task"].lower() for w in words)), hist[0])
        text = h.get("result") or ""
        if h.get("path"):
            try:
                text = Path(h["path"]).read_text(encoding="utf-8")
            except OSError:
                text = text or "(файл отчёта не найден)"
        cut = text[:12000] + ("\n\n…(отчёт длинный — остальное в файле)" if len(text) > 12000 else "")
        return {"followup": f"Отчёт агента «{h['title']}» от {_when(h['t'])} по задаче «{h['task'][:300]}»"
                            + (f" (файл: {h['path']})" if h.get("path") else "") + ":\n\n" + cut
                            + "\n\n[Скажи вслух вывод в двух фразах, а сам отчёт целиком покажи в блоке <экран>.]"}

    return "Не понял, что сделать с агентами."
