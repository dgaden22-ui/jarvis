"""Полное описание действия по запросу мозга (16.12.2026).

Редкие действия с длинным описанием в промпте мозга записаны одной строкой (server.COMPACT_ACTIONS), чтобы главные
правила не терялись в 50 тысячах знаков. Когда мозгу нужен точный формат аргумента, он ставит [[howto: имя]] —
полное описание и пример приходят ему следующим сообщением.
"""
from __future__ import annotations

NAME = "howto"
DESCRIPTION = ("полное описание действия, которое в этом списке записано коротко: формат аргумента и примеры. "
               "Аргумент — имя действия. Описание придёт следующим сообщением, потом выполни нужное действие.")
EXAMPLE = "[[howto: judo_cut]]"


def run(arg: str, ctx: dict):
    name = (arg or "").strip().strip("[]").split(":")[0].strip().lower()
    plugins = ctx.get("plugins") or {}
    mod = plugins.get(name)
    if not mod:
        return {"followup": f"Действия «{name}» нет. Есть: {', '.join(sorted(plugins))}."}
    desc = getattr(mod, "DESCRIPTION", "") or "(описания нет)"
    ex = getattr(mod, "EXAMPLE", "")
    return {"followup": f"Полное описание действия {name}: {desc}" + (f" Пример: {ex}" if ex else "")
            + "\nТеперь выполни то, что просил пользователь, этим действием (или скажи, если оно не подходит)."}
