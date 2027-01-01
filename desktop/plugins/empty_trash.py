"""Очистить корзину."""
import ctypes

NAME = "empty_trash"
DESCRIPTION = "очистить корзину Windows; ВЫПОЛНЯЙ ТОЛЬКО ПОСЛЕ ЯВНОГО «ДА» ОТ ПОЛЬЗОВАТЕЛЯ; аргумент не нужен."
EXAMPLE = "[[empty_trash]]"


def run(arg: str, ctx: dict):
    # 1 = без подтверждения Windows, 2 = без окна прогресса, 4 = без звука
    res = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 1 | 2 | 4)
    if res not in (0, -2147418113):  # E_UNEXPECTED — корзина уже пуста
        return "Не получилось очистить корзину."
    return None
