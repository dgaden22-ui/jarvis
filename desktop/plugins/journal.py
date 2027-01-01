"""Журнал сделанного агентом (16.12.2026, пункт 15).

После каждой задачи агент сам пишет запись в data/agent_journal.json (agent._journal): просьба, итог, рабочая папка,
строка про откат. Отсюда Джарвис отвечает на «что ты менял вчера?», «что делал агент утром?», «как откатить прокси?».
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

NAME = "journal"
DESCRIPTION = ("журнал сделанного агентом: что он делал и менял, итог, где копия для отката. Аргумент: today, "
               "yesterday, week или слова для поиска («прокси», «видео»). Используй на «что ты менял вчера», "
               "«что делал агент», «как откатить …». Записи придут следующим сообщением.")
EXAMPLE = "[[journal: yesterday]]"

FILE = Path(__file__).resolve().parent.parent / "data" / "agent_journal.json"


def load() -> list[dict]:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _fmt(x: dict, full: bool = False) -> str:
    when = datetime.fromtimestamp(float(x.get("finished") or x.get("t") or 0)).strftime("%d.%m %H:%M")
    what = (x.get("request") or x.get("task") or "").strip().replace("\n", " ")
    res = (x.get("result") or "").strip()
    out = (f"— {when} [{('готово' if x.get('ok') else 'не вышло')}, {x.get('source') or 'окно'}] {what[:300]}\n"
           f"  Итог: {res[:1500 if full else 600]}")
    if x.get("rollback"):
        out += f"\n  Откат: {x['rollback'][:300]}"
    if x.get("workdir"):
        out += f"\n  Папка: {x['workdir']}"
    return out


def run(arg: str, ctx: dict):
    q = (arg or "today").strip().lower()
    items = load()
    if not items:
        return {"followup": "Журнал агента пока пуст (он ведётся с 16.12.2026)."}
    now = datetime.now()
    start = None
    if q in ("today", "сегодня"):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif q in ("yesterday", "вчера"):
        start = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        rows = [x for x in items if start.timestamp() <= float(x.get("finished") or x["t"]) < end.timestamp()]
        return {"followup": ("Журнал агента за вчера:\n" + "\n".join(_fmt(x) for x in rows)) if rows
                else "Вчера агент ничего не делал."}
    elif q in ("week", "неделя", "неделю"):
        start = now - timedelta(days=7)
    if start is not None:
        rows = [x for x in items if float(x.get("finished") or x["t"]) >= start.timestamp()]
        return {"followup": ("Журнал агента:\n" + "\n".join(_fmt(x) for x in rows[-15:])) if rows
                else "За это время агент ничего не делал."}
    words = [w[:5] for w in re.findall(r"\w+", q.replace("ё", "е")) if len(w) > 2]
    hits = []
    for x in items:
        t = " ".join(str(x.get(k) or "") for k in ("request", "task", "result", "rollback")).lower().replace("ё", "е")
        s = sum(w in t for w in words)
        if s:
            hits.append((s, x.get("t", 0), x))
    hits.sort(key=lambda h: (-h[0], -h[1]))
    if not hits:
        return {"followup": f"В журнале агента ничего про «{arg}» не нашёл."}
    return {"followup": "Нашёл в журнале агента:\n" + "\n".join(_fmt(h[2], full=True) for h in hits[:5])}

