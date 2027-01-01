"""Звонок с компьютера через телефон: «Джарвис, позвони Иванову» — разговор в колонках и микрофоне ПК.

Как работает: контакты присылает приложение Джарвиса на телефоне (data/phone_contacts.json), номер
передаётся программе Windows «Связь с телефоном» (ссылкой tel:), а она звонит через телефон по Bluetooth.
Нужно: Bluetooth на компьютере и настроенные звонки в «Связи с телефоном».
"""
from __future__ import annotations

import json
import os
import re
from difflib import SequenceMatcher
from pathlib import Path

NAME = "phonecall"
DESCRIPTION = ("Позвонить с компьютера через телефон пользователя (разговор идёт в колонках и микрофоне ПК, "
               "через «Связь с телефоном»). Аргумент: кому — имя как в контактах телефона, в именительном падеже "
               "(«позвони маме» → мама), или номер. Используй, когда просят позвонить и пользователь говорит "
               "с компьютера (не с телефона).")
EXAMPLE = "[[phonecall: Иванов]]"

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "phone_contacts.json"


def _norm(s: str) -> list[str]:
    return re.sub(r"[^a-zа-я0-9 ]", " ", s.lower().replace("ё", "е")).split()


def _score(q: str, n: str) -> float:
    qw, nw = _norm(q), _norm(n)
    if not qw or not nw:
        return 0.0
    if qw == nw:
        return 1.0
    stem = lambda w: w[:max(3, len(w) - 2)]          # падежи: «маме» → «мам»
    if all(any(x.startswith(stem(w)) or w.startswith(stem(x)) for x in nw) for w in qw):
        return 0.9 - 0.02 * abs(len(nw) - len(qw))
    return SequenceMatcher(None, " ".join(qw), " ".join(nw)).ratio() * 0.8


def _find(who: str):
    digits = re.sub(r"[^\d+]", "", who)
    if len(digits) >= 5 and not re.search(r"[a-zа-яё]", who, re.I):
        return who, digits
    try:
        items = json.loads(FILE.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        return "Контактов с телефона ещё нет — откройте приложение Джарвиса на телефоне и дайте доступ к контактам."
    scored = sorted(((_score(who, x["n"]), x["n"], x["p"]) for x in items), reverse=True)
    if not scored or scored[0][0] < 0.6:
        return f"Не нашёл «{who}» в контактах телефона."
    best = scored[0]
    rivals = {n for s, n, _ in scored[1:5] if s >= best[0] - 0.03 and n != best[1]}
    if rivals and best[0] < 1.0:
        return "Нашёл несколько: " + ", ".join([best[1], *sorted(rivals)][:4]) + ". Кому именно?"
    return best[1], best[2]


def run(arg: str, ctx: dict):
    who = (arg or "").strip()
    if not who:
        return "Кому позвонить?"
    res = _find(who)
    if isinstance(res, str):
        return res
    name, num = res
    if os.name != "nt":
        return "Звонок через телефон работает только на Windows."
    try:
        os.startfile("tel:" + num)          # откроется «Связь с телефоном» и позвонит через телефон
    except OSError:
        return ("Не удалось начать звонок: на компьютере не настроена программа «Связь с телефоном». "
                "Установите её из Microsoft Store и включите в ней звонки (нужен Bluetooth).")
    return f"Звоню {name} через телефон."
