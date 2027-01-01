# Умение, написанное Джарвисом по просьбе: перед печатью текста сначала переключаться на нужную программу по названию, например блокнот, и только потом печатать
from __future__ import annotations

import re
import time

NAME = "focus_type"
DESCRIPTION = (
    "Сначала переключается на нужную программу по названию (например, блокнот), "
    "и только потом печатает в ней текст. Аргумент: «программа: текст», "
    "например «блокнот: купить хлеб»."
)
EXAMPLE = "[[focus_type: блокнот: купить хлеб и молоко]]"

_SPLIT = re.compile(r"^\s*([^:]{1,60}?)\s*:\s*(.+)$", re.DOTALL)


def _parse(arg: str) -> tuple[str, str] | None:
    m = _SPLIT.match(arg or "")
    if not m:
        return None
    app, text = m.group(1).strip(), m.group(2).strip()
    if not app or not text:
        return None
    return app, text


def _call(ctx: dict, skill: str, value: str):
    # Предполагается, что ядро кладёт в ctx функцию вызова других умений.
    for key in ("call_skill", "run_skill", "invoke"):
        fn = ctx.get(key) if isinstance(ctx, dict) else None
        if callable(fn):
            return fn(skill, value)
    raise LookupError("no skill caller")


def run(arg: str, ctx: dict) -> str | None:
    parsed = _parse(arg)
    if parsed is None:
        return "Скажите, в какой программе печатать и что именно, например: блокнот, купить хлеб."
    app, text = parsed

    try:
        _call(ctx, "window", app)
    except LookupError:
        # Запасной путь: цепочка тегов, ядро выполнит их по порядку.
        return f"[[window: {app}]] [[type_text: {text}]]"
    except Exception:
        return f"Не удалось переключиться на программу {app}, текст не напечатан."

    time.sleep(0.6)  # даём окну время получить фокус

    try:
        _call(ctx, "type_text", text)
    except Exception:
        return f"Переключился на {app}, но напечатать текст не получилось."
    return f"Готово, напечатал в программе {app}."
