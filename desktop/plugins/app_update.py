"""Обновление приложения на телефоне «по воздуху» (08.12.2026).

Компьютер берёт последнюю версию с GitHub (gh, «Подключить GitHub.bat») в папку JARVIS и отдаёт её телефону
кусками через посредника: команды app_update_info и app_update_chunk (добавляются в remote_link.METHODS при запуске).
Телефон сам проверяет обновление, скачивает файл и открывает установщик Android.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

NAME = "app_update"
DESCRIPTION = ("подготовить обновление приложения Джарвиса для телефона: скачать с GitHub последнюю версию, "
               "телефон предложит установить её сам. Без аргумента.")
EXAMPLE = "[[app_update]]"

REPO = "OWNER/jarvis"
ROOT = Path(__file__).resolve().parent.parent          # папка JARVIS
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_ST = {"busy": False, "checked": 0.0, "error": "", "tag": ""}
_SHA: dict = {}
_LOCK = threading.Lock()


def _ver(f: Path) -> tuple:
    m = re.fullmatch(r"Jarvis-(\d+(?:\.\d+)*)\.apk", f.name)      # без «-old-phones»
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def _best() -> Path | None:
    files = [f for f in ROOT.glob("Jarvis-*.apk") if _ver(f) and f.stat().st_size > 1_000_000]
    return max(files, key=_ver) if files else None


def _gh() -> str | None:
    cands = [shutil.which("gh")]
    for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(k):
            cands += [str(Path(os.environ[k]) / "GitHub CLI" / "gh.exe"),
                      str(Path(os.environ[k]) / "Programs" / "GitHub CLI" / "gh.exe")]
    return next((c for c in cands if c and Path(c).exists()), None)


def _fetch():
    """Узнать последнюю версию на GitHub и докачать её в папку JARVIS (в фоне)."""
    try:
        gh = _gh()
        if not gh:
            _ST["error"] = "на компьютере нет GitHub CLI — запустите «Подключить GitHub.bat»"
            return
        p = subprocess.run([gh, "api", f"repos/{REPO}/releases/latest", "--jq", ".tag_name"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=FLAGS)
        tag = (p.stdout or "").strip()
        if p.returncode != 0 or not tag:
            _ST["error"] = "не удалось узнать версию на GitHub: " + ((p.stderr or "").strip()[-160:] or "нет ответа")
            return
        _ST["tag"] = tag
        name = f"Jarvis-{tag.lstrip('v')}.apk"
        dst = ROOT / name
        if not (dst.exists() and dst.stat().st_size > 1_000_000):
            print(f"[обновление] скачиваю {name} с GitHub…")
            tmp = ROOT / "data" / "app_update"
            tmp.mkdir(parents=True, exist_ok=True)
            p = subprocess.run([gh, "release", "download", tag, "-R", REPO, "-p", name, "-D", str(tmp), "--clobber"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                               creationflags=FLAGS)
            got = tmp / name
            if p.returncode != 0 or not got.exists():
                _ST["error"] = "не скачалось с GitHub: " + ((p.stderr or "").strip()[-160:] or "без подробностей")
                return
            got.replace(dst)                              # в папке JARVIS появляется только целый файл
            print(f"[обновление] {name} готов")
        _ST["error"] = ""
    except Exception as e:  # noqa: BLE001
        _ST["error"] = f"обновление: {e}"
    finally:
        _ST["checked"] = time.time()
        _ST["busy"] = False


def _check(force: bool = False):
    with _LOCK:
        if _ST["busy"] or (not force and time.time() - _ST["checked"] < 600):
            return
        _ST["busy"] = True
    threading.Thread(target=_fetch, daemon=True, name="app-update").start()


def _sha(f: Path) -> str:
    key = (str(f), f.stat().st_mtime, f.stat().st_size)
    if key not in _SHA:
        h = hashlib.sha256()
        with open(f, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        _SHA[key] = h.hexdigest()
    return _SHA[key]


def m_info(p):
    """{have} → {version, build, size, sha256, preparing, error}. Проверка GitHub — не чаще раза в 10 мин."""
    _check(force=bool(p.get("force")))
    f = _best()
    out = {"preparing": _ST["busy"], "error": _ST["error"], "github": _ST["tag"]}
    if f:
        v = _ver(f)
        out.update({"version": ".".join(map(str, v)), "build": v[-1], "size": f.stat().st_size, "sha256": _sha(f)})
    return out


def m_chunk(p):
    """{build, offset, size} → кусок APK в base64 (как file_get)."""
    try:
        build = int(p.get("build"))
    except (TypeError, ValueError):
        raise ValueError("нет номера версии")
    f = ROOT / f"Jarvis-1.0.{build}.apk"
    if not f.exists():
        raise ValueError("файл обновления не найден на компьютере")
    off, size = int(p.get("offset") or 0), min(int(p.get("size") or 600_000), 900_000)
    with open(f, "rb") as fh:
        fh.seek(off)
        data = fh.read(size)
    total = f.stat().st_size
    return {"data": base64.b64encode(data).decode(), "eof": off + len(data) >= total, "size": total}


METHODS = {"app_update_info": m_info, "app_update_chunk": m_chunk}


def start(_ctx):
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
        _check()
        print("[телефон] обновление приложения по воздуху — готово")
    except Exception as e:  # noqa: BLE001
        print(f"[телефон] обновление приложения: {e}")


def run(arg: str, ctx: dict):
    _check(force=True)
    for _ in range(120):                    # ждём до 2 минут, пока докачается
        if not _ST["busy"]:
            break
        time.sleep(1)
    if _ST["error"]:
        return f"Обновление не подготовил: {_ST['error']}"
    f = _best()
    if not f:
        return "Файла приложения на компьютере нет."
    return f"Готова версия {'.'.join(map(str, _ver(f)))}. Телефон предложит обновиться в «Ещё»."
