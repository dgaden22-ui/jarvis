"""Заметки: файл «Заметки Джарвиса.txt» в папке «Документы»."""
import os
from datetime import datetime
from pathlib import Path

import screen_md

NAME = "notes"
DESCRIPTION = ("заметки в текстовом файле. Аргумент: add | текст — записать заметку; "
               "read — прочитать последние пять (будут произнесены сами); open — открыть файл заметок.")
EXAMPLE = "[[notes: add | купить молоко]]"

FILE = Path.home() / "Documents" / "Заметки Джарвиса.txt"


def run(arg: str, ctx: dict):
    cmd, _, text = arg.partition("|")
    cmd = cmd.strip().lower()
    FILE.parent.mkdir(parents=True, exist_ok=True)
    if cmd == "add":
        if not text.strip():
            return "Не понял, что записать."
        with FILE.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%d.%m.%Y %H:%M} — {text.strip()}\n")
        return None
    if cmd == "open":
        if not FILE.exists():
            FILE.write_text("", encoding="utf-8")
        os.startfile(str(FILE))
        return None
    lines = [ln.strip() for ln in FILE.read_text(encoding="utf-8").splitlines() if ln.strip()] \
        if FILE.exists() else []
    if not lines:
        return "Заметок пока нет."

    def pretty(ln):                                         # «22.12.2026 14:05 — текст» → «22.12 14:05 — текст»
        when, sep, body = ln.partition(" — ")
        return f"{when[:5]}{when[10:]} — {body}" if sep and when[:1].isdigit() and len(when) == 16 else ln
    shown = screen_md.show(ctx, lambda: screen_md.bullets([pretty(ln) for ln in lines[-15:][::-1]]))
    if screen_md.brief(ctx, shown):
        return f"Последние заметки, всего их {len(lines)}:" if len(lines) > 15 else "Ваши заметки:"
    last = [ln.split(" — ", 1)[-1] for ln in lines[-5:]]
    return "Последние заметки: " + "; ".join(last) + "."
