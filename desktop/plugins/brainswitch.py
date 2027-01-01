"""Переключение «мозга»: основной Claude или один из резервных ИИ (если Claude заблокирован или не отвечает)."""
from __future__ import annotations

import time

NAME = "brainswitch"
DESCRIPTION = ("какой ИИ отвечает: backup — переключиться на резервный ИИ (первый подключённый); backup | яндекс или "
               "backup | deepseek — на конкретный резерв; main — вернуться на Claude; status — какой сейчас работает. "
               "Используй, только когда пользователь сам просит переключить мозг или спрашивает, какой ИИ сейчас отвечает.")
EXAMPLE = "[[brainswitch: backup | deepseek]]"

ALIASES = {"яндекс": "yandexgpt", "yandex": "yandexgpt", "yandexgpt": "yandexgpt", "яндексgpt": "yandexgpt",
           "deepseek": "deepseek", "дипсик": "deepseek", "дип сик": "deepseek", "gemini": "gemini",
           "джемини": "gemini", "ollama": "ollama", "оллама": "ollama"}


def run(arg: str, ctx: dict):
    b = ctx.get("brain")
    if not b:
        return "Не могу переключить мозг."
    import backup_ai
    parts = [p.strip().lower() for p in arg.split("|")]
    cmd = parts[0]
    ready = backup_ai.all_settings(b.config)
    names = ", ".join(s["title"] for s in ready)
    if cmd == "backup":
        if not ready:
            return "Резервный ИИ ещё не подключён. Запустите «Подключить резервный ИИ» в папке Джарвиса."
        want = ALIASES.get(parts[1], parts[1]) if len(parts) > 1 and parts[1] else ready[0]["id"]
        s = backup_ai.settings(b.config, want)
        if not s:
            return f"Такой резерв не подключён. Сейчас подключены: {names}."
        b.set_pref(s["id"])
        return f"Переключился на резервный ИИ — {s['title']}. Чтобы вернуться, скажите «вернись на Claude»."
    if cmd == "main":
        b.set_pref("auto")
        return "Снова работаю на Claude." + (" Если он перестанет отвечать — переключусь на резерв." if ready else "")
    if cmd == "status":
        name = b.backup_name()
        if b.pref == "claude":
            return "Сейчас отвечает только Claude — резерв выключен кнопкой в окне."
        if b.force_backup:
            return f"Сейчас отвечает резервный ИИ — {name} (переключили вручную)."
        if time.time() < b.backup_until:
            mins = max(1, round((b.backup_until - time.time()) / 60))
            return f"Claude недавно не отвечал, поэтому сейчас работает резервный ИИ — {name}. Через {mins} мин попробую Claude снова."
        return "Сейчас отвечает Claude." + (f" Резерв на случай сбоя: {names}." if ready else " Резервный ИИ не подключён.")
    return "Не понял, что сделать с мозгом."
