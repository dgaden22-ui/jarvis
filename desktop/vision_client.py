"""Связь со зрением Джарвиса (vision/server.py) — 18.12.2026, этап 2 подсветки.

Зрение находит на снимке экрана текст и значки там, где UI Automation кнопок не видит. Используется как запасной
способ: screen_core.show_on_screen («покажи, где…»), инструмент агента screen_parse.
Всё безопасно: зрение не установлено / не запустилось — функции возвращают None, ничего не ломается.
"""
from __future__ import annotations

import safe_io
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 8769
VDIR = ROOT / "vision"
VPY = VDIR / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
STATE = ROOT / "data" / "vision" / "state.json"
LOCK = ROOT / "data" / "vision" / "setup.lock"
FLAGS = (0x00000008 | 0x08000000 | 0x00000200) if os.name == "nt" else 0   # без окна, отдельно от Джарвиса


def state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ready() -> bool:
    return bool(state().get("ready")) and VPY.exists()


def setup_background() -> bool:
    """Поставить зрение в фоне, если ещё не стоит (отдельный процесс — переживёт перезапуск Джарвиса)."""
    if os.name != "nt" or ready() or os.environ.get("JARVIS_NO_VISION"):
        return False
    st = state()
    if st.get("stage") == "ошибка" and time.time() - STATE.stat().st_mtime < 6 * 3600:
        return False                                  # недавно не вышло — не долбим каждые запуски
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime < 3600:
        return False
    try:
        subprocess.Popen([sys.executable, str(VDIR / "setup.py")], cwd=str(ROOT), creationflags=FLAGS,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def _http(path: str, body: dict | None = None, timeout: float = 30) -> dict | None:
    try:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method="POST" if data else "GET",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def ensure() -> bool:
    """Сервер зрения запущен (модели загружаются ~5–20 с при первом запуске)."""
    if os.name != "nt":
        return False
    if (_http("/health", timeout=1) or {}).get("ok"):
        return True
    if not ready():
        setup_background()
        return False
    pyw = VPY.with_name("pythonw.exe")
    try:
        subprocess.Popen([str(pyw if pyw.exists() else VPY), str(VDIR / "server.py")], cwd=str(VDIR),
                         creationflags=FLAGS, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError:
        return False
    for _ in range(90):
        time.sleep(0.5)
        if (_http("/health", timeout=1) or {}).get("ok"):
            return True
    return False


def why_not() -> str:
    st = state()
    if st.get("ready"):
        return "зрение не запустилось (журнал data\\vision.log)"
    if st.get("stage") == "ошибка":
        return f"зрение не установилось: {st.get('error', '')[:200]}"
    return "зрение ещё устанавливается в фоне (несколько минут, один раз)"


def parse(png: str | Path, icons: bool = True) -> dict | None:
    """Текст и значки на снимке: координаты — в пикселях этого снимка."""
    if not ensure():
        return None
    r = _http("/parse", {"path": str(png), "icons": icons}, timeout=60)
    return r if r and not r.get("error") else None


def find_text(res: dict, target: str) -> list[dict]:
    """Лучшие совпадения текста target среди строк и слов. [{text, box, score}] по убыванию."""
    import win_control
    want = (target or "").strip()
    if not want or not res:
        return []
    one = len(want.split()) == 1
    cands = []
    for ln in res.get("texts") or []:
        s = win_control._score(want, ln["text"], "")
        if s > 0:
            cands.append((s, ln["text"], ln["box"], 1))
        if one:
            for w in ln.get("words") or []:
                sw = win_control._score(want, w["text"], "")
                if sw > 0:
                    cands.append((sw + 0.01, w["text"], w["box"], 0))   # при равенстве — точнее, одно слово
    cands.sort(key=lambda c: (-c[0], c[3]))
    out, seen = [], set()
    for s, t, b, _ in cands:
        k = tuple(b)
        if k in seen:
            continue
        seen.add(k)
        out.append({"text": t, "box": list(b), "score": round(s, 2)})
        if len(out) >= 5:
            break
    return out


# ------------------------------------------------------------------ проверка из треда Claude (без команд на ПК)
TEST_REQ = ROOT / "data" / "vision_test.request"      # текст файла: JSON {"tool": "screen_parse"|"screen_show", ...args}
TEST_OUT = ROOT / "data" / "vision_test.json"


@safe_io.keep_alive("зрение")
def test_loop():
    """Фоновый цикл в Джарвисе: положили data/vision_test.request — выполнить и записать итог в vision_test.json."""
    while True:
        time.sleep(4)
        if not TEST_REQ.exists():
            continue
        try:
            req = json.loads(TEST_REQ.read_text(encoding="utf-8") or "{}")
        except (OSError, ValueError):
            req = {}
        try:
            TEST_REQ.unlink()
        except OSError:
            pass
        tool = str(req.pop("tool", "screen_parse"))
        if tool not in ("screen_parse", "screen_show", "screen_ui"):
            continue
        t0 = time.time()
        try:
            p = subprocess.run([sys.executable, str(ROOT / "tools" / "screen_mcp.py"), "--call", tool,
                                json.dumps(req, ensure_ascii=False)], capture_output=True, timeout=600,
                               creationflags=0x08000000 if os.name == "nt" else 0, cwd=str(ROOT))
            out = (p.stdout or b"").decode("utf-8", "replace").strip().splitlines()
            res = json.loads(out[-1]) if out else {"text": (p.stderr or b"").decode("utf-8", "replace")[-1500:]}
        except Exception as e:  # noqa: BLE001
            res = {"text": f"ошибка: {e}"}
        res.pop("image", None)
        res["sec"] = round(time.time() - t0, 1)
        res["state"] = state()
        safe_io.write_text(TEST_OUT, json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


def start_background():
    """Из Джарвиса при запуске: через минуту поставить зрение (если нужно) и слушать файл проверки."""
    if os.name != "nt":
        return
    import threading

    def later():
        time.sleep(60)
        try:
            setup_background()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=later, daemon=True, name="vision-setup").start()
    threading.Thread(target=test_loop, daemon=True, name="vision-test").start()
