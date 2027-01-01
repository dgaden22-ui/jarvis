"""Забыть факт о пользователе."""

NAME = "forget"
DESCRIPTION = "забыть запомненный факт; аргумент — слово из этого факта, или all, чтобы забыть всё."
EXAMPLE = "[[forget: кошка]]"


def run(arg: str, ctx: dict):
    n = ctx["core"].memory.forget(arg)
    import tastes
    n += len(tastes.forget(arg))                       # и постоянные правила («не включать ремиксы»)
    return None if n else "Я такого и не помнил."
