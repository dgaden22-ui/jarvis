"""Диктовка: напечатать текст в окне, где стоит курсор."""
import time

import win_utils as w

NAME = "type_text"
DESCRIPTION = ("напечатать текст там, где сейчас стоит курсор (в документе, чате, поле ввода); аргумент — "
               "готовый текст с правильной пунктуацией. Используй, когда просят «напечатай», «напиши в чат», «продиктую».")
EXAMPLE = "[[type_text: Привет! Буду через десять минут.]]"


def run(arg: str, ctx: dict):
    text = arg.strip()
    if not text:
        return "Не понял, что напечатать."
    w.set_clipboard(text)
    w.leave_jarvis_window()   # вернуться в окно, где пользователь печатал
    time.sleep(0.2)
    w.press("ctrl", "v")
    return None
