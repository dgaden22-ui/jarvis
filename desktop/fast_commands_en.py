"""Simple English commands that run instantly, without AI (see fast_commands.py for Russian)."""
from __future__ import annotations

import random
import re
from datetime import datetime

import lang

NUM = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
NUM.update({"a": 1, "an": 1, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100})
UNITS = {"second": 1, "minute": 60, "hour": 3600}
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "my email": "mail.google.com", "google": "google.com",
         "wikipedia": "en.wikipedia.org", "github": "github.com", "reddit": "reddit.com"}
APPS = {"file explorer": "explorer", "my computer": "explorer", "control panel": "панель управления",
        "command prompt": "командная строка", "terminal": "терминал", "downloads": "загрузки",
        "documents": "документы", "pictures": "изображения", "desktop": "рабочий стол"}
# "open …" with these words is not a program: the brain decides
NOT_APPS = re.compile(r"\b(chat|note|notes|history|file|report|document|folder|page|site|website|task|reminder|and|then)\b")
N = r"(\d+|[a-z]+)"
SPAN = rf"{N}[ -](second|minute|hour)s?|(half an hour)"


def _norm(text: str) -> str:
    t = text.lower().replace("’", "'").strip()
    t = re.sub(r"[.!?,]+$", "", t)
    t = re.sub(r"^(?:(?:hey|ok|okay) )?jarvis[, ]+", "", t)
    t = re.sub(r"^(?:please|can you|could you|would you)[, ]+(?:please )?", "", t)
    t = re.sub(r"[, ]+please$", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _num(w: str) -> int | None:
    return int(w) if w.isdigit() else NUM.get(w)


def _span(n, unit, half) -> tuple[int, str] | None:
    """(seconds, "5 minutes")"""
    if half:
        return 1800, "30 minutes"
    k = _num(n)
    if not k:
        return None
    return k * UNITS[unit], f"{k} {unit}" + ("" if k == 1 else "s")


def _clock(d: datetime) -> str:
    return f"{d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def try_fast(text: str, run_action, title: str = "sir") -> str | None:
    """Phrase to say if the command is done, otherwise None (the brain answers)."""
    t = _norm(text)
    if not t:
        return None

    def act(name, arg="", say=None):
        out = run_action(name, arg)
        if isinstance(out, dict):
            return None
        if isinstance(out, str) and out:
            out = lang.tr(out)
            return None if lang.russian(out) else out      # a Russian answer: the brain explains what happened
        return say or random.choice([f"Done, {title}.", "Done.", f"Certainly, {title}."])

    # ---------- time and date
    now = datetime.now()
    if re.fullmatch(r"(?:what time is it(?: now)?|what(?:'s| is) the time(?: now)?|tell me the time|time)", t):
        return f"It's {_clock(now)}, {title}."
    if re.fullmatch(r"what(?:'s| is) (?:the date|today's date|the date today)|what (?:day|date) is (?:it|today)(?: today)?", t):
        return f"Today is {now:%A}, {now:%B} {now.day}."

    # ---------- volume and brightness
    m = re.fullmatch(rf"(?:set |turn )?(?:the )?(volume|brightness)(?: level)?(?: to| at)? {N}(?: ?%| percent)?", t)
    if m and (k := _num(m[2])) is not None and k <= 100:
        return act(m[1], str(k), f"{m[1].capitalize()} {k} percent.")
    if re.fullmatch(r"louder|volume up|turn (?:it|the volume|the sound) up|turn up the (?:volume|sound)", t):
        return act("volume", "up", "Louder.")
    if re.fullmatch(r"quieter|softer|volume down|turn (?:it|the volume|the sound) down|turn down the (?:volume|sound)", t):
        return act("volume", "down", "Quieter.")
    if re.fullmatch(r"(?:un)?mute(?: the (?:sound|volume))?", t):
        return act("volume", "mute")
    if re.fullmatch(r"(?:make (?:it|the screen) )?brighter|brightness up", t):
        return act("brightness", "up", "Brighter.")
    if re.fullmatch(r"(?:make (?:it|the screen) )?(?:dimmer|darker)|brightness down", t):
        return act("brightness", "down", "Dimmer.")

    # ---------- music
    if re.fullmatch(r"(?:pause|resume|continue)(?: (?:the )?(?:music|song|video|playback))?", t):
        return act("media", "pause")
    if re.fullmatch(r"stop (?:the )?(?:music|song|video|playback)", t):
        return act("media", "stop")
    if re.fullmatch(r"(?:play )?(?:the )?next(?: (?:track|song))?|skip(?: (?:this|the) (?:track|song))?", t):
        return act("media", "next", "Next.")
    if re.fullmatch(r"(?:play )?(?:the )?previous(?: (?:track|song))?", t):
        return act("media", "prev", "Previous.")

    # ---------- timers and reminders
    m = (re.fullmatch(rf"(?:set |start )?(?:a |the )?timer (?:for|to) (?:{SPAN})", t)
         or re.fullmatch(rf"(?:set |start )?(?:a |an )?(?:{SPAN}) timer", t))
    if m and (s := _span(*m.groups())):
        return act("remind", f"+{s[0]} | your {re.sub(r" (\w+?)s?$", r"-\1", s[1])} timer is up", f"Timer set for {s[1]}.")
    m = (re.fullmatch(rf"remind me in (?:{SPAN}) (?:to|about) (?P<what>.+)", t)
         or re.fullmatch(rf"remind me (?:to|about) (?P<what>.+) in (?:{SPAN})", t))
    if m:
        what = m["what"]
        if s := _span(*[g for i, g in enumerate(m.groups(), 1) if i != m.re.groupindex["what"]]):
            return act("remind", f"+{s[0]} | {what}", f"I'll remind you in {s[1]}: {what}.")

    # ---------- computer
    if re.fullmatch(r"(?:take|make) a screenshot|screenshot", t):
        return act("screenshot", "", "Screenshot saved.")
    if re.fullmatch(r"lock (?:the |my )?(?:computer|pc|screen)", t):
        return act("lock_pc", "", "Locking.")
    m = re.fullmatch(r"(?:turn on |switch to |enable )?(?:the )?(dark|light) (?:theme|mode)", t)
    if m:
        return act("theme", m[1])
    if re.fullmatch(r"(?:show (?:me )?the desktop|minimi[sz]e (?:all|everything|all windows))", t):
        return act("window", "desktop")

    # ---------- weather
    m = re.fullmatch(r"(?:what(?:'s| is) )?(?:the )?weather(?: like)?(?: (today|tomorrow|now))?"
                     r"(?: (?:in|for) ([a-z][a-z .'-]{1,40}?))?(?: (today|tomorrow|now|right now))?", t)
    if m:
        when = {"today": "сегодня", "tomorrow": "завтра"}.get(m[1] or m[3] or "", "сейчас")
        return act("weather", f"{(m[2] or '').title()} | {when}")

    # ---------- open a site or a program
    m = re.fullmatch(r"(?:open|launch|start) (?:the )?([a-z0-9][\w .+-]{1,30})", t)
    if m:
        what = m[1].strip()
        if what in SITES:
            return act("open_site", SITES[what], f"Opening {what}.")
        if re.fullmatch(r"[\w-]+(?:\.[\w-]+)*\.[a-z]{2,10}", what):
            return act("open_site", what, f"Opening {what}.")
        if not NOT_APPS.search(what):
            return act("open_app", APPS.get(what, what), f"Opening {what}.")
    return None
