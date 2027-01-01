"""Распознавание голосовых сообщений (для Телеграм-бота) — прямо на компьютере, без интернета и ключей.

Vosk (русская модель ~45 МБ, скачивается один раз в ~/.jarvis/vosk) + ffmpeg из пакета imageio-ffmpeg
(переводит голосовое .ogg в нужный звук). Оба пакета ставятся через requirements.txt.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import httpx

MODELS = {
    "small": ("vosk-model-small-ru-0.22", "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"),
    "big": ("vosk-model-ru-0.42", "https://alphacephei.com/vosk/models/vosk-model-ru-0.42.zip"),
}
HOME = Path.home() / ".jarvis" / "vosk"
LOCK = threading.Lock()
_model: dict = {}


class NotAvailable(Exception):
    pass


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:  # noqa: BLE001
        raise NotAvailable(f"нет ffmpeg ({e})")


def model_dir(size: str = "small") -> Path:
    name, _ = MODELS.get(size, MODELS["small"])
    return HOME / name


def ready(size: str = "small") -> bool:
    return (model_dir(size) / "conf").exists() or (model_dir(size) / "am").exists()


def download(size: str = "small", progress=None):
    """Скачать модель один раз."""
    name, url = MODELS.get(size, MODELS["small"])
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = HOME / (name + ".zip.part")
    with httpx.stream("GET", url, timeout=60, follow_redirects=True) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        got = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got / total)
    with zipfile.ZipFile(tmp) as z:
        z.extractall(HOME)
    tmp.unlink(missing_ok=True)
    if not ready(size):
        raise NotAvailable("модель скачалась, но не распаковалась")


def _load(size: str):
    try:
        from vosk import Model, SetLogLevel
    except Exception as e:  # noqa: BLE001
        raise NotAvailable(f"не установлен vosk ({e})")
    if size not in _model:
        SetLogLevel(-1)
        _model[size] = Model(str(model_dir(size)))
    return _model[size]


_state: dict = {"used": 0.0, "big_failed": False, "downloading": set()}
IDLE_UNLOAD = 15 * 60          # большая модель занимает несколько ГБ памяти — выгружаем, если 15 минут без дела


def prefetch(size: str = "big"):
    """Заранее скачать модель в фоне (большая — 1,8 ГБ, чтобы первое голосовое не ждало)."""
    if ready(size) or size in _state["downloading"]:
        return
    try:
        import vosk  # noqa: F401
    except Exception:  # noqa: BLE001
        return                     # компонент не установлен — качать незачем
    def go():
        _state["downloading"].add(size)
        try:
            print(f"[голосовые] скачиваю модель распознавания ({size})…")
            download(size)
            print("[голосовые] модель готова")
        except Exception as e:  # noqa: BLE001
            print(f"[голосовые] не скачалась модель {size}: {e}")
        finally:
            _state["downloading"].discard(size)
    threading.Thread(target=go, daemon=True).start()


def _unload_later():
    def check():
        while True:
            time.sleep(60)
            if _model and time.time() - _state["used"] > IDLE_UNLOAD and not LOCK.locked():
                with LOCK:
                    _model.clear()
                    _state["watch"] = False
                    print("[голосовые] модель выгружена из памяти (давно не было голосовых)")
                return
    threading.Thread(target=check, daemon=True).start()


def transcribe(path: Path, size: str = "big") -> str:
    """Голосовое (ogg/mp3/m4a/wav) → текст по-русски. Большая модель не загрузилась/не скачана — берём маленькую."""
    if size == "big" and (_state["big_failed"] or (not ready("big") and "big" in _state["downloading"])):
        size = "small"             # большая ещё качается или не влезла в память
    with LOCK:
        if not ready(size):
            download(size)
        try:
            model = _load(size)
        except NotAvailable:
            raise
        except Exception as e:  # noqa: BLE001  (MemoryError и т.п.)
            if size != "big":
                raise
            print(f"[голосовые] большая модель не загрузилась ({e}) — беру маленькую")
            _state["big_failed"] = True
            _model.pop("big", None)
            size = "small"
            if not ready(size):
                download(size)
            model = _load(size)
        if not _state.get("watch"):
            _state["watch"] = True
            _unload_later()
        _state["used"] = time.time()
        from vosk import KaldiRecognizer
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        p = subprocess.run([_ffmpeg(), "-v", "quiet", "-i", str(path), "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
                           capture_output=True, timeout=180, creationflags=flags)
        if p.returncode != 0 or not p.stdout:
            raise NotAvailable("не получилось прочитать звук")
        rec = KaldiRecognizer(model, 16000)
        parts = []
        data = p.stdout
        for i in range(0, len(data), 8000):
            if rec.AcceptWaveform(data[i:i + 8000]):
                parts.append(json.loads(rec.Result()).get("text", ""))
        parts.append(json.loads(rec.FinalResult()).get("text", ""))
        text = " ".join(t for t in parts if t).strip()
        return text[:1].upper() + text[1:] if text else ""
