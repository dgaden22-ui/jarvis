"""Сценарии: несколько действий одной фразой («режим работы», «режим отдыха»).

Готовые сценарии лежат в config.json -> "scenes", свои сохраняются в data/scenes.json.
"""
try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import json
import time
from pathlib import Path

NAME = "scene"
DESCRIPTION = ("сценарии из нескольких действий. Аргумент: run | название — запустить сценарий; list — перечислить; "
               "save | название | действия через точку с запятой — создать или заменить сценарий "
               "(действия пиши как теги без скобок: open_app: Telegram; volume: 30; youtube: lofi); "
               "delete | название — удалить свой сценарий.")
EXAMPLE = "[[scene: run | работа]]"

FILE = Path(__file__).resolve().parent.parent / "data" / "scenes.json"


def _user() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(data: dict):
    FILE.parent.mkdir(exist_ok=True)
    safe_io.write_text(FILE, json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _all(ctx) -> dict:
    scenes = {k.lower(): v for k, v in ctx["config"].get("scenes", {}).items()}
    scenes.update({k.lower(): v for k, v in _user().items()})
    return scenes


def run(arg: str, ctx: dict):
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()

    if cmd == "list":
        names = sorted(_all(ctx))
        return ("Сценарии: " + ", ".join(names) + ".") if names else "Сценариев пока нет."

    if cmd == "save" and len(parts) >= 3:
        actions = [a.strip() for a in parts[2].split(";") if a.strip()]
        if not actions:
            return "В сценарии нет действий."
        data = _user()
        data[parts[1].lower()] = actions
        _save(data)
        return None

    if cmd == "delete" and len(parts) >= 2:
        data = _user()
        if data.pop(parts[1].lower(), None) is None:
            return "Такого своего сценария нет."
        _save(data)
        return None

    if cmd == "run" and len(parts) >= 2:
        actions = _all(ctx).get(parts[1].lower())
        if not actions:
            return f"Не знаю сценарий «{parts[1]}»."
        said = []
        for a in actions:
            name, _, a_arg = a.partition(":")
            name = name.strip()
            if name in (NAME, "power", "empty_trash"):
                continue   # без вложенных сценариев и без действий, требующих подтверждения
            out = ctx["run_action"](name, a_arg.strip())
            if isinstance(out, str) and out:
                said.append(out)
            time.sleep(0.4)
        return " ".join(said) or None

    return "Не понял команду сценария."
