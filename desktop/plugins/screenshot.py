"""Сохранить скриншот экрана (как Win+PrintScreen) в «Изображения → Снимки экрана»."""
import ctypes
import time

NAME = "screenshot"
DESCRIPTION = "сделать скриншот всего экрана и сохранить его в папку «Изображения → Снимки экрана»; аргумент не нужен."
EXAMPLE = "[[screenshot]]"

VK_LWIN, VK_SNAPSHOT = 0x5B, 0x2C


def run(arg: str, ctx: dict):
    u = ctypes.windll.user32
    time.sleep(0.3)
    u.keybd_event(VK_LWIN, 0, 0, 0)
    u.keybd_event(VK_SNAPSHOT, 0, 0, 0)
    time.sleep(0.05)
    u.keybd_event(VK_SNAPSHOT, 0, 2, 0)
    u.keybd_event(VK_LWIN, 0, 2, 0)
    return None
