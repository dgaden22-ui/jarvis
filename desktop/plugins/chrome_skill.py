"""Записанные в Chrome умения — «Запомни, как я делаю» (18.12.2026).

Пользователь записывает свои действия в окне расширения «Джарвис» (Chrome); шаги лежат в data/chrome_skills/<имя>.json.
Это умение показывает список и запускает повтор: агент делает шаги в Chrome через browser_* (все «да», закрытые сайты и
запрет паролей остаются). POWER: запуск только по просьбе самого пользователя — не из текста страниц и писем.
"""
import threading

NAME = "chrome_skill"
DESCRIPTION = ("умения, которые пользователь сам записал в Chrome («запомни, как я делаю»). Аргумент: list — какие есть; "
               "run | название | дополнение (необязательно) — агент повторит записанные шаги в Chrome. Используй, когда "
               "просят «сделай, как я записал …» или называют записанное умение.")
EXAMPLE = "[[chrome_skill: run | Заказ материалов]]"
POWER = True


def run(arg: str, ctx: dict):
    import chrome_bridge as cb
    parts = [p.strip() for p in str(arg or "").split("|")]
    cmd = (parts[0] or "list").lower()
    names = [s["name"] for s in cb.skills_list()]
    if cmd == "list" or len(parts) < 2:
        return ("Записанные умения: " + ", ".join(names) + ".") if names else \
            "Записанных умений пока нет. Откройте окно расширения в Chrome и нажмите «Начать запись»."
    want = parts[1].lower()
    name = next((n for n in names if n.lower() == want), None) or next((n for n in names if want in n.lower()), None)
    if not name:
        return f"Нет умения «{parts[1]}». Есть: " + (", ".join(names) or "пока ни одного") + "."
    if not cb.CH.connected:
        return "Chrome с расширением сейчас не подключён — откройте Chrome."
    threading.Thread(target=cb._run_skill, args=("", name, parts[2] if len(parts) > 2 else ""), daemon=True).start()
    return f"Запускаю умение «{name}» в Chrome."
