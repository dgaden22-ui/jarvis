"""Научить Джарвиса правильно понимать слова, которые распознавание речи слышит неверно."""

NAME = "speech_fix"
DESCRIPTION = (
    "исправления распознавания речи. Используй, когда пользователь говорит, что ты неправильно слышишь слово, "
    "или просит: «когда я говорю X, я имею в виду Y». Аргумент: add | как слышится (как это слово пришло к тебе в тексте) | "
    "как правильно; list — какие исправления есть (будет произнесено само); delete | слово — удалить исправление."
)
EXAMPLE = "[[speech_fix: add | ю гил | YouGile]]"


def run(arg: str, ctx: dict):
    fixer = ctx.get("speech_fixer")
    if fixer is None:
        return "Исправления речи сейчас недоступны."
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()
    if cmd == "add" and len(parts) >= 3 and parts[1] and parts[2]:
        fixer.learn(parts[1], parts[2])
        return None
    if cmd == "delete" and len(parts) >= 2:
        return None if fixer.forget(parts[1]) else "Такого исправления нет."
    if cmd == "list":
        learned = fixer.learned()
        if not learned:
            return "Своих исправлений пока нет. Встроенно я понимаю разные варианты слова YouGile."
        items = [f"{', '.join(v)} — это {r}" for r, v in learned.items()]
        return "Я исправляю: " + "; ".join(items[:10]) + "."
    return "Не понял, какое исправление сделать."
