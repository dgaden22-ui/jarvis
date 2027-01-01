"""Чтение документов и визиток с веб-камеры: выпрямление по перспективе, русский текст (Windows OCR, локально), поля, окно с результатом."""
from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import camera_watch  # noqa: E402

NAME = "doc_scan"
POWER = True
DESCRIPTION = ("чтение документа или визитки с веб-камеры: снимок выпрямляется по перспективе, распознаётся русский текст (локально, "
               "без интернета), выделяются ФИО, дата, телефон, сумма, номер документа; результат — в окне, откуда можно скопировать "
               "в буфер, сохранить в PDF (Документы\\Джарвис\\Сканы) или в заметки. Аргумент: read — «прочитай документ с камеры»; "
               "pdf — «отсканируй в PDF» (PDF сохраняется сразу); card — «занеси визитку в контакты» (окно на вкладке «Контакт», "
               "визитка .vcf сохраняется в Документы\\Джарвис\\Визитки). Попроси пользователя положить документ перед камерой ровно, "
               "на тёмный фон, при хорошем свете.")
EXAMPLE = "[[doc_scan: read]]"

CAM = ROOT / "camera"
PY = CAM / ".venv" / "Scripts" / "python.exe"
MODES = {"read": "doc", "doc": "doc", "pdf": "pdf", "card": "card", "визитка": "card"}


def start(ctx: dict):
    camera_watch.init(ctx)


def _worker(mode: str, ctx: dict, resume: bool):
    out = ""
    try:
        p = subprocess.Popen([str(PY), "-X", "utf8", "-W", "ignore", "doc_scan.py", "--mode", mode], cwd=str(CAM),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for ln in p.stdout:                 # первая строка с JSON — распознавание закончено, камера свободна
            if ln.startswith("{") and '"fields"' in ln:
                out = ln
                if resume:
                    camera_watch.resume()
                    resume = False
                break
        if resume:
            camera_watch.resume()
        if out:
            import json
            f = json.loads(out).get("fields", {})
            bits = [f"{n}: {f[k]}" for k, n in (("fio", "ФИО"), ("date", "дата"), ("phone", "телефон"), ("amount", "сумма"),
                                              ("doc_number", "номер")) if f.get(k)]
            say = ("Прочитал. " + "; ".join(bits) + ". Окно с результатом открыто.") if bits else \
                  "Текст распознал, но полей не нашёл — смотрите окно, там весь текст."
        else:
            say = "Документ не прочитался: камера занята или не видит лист."
        core = ctx.get("core")
        if core is not None:
            core.events.say(say)
        p.wait()
    except Exception as e:  # noqa: BLE001
        if resume:
            camera_watch.resume()
        core = ctx.get("core")
        if core is not None:
            core.events.say(f"Не получилось прочитать документ: {e}")


def run(arg: str, ctx: dict):
    mode = MODES.get((arg or "read").strip().lower().split()[0] if (arg or "").strip() else "read")
    if not mode:
        return "Не понял: прочитать документ, отсканировать в PDF или занести визитку?"
    if not PY.exists():
        return "Камера ещё не установлена: запустите «Установить камеру.bat» в папке Джарвиса."
    try:
        cam = (ctx.get("plugins") or {}).get("camera")
        if cam:
            cam._stop_all()
    except Exception:  # noqa: BLE001
        pass
    resume = camera_watch.pause_for_scan()
    threading.Thread(target=_worker, args=(mode, ctx, resume), daemon=True).start()
    return "Снимаю. Держите документ ровно перед камерой, две-три секунды."
