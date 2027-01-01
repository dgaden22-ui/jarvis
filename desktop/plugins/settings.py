"""Открыть нужный раздел «Параметров» Windows."""
import os

NAME = "settings"
DESCRIPTION = ("открыть раздел Параметров Windows; аргумент: night_light (ночной свет), notifications "
               "(уведомления и режим «Не беспокоить»), focus (фокусировка), display (экран), sound (звук), "
               "bluetooth, wifi, network, update (обновления), apps (приложения), storage (память), "
               "power (питание), personalization (оформление), mouse, keyboard, language, privacy, about (о системе).")
EXAMPLE = "[[settings: night_light]]"

PAGES = {
    "night_light": "ms-settings:nightlight", "notifications": "ms-settings:notifications",
    "focus": "ms-settings:focus", "display": "ms-settings:display", "sound": "ms-settings:sound",
    "bluetooth": "ms-settings:bluetooth", "wifi": "ms-settings:network-wifi",
    "network": "ms-settings:network", "update": "ms-settings:windowsupdate",
    "apps": "ms-settings:appsfeatures", "storage": "ms-settings:storagesense",
    "power": "ms-settings:powersleep", "personalization": "ms-settings:personalization",
    "mouse": "ms-settings:mousetouchpad", "keyboard": "ms-settings:typing",
    "language": "ms-settings:regionlanguage", "privacy": "ms-settings:privacy",
    "about": "ms-settings:about",
}


def run(arg: str, ctx: dict):
    page = PAGES.get(arg.strip().lower(), "ms-settings:")
    os.startfile(page)
    return None
