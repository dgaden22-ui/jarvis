"""Настроение по лицу: спокойствие, улыбка, усталость, раздражение, удивление — локально, видео никуда не уходит."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import camera_watch  # noqa: E402

NAME = "mood"
POWER = True
DESCRIPTION = ("распознавание настроения по лицу через веб-камеру (спокойствие, улыбка, усталость, раздражение, удивление), всё локально. "
               "Пока включено: тон твоих ответов подстраивается (уставшему — короче и мягче), раз в полчаса при хмуром лице или усталости "
               "Джарвис мягко предлагает размяться, ведётся статистика за день и показывается карточкой «Настроение» в главном окне. "
               "Аргумент: on — включить («включи распознавание эмоций»); off — выключить; today — статистика за сегодня голосом; "
               "now — какое настроение сейчас.")
EXAMPLE = "[[mood: on]]"


def start(ctx: dict):
    camera_watch.init(ctx)


def run(arg: str, ctx: dict):
    camera_watch.init(ctx)
    cmd = (arg or "on").strip().lower().split()[0]
    if cmd in ("off", "stop", "выкл"):
        c = camera_watch.set_flags(emotions=False)
        if not c.get("presence"):
            camera_watch.stop()
        return "Распознавание настроения выключил."
    if cmd in ("today", "stats", "статистика"):
        return camera_watch.summary_text()
    if cmd == "now":
        s = camera_watch.stats()
        if not s["now"]:
            return "Сейчас настроение не определяю: слежение выключено или вас нет в кадре."
        return f"По лицу сейчас: {camera_watch.RU.get(s['now'], s['now'])}."
    if cmd not in ("on", "start", "вкл"):
        return "Не понял: скажите «включи распознавание эмоций», «выключи» или «статистика настроения за сегодня»."
    if not camera_watch.installed():
        return "Камера не готова: нужна установка камеры и записанное лицо владельца («запиши моё лицо, пользователь»)."
    camera_watch.set_flags(emotions=True)
    if camera_watch.running():       # скрипт подхватит настройку сам, за 3 секунды
        return "Включил распознавание настроения. Статистика — в карточке «Настроение» в главном окне."
    camera_watch.start()
    return "Включил распознавание настроения по камере. Статистика — в карточке «Настроение» в главном окне."
