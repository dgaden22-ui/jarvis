"""Открыть программу Windows.

Сначала ищет среди известных названий, затем — среди ярлыков меню «Пуск»,
поэтому откроет почти любую установленную программу («телеграм», «стим», «ворд»...).
"""
import os
import subprocess
from pathlib import Path

NAME = "open_app"
DESCRIPTION = ("открыть программу на компьютере; аргумент — её название как в меню «Пуск» "
               "(например: блокнот, калькулятор, проводник, диспетчер задач, параметры, "
               "Telegram, Steam, Word, Chrome, Spotify).")
EXAMPLE = "[[open_app: калькулятор]]"

KNOWN = {
    "блокнот": "notepad", "notepad": "notepad",
    "калькулятор": "calc", "calculator": "calc",
    "проводник": "explorer", "мой компьютер": "explorer", "explorer": "explorer",
    "paint": "mspaint", "паинт": "mspaint", "пэйнт": "mspaint",
    "диспетчер задач": "taskmgr", "task manager": "taskmgr",
    "параметры": "ms-settings:", "настройки": "ms-settings:", "settings": "ms-settings:",
    "панель управления": "control",
    "командная строка": "cmd", "терминал": "wt", "powershell": "powershell",
    "загрузки": str(Path.home() / "Downloads"),
    "документы": str(Path.home() / "Documents"),
    "рабочий стол": str(Path.home() / "Desktop"),
    "музыка": str(Path.home() / "Music"),
    "видео": str(Path.home() / "Videos"),
    "изображения": str(Path.home() / "Pictures"),
}

# Русские названия популярных программ -> как они называются в «Пуске»
ALIASES = {
    "телеграм": "telegram", "телеграмм": "telegram", "стим": "steam", "ворд": "word",
    "эксель": "excel", "хром": "chrome", "гугл хром": "chrome", "спотифай": "spotify",
    "дискорд": "discord", "зум": "zoom", "вскод": "visual studio code", "vs code": "visual studio code",
    "обс": "obs", "яндекс браузер": "yandex", "яндекс": "yandex", "опера": "opera",
    "файрфокс": "firefox", "эдж": "edge", "ватсап": "whatsapp", "вотсап": "whatsapp",
    "пауэрпоинт": "powerpoint", "аутлук": "outlook", "вк": "vk", "фотошоп": "photoshop",
}


def _start_menu_shortcuts():
    dirs = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path.home() / "Desktop",
    ]
    for d in dirs:
        if d.exists():
            yield from d.rglob("*.lnk")
            yield from d.rglob("*.url")


def run(arg: str, ctx: dict):
    name = arg.strip().strip('"\'').lower()
    if not name:
        return "Не понял, какую программу открыть."

    if name in KNOWN:
        target = KNOWN[name]
        if target.endswith(":") or os.path.isdir(target):
            os.startfile(target)
        else:
            subprocess.Popen(target, shell=True)
        return None

    query = ALIASES.get(name, name)
    best = None
    for lnk in _start_menu_shortcuts():
        stem = lnk.stem.lower()
        if "uninstall" in stem or "удал" in stem:
            continue
        if stem == query:
            best = lnk
            break
        if query in stem and (best is None or len(stem) < len(best.stem)):
            best = lnk
    if best:
        os.startfile(str(best))
        return None

    try:  # последняя попытка: вдруг это команда, которую знает Windows
        os.startfile(query)
        return None
    except OSError:
        return f"Не нашёл программу «{arg}» на этом компьютере."
