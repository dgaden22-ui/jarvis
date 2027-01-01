"""Списки и таблицы к ответам умений (22.12.2026): показываются в окне и в чате приложения, вслух не читаются.

Умение получает ctx["screen"](markdown) — положить на экран, и ctx["typed"] — вопрос написан текстом, а ответ точно
покажут с разметкой: тогда вслух и в первой строке достаточно итога, подробности — в таблице.
"""
from __future__ import annotations


def _cell(x) -> str:
    return " ".join(str(x if x is not None else "").replace("|", "/").split()) or "—"


def table(head: list, rows: list) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] +
                     ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows])


def bullets(items: list) -> str:
    return "\n".join("- " + " ".join(str(x).split()) for x in items)


def show(ctx, make) -> bool:
    """make() → markdown. True — показано. Не получилось или показать некуда — False, умение отвечает словами."""
    put = (ctx or {}).get("screen")
    if not put:
        return False
    try:
        md = make()
        if md:
            put(md)
        return bool(md)
    except Exception as e:  # noqa: BLE001
        print(f"[экран] таблица не получилась: {type(e).__name__}: {e}")
        return False


def brief(ctx, shown: bool) -> bool:
    """Можно ответить коротко: подробности уже на экране, а вопрос написан текстом."""
    return shown and bool((ctx or {}).get("typed"))
