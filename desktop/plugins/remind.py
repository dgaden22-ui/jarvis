"""Напоминания и таймеры (сохраняются, переживают перезагрузку компьютера)."""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

NAME = "remind"
DESCRIPTION = ("поставить напоминание или таймер. Аргумент: «когда | текст». «Когда» — "
               "через сколько секунд со знаком плюс (+300 = через 5 минут), или время ЧЧ:ММ, "
               "или дата и время ГГГГ-ММ-ДД ЧЧ:ММ. Текст — что сказать, когда придёт время. "
               "Для таймера пиши текст вроде «таймер на 5 минут истёк».")
EXAMPLE = "[[remind: +1200 | выключить духовку]]"


def _parse_when(when: str) -> float | None:
    when = when.strip()
    m = re.fullmatch(r"\+\s*(\d+)\s*(с|сек|s)?", when)
    if m:
        return time.time() + int(m.group(1))
    for fmt in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M"):
        try:
            return datetime.strptime(when, fmt).timestamp()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", when)
    if m:
        now = datetime.now()
        d = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if d <= now:
            d += timedelta(days=1)
        return d.timestamp()
    return None


def run(arg: str, ctx: dict):
    if "|" not in arg:
        return "Не понял, когда и о чём напомнить."
    when, text = (s.strip() for s in arg.split("|", 1))
    due = _parse_when(when)
    if due is None or not text:
        return "Не понял время напоминания."
    if due < time.time() - 60:
        return "Это время уже прошло."
    ctx["core"].reminders.add(due, text)
    return None
