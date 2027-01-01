"""Модель распознавания речи Vosk для планшета: компьютер скачивает её один раз и раздаёт по домашней сети.

Планшет без VPN не всегда может докачать 45 МБ с alphacephei.com (обрывается), а компьютер — может (и докачивает
с места обрыва). Файл: data/vosk-model-small-ru-0.22.zip.
"""
from __future__ import annotations

import threading
import time
import urllib.request
import zipfile
from pathlib import Path

URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
DATA = Path(__file__).resolve().parent / "data"
ZIP = DATA / "vosk-model-small-ru-0.22.zip"
STATE = {"busy": False, "err": "", "pct": 0}


def ready() -> bool:
    return ZIP.is_file() and ZIP.stat().st_size > 30_000_000


def fetch(log=print):
    """Скачать (с докачкой) в фоне. Повторный вызов, пока идёт, ничего не делает."""
    if ready() or STATE["busy"]:
        return
    STATE["busy"] = True

    def run():
        part = ZIP.with_suffix(".part")
        DATA.mkdir(parents=True, exist_ok=True)
        try:
            for attempt in range(30):
                have = part.stat().st_size if part.exists() else 0
                req = urllib.request.Request(URL, headers={"User-Agent": "JarvisStudy", **({"Range": f"bytes={have}-"} if have else {})})
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        total = int(r.headers.get("Content-Length") or 0) + (have if r.status == 206 else 0)
                        mode = "ab" if r.status == 206 else "wb"
                        if mode == "wb":
                            have = 0
                        with open(part, mode) as f:
                            while True:
                                b = r.read(256 * 1024)
                                if not b:
                                    break
                                f.write(b)
                                have += len(b)
                                if total:
                                    STATE["pct"] = int(have * 100 / total)
                    if zipfile.is_zipfile(part):
                        part.replace(ZIP)
                        log(f"[распознавание] модель скачана для планшета ({ZIP.stat().st_size // 1_000_000} МБ)")
                        STATE["err"] = ""
                        return
                    STATE["err"] = "архив не целый, качаю заново"
                    part.unlink(missing_ok=True)
                except Exception as e:  # noqa: BLE001
                    STATE["err"] = str(e)[:200]
                    time.sleep(min(60, 3 + attempt * 3))
            log(f"[распознавание] не удалось скачать модель: {STATE['err']}")
        finally:
            STATE["busy"] = False

    threading.Thread(target=run, daemon=True, name="vosk-fetch").start()
