"""Безопасная запись файлов с данными.

Обычная запись (path.write_text) сначала обнуляет файл, а потом пишет в него. Если Джарвис в этот момент
перезапустится или упадёт, файл останется пустым или обрезанным, и данные пропадут. Здесь текст сначала
пишется во временный файл рядом, и только готовый файл одним действием подменяет старый.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path


def write_text(path, text: str, encoding: str = "utf-8", **kw) -> int:
    """Замена для Path.write_text: те же аргументы, но старый файл цел, пока новый не записан полностью."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}-{threading.get_ident()}")
    try:
        with open(tmp, "w", encoding=encoding, **kw) as f:
            n = f.write(text)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        last = None
        for i in range(6):                     # Windows: файл может быть на миг занят читателем или антивирусом
            try:
                os.replace(tmp, path)
                return n
            except PermissionError as e:
                last = e
                time.sleep(0.05 * (i + 1))
        print(f"[safe_io] не удалось подменить {path.name} ({last}) — пишу напрямую")
        return path.write_text(text, encoding=encoding, **kw)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def write_json(path, data, **dumps_kw) -> int:
    dumps_kw.setdefault("ensure_ascii", False)
    return write_text(path, json.dumps(data, **dumps_kw))


def keep_alive(name: str, pause: float = 10.0):
    """Для фоновых задач с бесконечным циклом: неожиданная ошибка не останавливает задачу навсегда.
    Причина пишется в журнал, после паузы задача запускается заново."""
    import functools
    import traceback

    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **kw):
            fails = 0
            while True:
                try:
                    return fn(*a, **kw)
                except Exception:  # noqa: BLE001
                    fails += 1
                    print(f"[{name}] фоновая задача упала (раз {fails}) — перезапускаю через "
                          f"{int(min(600, pause * fails))} с:\n{traceback.format_exc()}")
                    time.sleep(min(600, pause * fails))
        return run
    return deco
