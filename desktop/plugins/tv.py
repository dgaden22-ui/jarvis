"""Телевизор на Android TV / Google TV (Xiaomi, Sony, Philips, TCL, Haier…) по домашней сети.

Работает так же, как приложение-пульт Google TV на телефоне: один раз связываемся по коду с экрана
(«Подключить телевизор.bat»), дальше Джарвис нажимает «кнопки пульта» сам.
Нужен пакет androidtvremote2 (ставится через requirements.txt).
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import asyncio
import json
import re
import threading
from pathlib import Path

NAME = "tv"
DESCRIPTION = ("телевизор (Android TV по домашней сети): включение, громкость, каналы и ЗАПУСК ПРИЛОЖЕНИЙ на телевизоре "
               "(YouTube, Кинопоиск и др.) — пульт голосом. «Включи на нём ютуб», «открой на телевизоре кинопоиск» — "
               "это app. Аргумент: on / off — включить, выключить; "
               "volume up / volume down / volume 15 (точный уровень) / mute; channel up / channel down; "
               "key home / back / ok / up / down / left / right / play / pause / next / prev; "
               "app youtube (или кинопоиск, ivi, okko, wink, кион, netflix и др.); input — выбор источника (HDMI); "
               "status — включён ли и что открыто. Если телевизоров несколько, добавь через «|» какой: "
               "комната или название (on | спальня, app youtube | гостиная), для всех — «| все». "
               "Используй, когда просят что-то сделать с телевизором.")
EXAMPLE = "[[tv: app youtube]]"

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SETTINGS = DATA / "tv.json"
CERT, KEY = DATA / "tv_cert.pem", DATA / "tv_key.pem"
LOCK = threading.Lock()

KEYS = {
    "home": "HOME", "back": "BACK", "ok": "DPAD_CENTER", "enter": "DPAD_CENTER",
    "up": "DPAD_UP", "down": "DPAD_DOWN", "left": "DPAD_LEFT", "right": "DPAD_RIGHT",
    "play": "MEDIA_PLAY_PAUSE", "pause": "MEDIA_PLAY_PAUSE", "playpause": "MEDIA_PLAY_PAUSE",
    "stop": "MEDIA_STOP", "next": "MEDIA_NEXT", "prev": "MEDIA_PREVIOUS",
    "forward": "MEDIA_FAST_FORWARD", "rewind": "MEDIA_REWIND", "menu": "MENU", "settings": "SETTINGS",
    "input": "TV_INPUT", "mute": "VOLUME_MUTE", "power": "POWER",
}

# Приложения: ссылка или имя пакета Android. Свои можно добавить в config.json → "tv": {"apps": {...}}
APPS = {
    "youtube": "https://www.youtube.com", "ютуб": "https://www.youtube.com",
    "кинопоиск": "ru.kinopoisk.tv", "kinopoisk": "ru.kinopoisk.tv",
    "ivi": "ru.ivi.client", "иви": "ru.ivi.client",
    "okko": "ru.more.play", "окко": "ru.more.play",
    "wink": "ru.rt.video.app.tv", "винк": "ru.rt.video.app.tv",
    "кион": "ru.mts.mtstv", "kion": "ru.mts.mtstv",
    "vk видео": "com.vk.tv", "вк видео": "com.vk.tv",
    "netflix": "com.netflix.ninja", "нетфликс": "com.netflix.ninja",
    "плеер": "com.mitv.videoplayer", "настройки": "com.android.tv.settings",
}


class NotSetup(Exception):
    pass


class UnknownTV(Exception):
    pass


def _settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NotSetup


def tvs() -> list[dict]:
    """Список подключённых телевизоров: [{"room": "гостиная", "host": ..., "name": ..., "mac": ...}]."""
    d = _settings()
    if "tvs" in d:
        items = d["tvs"]
    elif d.get("host"):                       # старый формат — один телевизор
        items = [{"room": "", "host": d["host"], "name": d.get("name", ""), "mac": d.get("mac", "")}]
    else:
        items = []
    if not items:
        raise NotSetup
    return items


def save_tvs(items: list[dict]):
    DATA.mkdir(exist_ok=True)
    safe_io.write_text(SETTINGS, json.dumps({"tvs": items}, ensure_ascii=False, indent=1), encoding="utf-8")


def _stem(w: str) -> str:
    w = w.lower().replace("ё", "е")
    return w[:max(4, len(w) - 2)] if len(w) > 4 else w   # «спальне» ~ «спальня», «гостиной» ~ «гостиная»


def pick(where: str) -> list[dict]:
    items = tvs()
    w = where.strip().lower()
    w = re.sub(r"^(в|во|на)\s+", "", w)
    if not w:
        return [items[0]]                     # первый в списке — «основной»
    if w in ("все", "всё", "all", "везде", "все телевизоры"):
        return items
    words = [_stem(x) for x in re.findall(r"\w+", w) if x not in ("телевизор", "тв", "телек")]
    for t in items:
        label = f"{t.get('room', '')} {t.get('name', '')}".lower()
        lw = [_stem(x) for x in re.findall(r"\w+", label)]
        if words and all(any(a.startswith(b) or b.startswith(a) for a in lw) for b in words):
            return [t]
    raise UnknownTV(", ".join(t.get("room") or t.get("name") or t["host"] for t in items))


def make_remote(host: str):
    from androidtvremote2 import AndroidTVRemote
    return AndroidTVRemote("J.A.R.V.I.S.", str(CERT), str(KEY), host)


def _call(fn, timeout: float = 12, tv: dict | None = None):
    """Подключиться к телевизору, выполнить fn(remote) и отключиться."""
    host = (tv or tvs()[0]).get("host")
    if not host or not CERT.exists():
        raise NotSetup

    async def main():
        remote = make_remote(host)
        await asyncio.wait_for(remote.async_connect(), timeout=8)
        try:
            await asyncio.sleep(0.3)             # телевизор присылает своё состояние сразу после подключения
            res = fn(remote)
            if asyncio.iscoroutine(res):
                res = await res
            await asyncio.sleep(0.25)            # дать командам уйти в сеть
            return res
        finally:
            remote.disconnect()

    with LOCK:
        return asyncio.run(asyncio.wait_for(main(), timeout=timeout))


def wake_on_lan(mac: str):
    """«Разбудить» телевизор по сети (если в его настройках включено «Включение по сети»)."""
    import socket
    m = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    if len(m) != 12:
        return False
    packet = b"\xff" * 6 + bytes.fromhex(m) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for port in (9, 7):
            s.sendto(packet, ("255.255.255.255", port))
    return True


def _press(remote, key: str, times: int = 1):
    for _ in range(max(1, times)):
        remote.send_key_command(key)


def _app_target(name: str, cfg: dict) -> str | None:
    name = name.strip().lower()
    apps = {**APPS, **{k.lower(): v for k, v in (cfg.get("apps") or {}).items()}}
    if name in apps:
        return apps[name]
    for k, v in apps.items():
        if name.startswith(k) or k.startswith(name):
            return v
    if re.fullmatch(r"[a-z0-9_]+(\.[a-z0-9_]+)+", name) or name.startswith("http"):
        return name                              # уже имя пакета или ссылка
    return None


def run(arg: str, ctx: dict):
    cfg = ctx["config"].get("tv") or {}
    a, _, where = arg.strip().lower().partition("|")
    try:
        targets = pick(where)
    except NotSetup:
        return "Телевизор ещё не подключён. Запустите файл «Подключить телевизор» в папке Джарвиса."
    except UnknownTV as e:
        return f"Не знаю такой телевизор. Подключены: {e}."
    many = len(tvs()) > 1
    out = []
    for t in targets:
        res = _run_one(a.strip(), cfg, t)
        if res:
            label = t.get("room") or t.get("name") or ""
            out.append(f"{label.capitalize()}: {res}" if many and label and len(targets) > 1 else res)
    return " ".join(out) or None


def _run_one(a: str, cfg: dict, tvd: dict):
    cmd, _, rest = a.partition(" ")
    rest = rest.strip()

    def call(fn, timeout: float = 12):        # тот же call, но для выбранного телевизора
        return _call(fn, timeout, tvd)
    try:
        if cmd in ("on", "off"):
            def power(remote):
                if remote.is_on is None or (cmd == "on") != bool(remote.is_on):
                    remote.send_key_command("POWER")
                    return True
                return False
            try:
                changed = call(power)
            except NotSetup:
                raise
            except Exception:  # noqa: BLE001
                if cmd == "off":
                    return "Телевизор и так выключен."
                # глубокий сон: пробуем разбудить по сети и подключиться ещё раз
                if not wake_on_lan(tvd.get("mac", "")):
                    raise
                import time
                time.sleep(6)
                try:
                    changed = call(power)
                except Exception:  # noqa: BLE001
                    return ("Телевизор не просыпается по сети. Включите в его настройках «Включение по сети» "
                            "(Wake on LAN) — тогда я смогу включать его голосом.")
            if not changed:
                return "Телевизор и так включён." if cmd == "on" else "Телевизор и так выключен."
            return None

        if cmd == "volume":
            if rest in ("up", "down"):
                call(lambda r: _press(r, "VOLUME_UP" if rest == "up" else "VOLUME_DOWN", int(cfg.get("volume_step", 3))))
                return None
            if rest.isdigit():
                target = int(rest)

                def set_level(remote):
                    info = remote.volume_info or {}
                    cur, mx = info.get("level"), info.get("max") or 100
                    if cur is None:
                        return False
                    want = round(target * mx / 100) if mx != 100 else target
                    diff = want - cur
                    _press(remote, "VOLUME_UP" if diff > 0 else "VOLUME_DOWN", min(abs(diff), 60))
                    return True
                return None if call(set_level, timeout=25) else "Телевизор не сообщает громкость — скажите «громче» или «тише»."
        if cmd == "mute" or a == "volume mute":
            call(lambda r: _press(r, "VOLUME_MUTE"))
            return None
        if cmd == "channel":
            call(lambda r: _press(r, "CHANNEL_UP" if rest.startswith("up") else "CHANNEL_DOWN"))
            return None
        if cmd == "key":
            key = KEYS.get(rest.replace(" ", ""))
            if not key:
                return "Не знаю такую кнопку пульта."
            call(lambda r: _press(r, key))
            return None
        if cmd == "input":
            call(lambda r: _press(r, "TV_INPUT"))
            return "Открыл выбор источника на телевизоре."
        if cmd == "app":
            target = _app_target(rest, cfg)
            if not target:
                return f"Не знаю приложение «{rest}» на телевизоре. Его можно добавить в настройки."
            call(lambda r: r.send_launch_app_command(target))
            return None
        if cmd == "status":
            def st(remote):
                return remote.is_on, remote.current_app, remote.volume_info
            on, app, vol = call(st)
            if not on:
                return "Телевизор выключен."
            names = {"com.google.android.youtube.tv": "YouTube", **{v: k for k, v in APPS.items() if "://" not in v}}
            name = names.get(app or "", "")
            text = "Телевизор включён"
            if name or app:
                text += f", открыто {name or app}"
            if vol and vol.get("level") is not None:
                text += f", громкость {vol['level']}"
            return text + "."
        return "Не понял, что сделать с телевизором."
    except NotSetup:
        return "Телевизор ещё не подключён. Запустите файл «Подключить телевизор» в папке Джарвиса."
    except ImportError:
        return "Не установлен компонент для телевизора. Перезапустите Джарвиса через start.bat."
    except Exception as e:  # noqa: BLE001
        print(f"[телевизор] {type(e).__name__}: {e}")
        if "InvalidAuth" in type(e).__name__:
            return "Телевизор забыл Джарвиса. Запустите «Подключить телевизор» ещё раз."
        return "Телевизор не отвечает. Проверьте, что он в той же сети Wi-Fi и не выключен из розетки."
