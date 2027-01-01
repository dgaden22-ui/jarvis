"""Список и отмена напоминаний."""
import screen_md
from jarvis_core import human_time

NAME = "reminders"
DESCRIPTION = ("показать или отменить напоминания. Аргумент: list — перечислить; "
               "cancel N — отменить напоминание номер N; cancel all — отменить все. Список будет произнесён сам.")
EXAMPLE = "[[reminders: list]]"


def run(arg: str, ctx: dict):
    rem = ctx["core"].reminders
    a = arg.strip().lower()
    if a.startswith("cancel"):
        which = a.replace("cancel", "", 1).strip() or "all"
        n = rem.cancel(which)
        return "Отменено." if n else "Такого напоминания нет."
    items = [r for r in rem.items if not r["text"].startswith("[")]
    if not items:
        return "Напоминаний нет."
    shown = screen_md.show(ctx, lambda: screen_md.table(["№", "Когда", "Что"],
                                                        [[r["id"], human_time(r["due"]), r["text"]] for r in items]))
    if screen_md.brief(ctx, shown):
        return f"Напоминаний: {len(items)}."
    parts = [f"номер {r['id']} — {human_time(r['due'])}: {r['text']}" for r in items[:6]]
    more = f" И ещё {len(items) - 6}." if len(items) > 6 else ""
    return "Напоминания: " + "; ".join(parts) + "." + more
