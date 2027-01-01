"""Показать на экране, куда нажать (18.12.2026): рамка + стрелка + подпись поверх всех окон.

Кнопка/поле/пункт меню ищется по названию через UI Automation Windows в окне пользователя (не в окне Джарвиса),
рисует прозрачный слой overlay.py — клики проходят сквозь него, программа работает как обычно.
Работа идёт в отдельном процессе (tools/screen_mcp.py --call screen_show), как у агента: там включён DPI,
чтобы координаты совпадали с настоящими пикселями экрана.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

NAME = "point"
DESCRIPTION = (
    "ПОКАЗАТЬ НА ЭКРАНЕ рамкой и стрелкой (готово, мгновенно): где кнопка, поле, вкладка или пункт меню: рамка и стрелка поверх "
    "программы (ничего не нажимает). Для «покажи, где…», «куда нажать», «где тут…». Аргумент: «что | окно | подпись»; "
    "окно и подпись необязательны (без окна — программа, открытая под Джарвисом). «clear» — убрать подсветку. "
    "Если не нашлось — придёт список того, что есть в окне: выбери похожее и повтори, или поручи агенту найти по снимку.")
EXAMPLE = ("[[point: Записать | 1С | Нажмите здесь]]; нажать показанное — [[point: press]], нажать по названию — "
           "[[point: press | Записать | 1С]]")

ROOT = Path(__file__).resolve().parent.parent


def _call(args: dict, tool: str = "screen_show") -> dict:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "screen_mcp.py"), "--call", tool,
                        json.dumps(args, ensure_ascii=False)], capture_output=True, timeout=60, creationflags=flags,
                       cwd=str(ROOT))
    out = (p.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    try:
        return json.loads(out[-1]) if out else {"text": "нет ответа", "error": True}
    except ValueError:
        return {"text": out[-1][:300], "error": True}


def run(arg: str, ctx: dict):
    parts = [p.strip() for p in (arg or "").split("|")]
    what = parts[0] if parts else ""
    if not what or what.lower() in ("clear", "убрать", "убери", "очистить"):
        _call({"clear": True})
        return None
    if what.lower() in ("press", "нажми", "нажать"):          # «нажми на неё» / «нажми кнопку X» (18.12)
        args = {}
        if len(parts) > 1 and parts[1]:
            args["target"] = parts[1]
        if len(parts) > 2 and parts[2]:
            args["window"] = parts[2]
        try:
            r = _call(args, "screen_press_shown")
        except Exception as e:  # noqa: BLE001
            return f"Не получилось нажать: {e}"
        print(f"[нажать] {args}: {'ок' if not r.get('error') else 'НЕ ВЫШЛО'} — {str(r.get('text'))[:160]}")
        return str(r.get("text") or "Готово.")
    args = {"target": what, "seconds": 20}
    if len(parts) > 1 and parts[1]:
        args["window"] = parts[1]
    if len(parts) > 2 and parts[2]:
        args["label"] = parts[2]
    try:
        r = _call(args)
    except Exception as e:  # noqa: BLE001
        return {"followup": f"Не получилось показать: {e}"}
    print(f"[показать] {what}: {'ок' if not r.get('error') else 'НЕ ВЫШЛО'} — {str(r.get('text'))[:160]}")
    if r.get("error"):
        return {"followup": str(r.get("text") or "") + "\n\nЧто дальше (сам): если в списке есть похожее название — "
                "повтори [[point: точное название | окно]]; если программа не сообщает кнопки — поручи агенту "
                "[[agent: …]] найти это по снимку экрана и показать через screen_show. Пользователю коротко скажи, "
                "что делаешь."}
    return None
