"""Вслух — кратко, подробности — на экране (31.12.2026, просьба пользователь: «пусть читает краткую выдержку, без номеров рейсов»).

drop_codes — убирает из озвучки номера рейсов, броней, заказов (на экране они остаются);
plain      — короткое название записи; draft — длинный черновик сообщения; report — итог нескольких записей одной фразой.
"""
from __future__ import annotations

import re

# авиакомпании: по коду из двух знаков номер рейса не спутать с моделью техники
_AIR = "S7|SU|U6|DP|UT|N4|WZ|5N|FV|A4|EO|IO|ZF|7R|Y7|HZ|R3|D2|TK|PC|EK|FZ|QR|EY|G9|CA|MU|CZ|HU|3U|KC|HY|B2|J2|JU|SQ|TG|CX|MS|6E|AI"
_NUM = r"(?:№\s*|номер\s+|N\s*)?"
_CODE_RE = re.compile(
    # «бронь OCFZLA», «код брони: ABC123», «PNR …»
    rf"(?:\s*[,;—-])?\s*\b(?:(?:номер|код)\s+)?(?:брон[ьи]|бронировани[ея]|PNR)\s*[:—-]?\s*{_NUM}(?-i:(?=[A-ZА-Я0-9]*[A-ZА-Я0-9]{{5}})[A-ZА-Я0-9]{{5,10}})\b"
    # «заказ MK3YP47», «билет № 4212345678»: слово оставляем, код — нет
    rf"|(?<=\bзаказ)\s*[:—-]?\s*{_NUM}(?-i:(?=[A-Z0-9]*\d)[A-Z0-9]{{6,}})\b"
    rf"|(?<=\bбилет)\s*[:—-]?\s*{_NUM}\d[\d -]{{7,}}\d\b"
    # «S7 5014», «рейс SU-1402»
    rf"|(?-i:(?<![\w-])(?:{_AIR})[ \u00a0-]?\d{{3,4}}(?![\w:.,]*\d))", re.I)
# спросили именно номер — тогда читаем
ASK_RE = re.compile(r"\bномер|\bкод(?:а|ом|ы)?\b|\bpnr\b|какой\s+(?:\w+\s+)?рейс|какая\s+(?:\w+\s+)?бронь|продиктуй|дословно|полностью|целиком", re.I)
KEEP = {"on": False}


def heard(text: str):
    """Новая реплика пользователя: нужны ли ему номера вслух."""
    KEEP["on"] = bool(ASK_RE.search(text or ""))


def _tidy(t: str) -> str:
    t = re.sub(r"\(\s*[,;]*\s*\)|«\s*»", "", t)
    t = re.sub(r"\s+([,.!?:;…)])", r"\1", t)
    t = re.sub(r"([,;:])(?:\s*[,;])+", r"\1", t)
    t = re.sub(r"[,;:]\s*([.!?])", r"\1", t)
    return re.sub(r"[ \t\u00a0]{2,}", " ", t).strip(" ,;")


def drop_codes(text: str) -> str:
    if not text or not _CODE_RE.search(text):
        return text
    t = _tidy(_CODE_RE.sub("", text))
    return t if re.search(r"\w", t) else text


def for_voice(text: str) -> str:
    return text if KEEP["on"] else drop_codes(text)


def plain(title: str, words: int = 9) -> str:
    """Название для голоса: без скобок, кодов и длинного хвоста."""
    t = re.sub(r"\([^()]*\)", "", title or "")
    t = _tidy(_CODE_RE.sub("", t)).strip(" ,;:—-") or (title or "").strip()
    w = t.split()
    return t if len(w) <= words + 2 else " ".join(w[:words]).rstrip(" ,;:—-")


_N = {1: ("один", "одну", "одно"), 2: ("два", "две", "два"), 3: ("три",) * 3, 4: ("четыре",) * 3, 5: ("пять",) * 3, 6: ("шесть",) * 3,
      7: ("семь",) * 3, 8: ("восемь",) * 3, 9: ("девять",) * 3, 10: ("десять",) * 3}


def count(n: int, forms: tuple, gender: int) -> str:
    """count(4, ("событие", "события", "событий"), 2) → «четыре события». gender: 0 м, 1 ж, 2 ср."""
    k = 2 if n % 10 in (0, 5, 6, 7, 8, 9) or 11 <= n % 100 <= 14 else 0 if n % 10 == 1 else 1
    return f"{_N[n][gender] if n in _N else n} {forms[k]}"


DRAFT_RE = re.compile(r"^(.*?)Текст: (.*?)\s*(Отправить(?:, [^?]{1,20})?\?)$", re.S)


def draft(ask: str, limit: int = 25) -> str:
    """Черновик сообщения: длинный текст — на экране, вслух — кому и начало. Пусто — читать как есть."""
    m = DRAFT_RE.match((ask or "").strip())
    if not m or len(m[2].split()) <= limit:
        return ""
    start = " ".join(m[2].strip("«» ").split()[:8]).rstrip(" ,;:—-.!?…")
    return f"{m[1]}Начинается так: «{start}…», весь текст на экране. {m[3]}"


_OK_RE = re.compile(r"^(Добавил в календарь|Перенёс|Добавил|Поставил|Создал|Задача)\b")


def report(outs: list) -> tuple[str, str]:
    """Ответы умений о сделанных записях → (что сказать, что показать). Неудачи звучат всегда."""
    outs = [str(o).strip() for o in outs if o]
    if len(outs) < 2:
        full = outs[0] if outs else ""
        m = re.match(r"^(Добавил в календарь: )(.*)(, (?:сегодня|завтра|послезавтра|в |во |\d).*)$", full, re.S)
        said = m[1] + plain(m[2]) + m[3] if m else drop_codes(full)
        return said, (full if said != full else "")
    good = [o for o in outs if _OK_RE.match(o)]
    bad = [o for o in outs if o not in good]
    if len(good) < 2:
        return " ".join(drop_codes(o) for o in outs), ""
    if all(o.startswith("Добавил в календарь") for o in good):
        say = "Добавил в календарь " + count(len(good), ("событие", "события", "событий"), 2) + "."
    else:
        say = "Сделал " + count(len(good), ("запись", "записи", "записей"), 1) + "."
    if any("уже есть «" in o for o in good):
        say += " Есть совпадения по времени, посмотрите на экране."
    return " ".join([say] + [drop_codes(o) for o in bad]), "\n".join(f"- {o}" for o in outs)
