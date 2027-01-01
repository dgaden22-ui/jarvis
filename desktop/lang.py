"""Language of the assistant. config.json -> "language": "ru-RU" (default) or "en-US" / "en-GB".

The code base speaks Russian. English mode is a thin layer on top of it:
  - the brain is told to answer in English (BRAIN_RULE, TURN_HINT);
  - simple commands are matched by fast_commands_en.py;
  - Russian results of skills go back to the brain, which retells them (for_brain);
  - fixed server phrases are looked up in PHRASES (tr);
  - the window is translated by static/i18n_en.js.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_CYR = re.compile(r"[А-Яа-яЁё]")


def _read() -> str:
    try:
        cfg = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8-sig"))
        return str(cfg.get("language") or "ru-RU")
    except (OSError, ValueError, AttributeError):
        return "ru-RU"


CODE = _read()
EN = CODE.lower().startswith("en")

BRAIN_RULE = """
LANGUAGE (this rule is more important than everything above)
- The user speaks English. ALWAYS answer in natural spoken English, both aloud and inside <экран> … </экран>, even though these instructions, action results and hints are written in Russian. Switch to another language only if the user asks for it.
- Keep action tags, action names and the <экран> tag exactly as described. Arguments shown as Russian keywords (сейчас, сегодня, завтра…) stay Russian; the user's own text (notes, reminders, events, searches) stays in the user's language.
- When an action returns Russian text, retell it in English, keeping names, numbers and dates.
- Text for reminders, notes and agent tasks: write it in English.
"""
TURN_HINT = "\n(Answer in English.)"

PHRASES = {
    "Готово.": "Done.",
    "Сделано.": "Done.",
    "Отменено.": "Cancelled.",
    "Остановил агента.": "I've stopped the agent.",
    "Агент сейчас ничего не делает.": "The agent isn't doing anything right now.",
    "Передал ответ агенту.": "I've passed your answer to the agent.",
    "Сэр, нет связи с серверами ИИ.": "I can't reach the AI servers.",
    "Сэр, ИИ не ответил.": "The AI didn't answer.",
    "Сэр, не удалось связаться с DeepSeek. Проверьте ключ и баланс.":
        "I couldn't reach the AI. Please check DEEPSEEK_API_KEY in keys.env and the account balance. "
        "Simple commands such as time, volume and timers work without it.",
    "Сэр, ИИ думает слишком долго. Попробуйте ещё раз.": "The AI is taking too long. Please try again.",
    "Сэр, не получается запустить CLI. Проверьте, что он установлен.": "I can't start the CLI. Please check that it is installed.",
    "Сэр, ИИ вернул ошибку. Подробности в журнале сервера.": "The AI returned an error. See the server log for details.",
    "Сэр, что-то пошло не так. Подробности в журнале сервера.": "Something went wrong. See the server log for details.",
    "Сэр, ответ получился пустым.": "The answer came back empty.",
}
_PATTERNS = [
    (re.compile(r"^Готово, (.+)\.$"), r"Done, \1."),
    (re.compile(r"^Хорошо, (.+), не делаю\.$"), r"Very well, \1, I won't."),
    (re.compile(r"^Принял, (.+?)\. Берусь за задачу.*$", re.S), r"Certainly, \1. I'm on it: you can follow the progress in the window, and I'll tell you the result."),
    (re.compile(r"^Принял, (.+?)\. Задача в очереди \((\d+)-я\).*$", re.S), r"Certainly, \1. The task is number \2 in the queue and will start by itself."),
    (re.compile(r"^Ответ на экране, (.+)\.$"), r"The answer is on the screen, \1."),
    (re.compile(r"^Сэр, у меня не подключён мозг\..*$", re.S),
     "I have no AI connected yet. Add a key, for example DEEPSEEK_API_KEY, to keys.env and restart me. "
     "Simple commands such as time, volume and timers work without it."),
    (re.compile(r"^Сэр, нет связи с серверами ИИ: не отвечают (.+?)\. Похоже.*$", re.S),
     r"I can't reach the AI servers: \1. Please check your internet connection or VPN and try again."),
    (re.compile(r"^Перезапускаюсь, (.+?)\. .*$", re.S), r"Restarting, \1. I'll be back in a few seconds."),
]


def russian(text: str) -> bool:
    return bool(_CYR.search(text or ""))


def tr(text: str) -> str:
    """Fixed server phrase in the user's language. Unknown phrases are returned as they are."""
    if not EN or not russian(text):
        return text
    if text in PHRASES:
        return PHRASES[text]
    for rx, en in _PATTERNS:
        if rx.match(text):
            return rx.sub(en, text)
    return text


def for_brain(text: str) -> bool:
    """A skill answered in Russian and the user speaks English: let the brain retell it."""
    return EN and russian(tr(text))


def voice(text: str, lang: str) -> str:
    """Voice language: the code asks for "ru" almost everywhere, English text needs an English voice."""
    return "en" if EN and lang == "ru" and not russian(text) else lang
