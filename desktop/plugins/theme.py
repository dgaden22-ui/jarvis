"""Тёмная или светлая тема Windows."""
import winreg

import win_utils as w

NAME = "theme"
DESCRIPTION = "тема оформления Windows; аргумент: dark (тёмная), light (светлая), toggle (переключить)."
EXAMPLE = "[[theme: dark]]"

KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def run(arg: str, ctx: dict):
    a = arg.strip().lower()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
        if a == "toggle":
            try:
                light = winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
            except OSError:
                light = 1
            a = "dark" if light else "light"
        if a not in ("dark", "light"):
            return "Не понял, какую тему включить."
        val = 0 if a == "dark" else 1
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, val)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, val)
    # Сообщаем Windows, что настройки поменялись, чтобы панель задач перекрасилась сразу
    w.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 500, None)
    return None
