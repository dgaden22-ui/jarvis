"""Переключить раскладку клавиатуры (как Win+Пробел)."""
import win_utils as w

NAME = "keyboard_layout"
DESCRIPTION = "переключить раскладку клавиатуры (русская/английская); аргумент не нужен."
EXAMPLE = "[[keyboard_layout]]"


def run(arg: str, ctx: dict):
    w.leave_jarvis_window()
    w.press("win", "space")
    return None
