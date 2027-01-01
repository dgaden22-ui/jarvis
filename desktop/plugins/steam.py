"""Запуск игр из Steam по названию."""
from __future__ import annotations

import os
import re
import winreg
from difflib import SequenceMatcher
from pathlib import Path

NAME = "steam"
DESCRIPTION = ("запустить игру из Steam; аргумент — название игры, как оно пишется в Steam латиницей "
               "(например: Dota 2, Counter-Strike 2, Cyberpunk 2077). list — перечислить установленные игры.")
EXAMPLE = "[[steam: Dota 2]]"

SKIP = ("steamworks", "redistributable", "proton", "steam linux runtime", "directx")


def _steam_path() -> Path | None:
    for hive, key, value in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
    ):
        try:
            with winreg.OpenKey(hive, key) as k:
                return Path(winreg.QueryValueEx(k, value)[0])
        except OSError:
            continue
    return None


def _games() -> dict[str, str]:
    root = _steam_path()
    if not root:
        return {}
    libs = {root}
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
            libs.add(Path(m.group(1).replace("\\\\", "\\")))
    games = {}
    for lib in libs:
        for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
            text = acf.read_text(encoding="utf-8", errors="ignore")
            name = re.search(r'"name"\s+"([^"]+)"', text)
            appid = re.search(r'"appid"\s+"(\d+)"', text)
            if name and appid and not any(s in name.group(1).lower() for s in SKIP):
                games[name.group(1)] = appid.group(1)
    return games


def _norm(s: str) -> str:
    return re.sub(r"[^a-zа-я0-9]", "", s.lower())


def run(arg: str, ctx: dict):
    games = _games()
    if not games:
        return "Не нашёл Steam или установленных игр."
    q = arg.strip()
    if q.lower() == "list":
        names = sorted(games)
        tail = f" и ещё {len(names) - 10}" if len(names) > 10 else ""
        return "Установлены: " + ", ".join(names[:10]) + tail + "."
    nq = _norm(q)
    best, score = None, 0.0
    for name in games:
        nn = _norm(name)
        s = 1.0 if nq and (nq in nn or nn in nq) else SequenceMatcher(None, nq, nn).ratio()
        if s > score:
            best, score = name, s
    if not best or score < 0.5:
        return f"Не нашёл в Steam игру «{q}»."
    os.startfile(f"steam://rungameid/{games[best]}")
    return f"Запускаю {best}."
