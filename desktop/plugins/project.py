"""Умение project: активный проект и контекст, который получает агент.

Зачем: у агента в промпте теперь только активный проект (см. project_context.py). Это умение
показывает, что именно попадёт в контекст — видно, не разросся ли он.

  [[project: what]]   — какой проект активен и сколько контекста уйдёт агенту;
  [[project: check]]  — проверка бюджета: не превышен ли лимит и что будет обрезано.
"""
from __future__ import annotations

import project_context

NAME = "project"
DESCRIPTION = ("активный проект и контекст для агента. Аргумент: what — какой проект сейчас активен и "
               "сколько контекста уйдёт агенту; check — проверка, что контекст укладывается в лимит.")
EXAMPLE = "[[project: what]]"


def _limits(ctx: dict) -> dict:
    return project_context.project_limits(ctx.get("config") or {})


def run(arg: str, ctx: dict):
    core = ctx.get("core")
    conv = getattr(core, "conversations", None) if core else None
    facts = []
    try:
        if core is not None:
            facts = core.memory.all()
    except Exception:  # noqa: BLE001
        facts = []
    config = ctx.get("config") or {}
    cmd = (arg or "").strip().lower()

    try:
        info = project_context.inspect("", config=config, conversations=conv, facts=facts)
    except Exception as e:  # noqa: BLE001
        return f"Не смог посчитать контекст проекта: {e}"

    if cmd in ("check", "проверка", "проверь"):
        lim = info["limit_total"]
        used = info["chars"]
        if used > lim:
            return (f"Контекст проекта больше лимита: {used} символов из {lim}. "
                    f"Уменьшите «total» в config.json → project_context.")
        free = int(100 * used / lim) if lim else 0
        return (f"Контекст в порядке: {used} символов из {lim} ({free}%), это примерно "
                f"{info['approx_tokens']} токенов. Файлов документов: {info['docs_files']}, "
                f"чатов в проекте: {info['chats']}.")

    lim = _limits(config)
    if not info["project"]:
        return ("Активный проект не выбран — агент получит задачу без привязки к проекту. "
                "Выберите проект в окне Джарвиса слева или скажите «работаем в проекте …».")
    return (f"Активный проект: «{info['project']}» (код {info['code']}). "
            f"Агенту уйдёт {info['chars']} символов контекста — примерно {info['approx_tokens']} токенов "
            f"при лимите {lim['total']}. Документов проекта: {info['docs_files']}, разговоров: {info['chats']}.")
