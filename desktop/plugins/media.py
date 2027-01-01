"""Управление музыкой и видео (работает со Spotify, YouTube, Яндекс Музыкой и др.)."""
import ctypes
import time

NAME = "media"
DESCRIPTION = "управление музыкой или видео; аргумент: pause (пауза или продолжить), next (следующий трек), prev (предыдущий), stop."
EXAMPLE = "[[media: next]]"

KEYS = {"pause": 0xB3, "play": 0xB3, "next": 0xB0, "prev": 0xB1, "previous": 0xB1, "stop": 0xB2}


def run(arg: str, ctx: dict):
    a = arg.strip().lower()
    # играет Яндекс Музыка (плеер Джарвиса в колонках) — управляем им
    try:
        import yamusic
        if yamusic.PLAYER.active() and a in ("pause", "play", "next", "prev", "previous", "stop"):
            yamusic.PLAYER.command(a)
            return None
    except ImportError:
        pass
    # музыка играет во встроенном плеере окна Джарвиса — управляем им напрямую
    pl = getattr(ctx.get("core"), "player", None) or {}
    if pl.get("on") and time.time() - pl.get("ui_at", 0) < 8 and a in ("pause", "play", "next", "prev", "previous", "stop"):
        cmd = {"play": "pause", "previous": "prev"}.get(a, a)
        ctx["core"].events.push({"type": "music", "cmd": cmd})
        return None
    try:                                              # песня с YouTube во встроенном браузере (31.12)
        import yt_play
        if yt_play.command({"previous": "prev"}.get(a, a)):
            return None
    except Exception:  # noqa: BLE001
        pass
    key = KEYS.get(a)
    if key is None:
        return "Не понял, что сделать с музыкой."
    u = ctypes.windll.user32
    u.keybd_event(key, 0, 0, 0)
    time.sleep(0.02)
    u.keybd_event(key, 0, 2, 0)
    return None
