"""Джарвис переспрашивает перед важным (28.12.2026, просьба пользователь): запись, отправка и удаление — только после «да».

Мозг ставит тег действия как обычно, а этот модуль придерживает его и задаёт вопрос. «Да» — действие выполняется сразу,
без мозга; «нет» — отменяется; поправка («не среда, а четверг») уходит мозгу вместе с придержанным действием.
Касается только просьб из окна Джарвиса: с телефона и по расписанию всё работает по-прежнему.
Умения со своим «да» (запись в 1С, почта, удаление из календаря, питание) здесь не дублируются.
Выключить: в config.json "confirm_important": false.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import date

import lang
import voice_brief

TTL = 120                                       # секунд ждём «да»: потом старое «да» уже ничего не запустит
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
DAYS = ["в понедельник", "во вторник", "в среду", "в четверг", "в пятницу", "в субботу", "в воскресенье"]
CORRECT = ". Is that right?" if lang.EN else ". Верно?"
_LOCK = threading.Lock()
_PENDING: dict = {}                             # {"items": [(имя, аргумент)], "ask": вопрос, "at": время, "chat": id чата}

_YES = r"(?:да|ага|угу|верно|вс[её] верно|правильно|вс[её] правильно|подтверждаю|конечно|давай|можно|точно|хорошо|ок|окей|" \
       r"отправляй|отправь|записывай|запиши|удаляй|удали|добавляй|добавь|переноси|перенеси|выполняй|делай|сделай)"
YES_RE = re.compile(rf"^(?:джарвис )?{_YES}(?: {_YES})*(?: пожалуйста| джарвис| спасибо)*$")
YES_START_RE = re.compile(r"^(?:jarvis )?(?:yes|yeah|yep|correct|confirm|go ahead)\b(?! no)|^(?:джарвис )?(?:да|ага|верно|вс[её] верно|правильно|подтверждаю|конечно)\b(?! нет)")
YES_EN = re.compile(r"^(?:jarvis )?(?:yes|yeah|yep|sure|correct|right|that s right|go ahead|do it|confirm|okay|ok)(?: please| jarvis| do it| go ahead)*$")
NO_EN = re.compile(r"^(?:jarvis )?(?:no|nope|cancel|stop|don t|do not|never mind|forget it)(?: (?:thanks|thank you|jarvis|cancel|don t))*$")
NO_RE = re.compile(r"^(?:джарвис )?(?:нет |не )?(?:нет|не надо|не нужно|отмена|отмени|отменяй|стоп|передумал\w*|не отправляй|"
                   r"не записывай|не удаляй|не добавляй|не переноси|забудь|не делай)(?: (?:не надо|спасибо|джарвис|отмена|пожалуйста))*$")
# Поправка к только что сказанному: «нет, не среда, а четверг», «точнее, в три», «я имел в виду Петрова»
FIX_RE = re.compile(r"^(?:ой |нет |да нет |джарвис |а |ну )*(?:не (?:на |в |во |к |с |для )?\S+(?: \S+){0,3} а (?!что|как|где|когда|почему)|"
                    r"(?:точнее|вернее|то есть|поправка|исправь|я (?:имел|имела) в виду|я оговорил\w*|ошибся|ошиблась)\b|"
                    r"(?:лучше|давай лучше|пусть лучше) (?:на|в|к|другой|другое)\b)|^(?:ой )?нет (?:на|в|во|к|с) ")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-zа-я:]+", " ", (text or "").lower().replace("ё", "е"))).strip()


def is_fix(text: str) -> bool:
    return bool(FIX_RE.search(norm(text)))


def when(s: str) -> str:
    """«2026-12-30 15:00» → «в среду, 30 декабря, в 15:00»."""
    m = re.match(r"\s*(\d{4})-(\d\d)-(\d\d)(?:[ T]+(\d{1,2}:\d\d))?", s or "")
    if not m:
        return (s or "").strip()
    try:
        d = date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return s.strip()
    if lang.EN:
        return f"{d:%A}, {d:%B} {d.day}" + (f", at {m[4]}" if m[4] else "")
    return f"{DAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]}" + (f", в {m[4]}" if m[4] else "")


def question(name: str, arg: str) -> str:
    """Что сказать перед действием. Пусто — действие обычное, переспрашивать не надо."""
    p = [x.strip() for x in (arg or "").split("|")]
    cmd = p[0].lower()
    g = lambda i: p[i] if len(p) > i else ""  # noqa: E731
    if lang.EN:
        return _question_en(name, arg, cmd, g)
    if name == "calendar":
        if cmd == "add" and g(2):
            return f"Записываю в календарь: {g(2)}, {when(g(1))}"
        if cmd == "move" and g(2):
            return f"Переношу «{g(1)}», новое время: {when(g(2))}"
    if name == "yougile" and cmd == "add" and g(1):
        due = when(g(2)) if g(2) else ""
        return f"Ставлю задачу в YouGile: {g(1)}" + (f", срок {due}" if due else "") + (f", исполнитель {g(4)}" if g(4) else "")
    if name == "personal" and cmd == "del" and g(1):
        return f"Удаляю дело «{g(1)}»"
    if name == "forget" and arg.strip():
        return "Забываю всё, что помню о вас" if arg.strip().lower() == "all" else f"Забываю всё про «{arg.strip()}»"
    if name == "reminders" and arg.strip().lower().startswith("cancel"):
        n = arg.strip().split(maxsplit=1)[1:] or [""]
        return "Отменяю все напоминания" if n[0].lower() in ("all", "") else f"Отменяю напоминание номер {n[0]}"
    if name == "expenses" and cmd == "undo":
        return "Удаляю последнюю запись о расходах"
    if name in ("routines", "scene") and cmd in ("delete", "remove"):
        return f"Удаляю {'поручение' if name == 'routines' else 'сценарий'} «{g(1)}»"
    return ""


def _question_en(name: str, arg: str, cmd: str, g) -> str:
    """То же по-английски: набор действий обязан совпадать с question() (tests/test_english.py)."""
    if name == "calendar" and cmd in ("add", "move") and g(2):
        return f"Adding to the calendar: {g(2)}, {when(g(1))}" if cmd == "add" else f"Moving “{g(1)}” to {when(g(2))}"
    if name == "yougile" and cmd == "add" and g(1):
        return f"Adding a YouGile task: {g(1)}" + (f", due {when(g(2))}" if g(2) else "") + (f", assigned to {g(4)}" if g(4) else "")
    if name == "personal" and cmd == "del" and g(1):
        return f"Deleting the to-do “{g(1)}”"
    if name == "forget" and arg.strip():
        return "Forgetting everything I remember about you" if arg.strip().lower() == "all" else f"Forgetting everything about “{arg.strip()}”"
    if name == "reminders" and arg.strip().lower().startswith("cancel"):
        n = (arg.strip().split(maxsplit=1)[1:] or [""])[0]
        return "Cancelling all reminders" if n.lower() in ("all", "") else f"Cancelling reminder number {n}"
    if name == "expenses" and cmd == "undo":
        return "Deleting the last expense"
    if name in ("routines", "scene") and cmd in ("delete", "remove"):
        return f"Deleting the {'routine' if name == 'routines' else 'scene'} “{g(1)}”"
    return ""


def _short(name: str, arg: str, q: str) -> str:
    """Тот же вопрос для голоса: без скобок, номеров рейсов и броней."""
    if name == "telegram":
        return voice_brief.draft(q) or q
    p = [x.strip() for x in arg.split("|")]
    i = {("calendar", "add"): 2, ("calendar", "move"): 1, ("yougile", "add"): 1}.get((name, p[0].lower()))
    if i is None or len(p) <= i:
        return q
    p[i] = voice_brief.plain(p[i])
    return question(name, " | ".join(p)) or q


def _span(args: list) -> str:
    """Даты нескольких записей: «с 1 по 7 марта»."""
    ds = sorted(m[0] for a in args for m in [re.search(r"\d{4}-\d\d-\d\d", a.split("|")[1] if "|" in a else "")] if m)
    try:
        a, b = date.fromisoformat(ds[0]), date.fromisoformat(ds[-1])
    except (IndexError, ValueError):
        return ""
    if a == b:
        return f", {when(ds[0])}"
    return f", с {a.day}{'' if (a.month, a.year) == (b.month, b.year) else ' ' + MONTHS[a.month - 1]} по {b.day} {MONTHS[b.month - 1]}"


def aloud(items: list) -> str:
    """Вопрос для голоса (31.12.2026): одна запись — коротко, много — сколько и на какие даты. Удаления называются всегда."""
    short = [_short(*it) for it in items]
    if not lang.EN and len(items) > 1 and len(" ".join(short).split()) > 22:
        cal = [i for i, (n, a, _) in enumerate(items) if n == "calendar" and a.lower().startswith("add")]
        todo = [i for i, (n, _, _) in enumerate(items) if n == "yougile"]
        lines = []
        if len(cal) > 1:
            lines.append("Записываю в календарь " + voice_brief.count(len(cal), ("событие", "события", "событий"), 2)
                         + _span([items[i][1] for i in cal]))
        if len(todo) > 1:
            lines.append("Ставлю в YouGile " + voice_brief.count(len(todo), ("задачу", "задачи", "задач"), 1))
        done = (cal if len(cal) > 1 else []) + (todo if len(todo) > 1 else [])
        short = lines + [s for i, s in enumerate(short) if i not in done]
    ask = "; ".join(short)
    return ask + ("" if ask.endswith("?") else CORRECT)


def hold(items: list, chat: str) -> tuple[str, str]:
    """Придержать действия. items: [(имя, аргумент, полный вопрос)]. Вернуть (вопрос вслух, полный список для экрана или '')."""
    ask = "; ".join(q for _, _, q in items)
    ask = ask + ("" if ask.endswith("?") else CORRECT)
    said = aloud(items)
    with _LOCK:
        _PENDING.clear()
        _PENDING.update(items=[(n, a) for n, a, _ in items], ask=ask, at=time.time(), chat=chat)
    return said, ("" if said == ask else "\n".join(f"- {q}" for _, _, q in items))


def back(p: dict, reading: str = ""):
    """Пользователь попросил «подробнее»: вопрос остаётся в силе, время ожидания — после чтения."""
    with _LOCK:
        if not _PENDING:
            _PENDING.update(p, at=time.time() + len(reading) / 14)


def take(chat: str) -> dict | None:
    """Забрать придержанное (один раз). None — ничего не ждёт, истекло или спрашивали в другом чате."""
    with _LOCK:
        if not _PENDING:
            return None
        p = dict(_PENDING)
        _PENDING.clear()
    return p if time.time() - p["at"] < TTL and p["chat"] == chat else None


def answer(text: str) -> str:
    t = norm(text)
    if YES_RE.match(t) or YES_EN.match(t):
        return "yes"
    return "no" if NO_RE.match(t) or NO_EN.match(t) else "other"


def hint(p: dict | None, text: str) -> str:
    """Мозгу: что придержано и что делать с поправкой."""
    if p:
        tags = " ".join(f"[[{n}: {a}]]" for n, a in p["items"])
        return (f"\n(Ты только что переспросил: «{p['ask']}» Действие ещё НЕ выполнено: {tags}. Если это поправка — поставь тот же "
                "тег, изменив только то, что назвал пользователь, остальное оставь как было. Если он согласился — поставь тег без "
                "изменений. Если спрашивает об этом действии — коротко ответь и поставь тег без изменений. Если говорит о другом — забудь это действие.)")
    if is_fix(text):
        return ("\n(Похоже на поправку к предыдущему: измени только названное, остальное (кто, где, когда, текст) оставь прежним и не "
                "переспрашивай. Подготовленное, но не выполненное — подготовь заново с поправкой; уже выполненное — исправь: "
                "перенеси или замени, не создавай второе такое же.)")
    return ""


BRAIN_HINT = ("\n(Записи в календарь, задачи, отправку сообщений и удаление Джарвис сам переспросит перед выполнением: просто поставь "
              "тег, сам не спрашивай подтверждения, не говори, что уже сделал, и не перечисляй эти записи: Джарвис назовёт их коротко, "
              "а полный список покажет на экране. На умения с отдельным confirm это не распространяется.)")
