"""Громкость Windows."""
import win_utils as w

NAME = "volume"
DESCRIPTION = ("громкость. Аргумент: up (громче), down (тише), mute (выключить или включить звук), "
               "max, min, или число от 0 до 100 — установить точный уровень.")
EXAMPLE = "[[volume: 30]]"


def run(arg: str, ctx: dict):
    a = arg.strip().lower().rstrip("%")
    if a.isdigit():
        level = max(0, min(100, int(a)))
        if not w.set_volume(level):        # точная установка; если не вышло — «нажатиями» клавиш
            w.tap("vol_down", 50)          # сначала в ноль (каждый шаг — 2%)
            w.tap("vol_up", round(level / 2))
    elif a in ("up", "громче"):
        w.tap("vol_up", 5)             # ~10%
    elif a in ("down", "тише"):
        w.tap("vol_down", 5)
    elif a in ("mute", "unmute", "выкл"):
        w.tap("vol_mute")
    elif a == "max":
        w.tap("vol_up", 50)
    elif a == "min":
        w.tap("vol_down", 50)
    else:
        return "Не понял, что сделать со звуком."
    return None
