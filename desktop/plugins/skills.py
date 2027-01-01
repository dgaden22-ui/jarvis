"""Новые умения по просьбе: «Джарвис, научись показывать курс юаня».
Claude пишет код нового умения, Джарвис проверяет его на опасные места, открывает вам для просмотра и включает
ТОЛЬКО после вашего «да». Такие умения могут: брать данные из интернета, считать, работать с текстом и датами.
Им запрещено: запускать программы, удалять файлы, читать ключи и пароли Джарвиса, менять систему.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import ast
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

NAME = "skills"
DESCRIPTION = (
    "научиться новому умению по просьбе пользователя («научись…», «сделай умение…»). Аргумент: "
    "learn | подробно, что умение должно делать и на какие фразы отвечать — подготовить новое умение "
    "(Джарвис сам спросит, включать ли); confirm — включить подготовленное, ТОЛЬКО ПОСЛЕ ЯВНОГО «ДА» пользователя; "
    "list — какие умения он сделал сам; remove | имя — отключить такое умение."
)
EXAMPLE = "[[skills: learn | говорить курс китайского юаня к рублю по данным ЦБ]]"

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = ROOT / "plugins"
DRAFTS = ROOT / "data" / "skill_drafts"
REGISTRY = ROOT / "data" / "skills.json"
PENDING: dict = {}
MIN_CONFIRM_DELAY = 2.0
PENDING_TTL = 900

ALLOWED_IMPORTS = {"__future__", "httpx", "json", "re", "datetime", "time", "math", "random", "statistics",
                   "collections", "itertools", "functools", "typing", "decimal", "fractions", "calendar", "string",
                   "textwrap", "html", "urllib.parse", "xml.etree.ElementTree", "zoneinfo", "unicodedata", "dataclasses"}
FORBIDDEN_NAMES = {"eval", "exec", "compile", "__import__", "open", "globals", "locals", "vars", "getattr", "setattr",
                   "delattr", "breakpoint", "input", "exit", "quit"}
FORBIDDEN_TEXT = re.compile(r"keys\.env|\.session|google_script|google_token|tv_key|tv_cert|config\.ini|"
                            r"subprocess|os\.system|startfile|rmtree|unlink|ctypes|winreg|socket|__dict__|"
                            r"__class__|__subclasses__|__builtins__|__globals__", re.I)

PROMPT = """Напиши новое умение (плагин) для голосового ассистента «Джарвис» на Python 3.11 для Windows.
Запрос пользователя: {want}

Требования к файлу (строго):
- Константы NAME (латиница, нижний регистр, без пробелов, не одно из: {taken}), DESCRIPTION (по-русски: что делает
  и какой аргумент ждёт — это читает модель, решая, когда вызвать умение), EXAMPLE (пример тега [[NAME: аргумент]]).
- Функция run(arg: str, ctx: dict) -> str | None: возвращает короткую фразу по-русски для озвучки, без markdown,
  без ссылок. Ошибки сети и данных перехватывай и возвращай понятную фразу.
- Разрешённые импорты ТОЛЬКО: {allowed}. Для интернета — httpx (timeout не больше 15 секунд), только бесплатные
  источники без ключей (например, ЦБ РФ https://www.cbr-xml-daily.ru/daily_json.js, Open-Meteo).
- Запрещено: open(), работа с файлами и папками, запуск программ, eval/exec, os, subprocess, чтение ключей.
- Без кода на верхнем уровне, кроме импортов, констант и функций.
- Коротко и надёжно, до 120 строк.

Ответь ТОЛЬКО кодом файла в одном блоке ```python ... ```, затем одной строкой «ОПИСАНИЕ: …» — что умеет,
простыми словами для владельца (до 20 слов)."""


def _registry() -> dict:
    try:
        return json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def check(code: str, taken: set[str]) -> tuple[str | None, str]:
    """(NAME, '') если код безопасен, иначе (None, причина)."""
    if len(code) > 15000:
        return None, "слишком длинный код"
    if FORBIDDEN_TEXT.search(code):
        return None, f"в коде есть запрещённое: {FORBIDDEN_TEXT.search(code).group(0)}"
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return None, f"ошибка в коде ({e.msg})"
    name = None
    has_run = False
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if m not in ALLOWED_IMPORTS and m.split(".")[0] not in {"httpx"}:
                    return None, f"запрещённый модуль {m}"
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "NAME" and isinstance(node.value, ast.Constant):
                    name = str(node.value.value)
        elif isinstance(node, ast.FunctionDef):
            has_run = has_run or node.name == "run"
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            pass                                    # строка-описание модуля
        elif isinstance(node, (ast.AnnAssign, ast.ClassDef)):
            pass
        else:
            return None, "в коде есть команды на верхнем уровне"
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            return None, f"запрещённая функция {node.id}"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return None, "служебные атрибуты запрещены"
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in tree.body:
            return None, "импорты внутри функций запрещены"
    if not name or not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", name):
        return None, "у умения нет правильного имени"
    if name in taken:
        return None, f"имя {name} уже занято"
    if not has_run:
        return None, "нет функции run"
    return name, ""


def _show(path: Path):
    try:
        if os.name == "nt":
            subprocess.Popen(["notepad.exe", str(path)])
    except Exception:  # noqa: BLE001
        pass


def learn(want: str, ctx: dict) -> str:
    lookup = ctx.get("lookup")
    if not lookup:
        return "Сейчас не могу писать умения."
    taken = set((ctx.get("plugins") or {}).keys()) | {"next"}
    prompt = PROMPT.format(want=want, taken=", ".join(sorted(taken)), allowed=", ".join(sorted(ALLOWED_IMPORTS)))
    reason = ""
    for attempt in range(2):
        out = lookup(prompt + (f"\n\nПрошлый вариант отклонён: {reason}. Исправь." if reason else ""),
                     web=False, model="sonnet", timeout=240)
        m = re.search(r"```(?:python)?\s*\n(.*?)```", out or "", re.S)
        if not m:
            reason = "нет блока кода"
            continue
        code = m.group(1).strip() + "\n"
        name, reason = check(code, taken)
        if name:
            summary = (re.search(r"ОПИСАНИЕ:\s*(.+)", out or "") or [None, want[:120]])[1].strip()
            DRAFTS.mkdir(parents=True, exist_ok=True)
            path = DRAFTS / f"{name}.py"
            path.write_text(f"# Умение, написанное Джарвисом по просьбе: {want[:200]}\n" + code, encoding="utf-8")
            PENDING.clear()
            PENDING.update(name=name, path=str(path), t=time.time(), summary=summary, want=want)
            _show(path)
            title = ctx["config"].get("user_title", "сэр")
            return (f"Умение «{name}» готово: {summary.rstrip('.')}. Код открыл для просмотра. "
                    f"Включить его, {title}?")
    return f"Не получилось написать безопасное умение: {reason}. Попробуйте описать проще."


def run(arg: str, ctx: dict):
    cmd, _, rest = arg.partition("|")
    cmd = cmd.strip().lower()
    if cmd == "learn":
        if not rest.strip():
            return "Скажите, чему научиться."
        return learn(rest.strip(), ctx)
    if cmd == "confirm":
        if not PENDING or time.time() - PENDING.get("t", 0) > PENDING_TTL:
            PENDING.clear()
            return "Нет подготовленного умения. Скажите, чему научиться."
        if time.time() - PENDING["t"] < MIN_CONFIRM_DELAY:
            return None                     # «да» в том же ответе, что и вопрос, не считается
        name, src = PENDING["name"], Path(PENDING["path"])
        code = src.read_text(encoding="utf-8")
        ok, reason = check(code.split("\n", 1)[1], set((ctx.get("plugins") or {}).keys()))
        if not ok:                          # файл могли изменить после проверки — проверяем ещё раз
            return f"Умение не включил: {reason}."
        shutil.copy(src, PLUGINS / f"{name}.py")
        reg = _registry()
        reg[name] = {"want": PENDING.get("want", ""), "summary": PENDING.get("summary", ""),
                     "added": time.strftime("%Y-%m-%d %H:%M")}
        safe_io.write_text(REGISTRY, json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
        PENDING.clear()
        added = ctx["reload_plugins"]() if ctx.get("reload_plugins") else []
        if name not in (ctx.get("plugins") or {}):
            return f"Файл умения «{name}» сохранён, но загрузить его не вышло — подробности в журнале."
        ex = getattr(ctx["plugins"][name], "EXAMPLE", "")
        return f"Умение «{name}» включено." + (" Попробуйте попросить меня об этом." if ex else "")
    if cmd == "list":
        reg = _registry()
        if not reg:
            return "Своих умений я пока не делал."
        return "Мои умения: " + "; ".join(f"{n} — {v.get('summary', '')}" for n, v in reg.items()) + "."
    if cmd == "remove":
        name = rest.strip().lower()
        reg = _registry()
        if name not in reg:
            return "Отключать можно только умения, которые я сделал сам. Скажите «какие умения ты сделал»."
        DRAFTS.mkdir(parents=True, exist_ok=True)
        src = PLUGINS / f"{name}.py"
        if src.exists():
            shutil.move(str(src), str(DRAFTS / f"{name}.disabled.py"))
        reg.pop(name)
        safe_io.write_text(REGISTRY, json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
        if ctx.get("reload_plugins"):
            ctx["reload_plugins"]()
        return f"Умение «{name}» отключено."
    return "Не понял, что сделать с умениями."
