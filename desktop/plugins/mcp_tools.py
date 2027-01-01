"""Умение mcp: инструменты подключённых MCP-серверов (mcp_hub.py, настройка — data/mcp.json, кнопка «MCP» в окне).

[[mcp: tools]]                       — список инструментов всех серверов с параметрами (придёт мозгу)
[[mcp: сервер.инструмент | {json}]]  — вызвать инструмент, аргументы — JSON
[[mcp: yes]] / [[mcp: no]]           — подтвердить / отменить инструмент, который что-то меняет
Инструменты, помеченные сервером «только чтение», выполняются сразу; остальные — после «да» пользователя
(или без вопроса, если у сервера в data/mcp.json стоит "auto_approve": true).
(Файл назван mcp_tools.py, чтобы не путать с библиотекой mcp.)
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

NAME = "mcp"
EXAMPLE = '[[mcp: filesystem.list_directory | {"path": "C:\\\\Users\\\\you\\\\Documents"}]]'
CACHE = Path(__file__).resolve().parent.parent / "data" / "mcp_tools.json"
_PENDING: dict = {}


def _catalog(limit: int = 2500) -> str:
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    lines = []
    for srv, tools in data.items():
        for t in tools:
            args = ", ".join(p["name"] + ("*" if p.get("required") else "") for p in t.get("params", []))
            desc = re.sub(r"\s+", " ", t.get("description", ""))[:90]
            lines.append(f"{srv}.{t['name']}({args}){' [чтение]' if t.get('readonly') else ''} — {desc}")
    text = "; ".join(lines)
    return text[:limit] + (" …" if len(text) > limit else "")


DESCRIPTION = (
    "внешние инструменты MCP-серверов (подключаются кнопкой «MCP» в окне). Аргумент: «сервер.инструмент | "
    "{аргументы в JSON}» — вызвать; «tools» — точный список инструментов и их параметров (вызови, если не уверен в "
    "названии или параметрах); «yes» — пользователь подтвердил действие; «no» — отменил. "
    "Инструменты, которые что-то меняют, Джарвис сначала показывает пользователю и ждёт «да». "
    + (("Сейчас есть: " + _catalog()) if _catalog() else "Серверы ещё не подключены или не запускались."))


def _hub():
    import mcp_hub
    return mcp_hub


def _tools_text(h) -> str:
    st = h.HUB.status()
    if not st:
        return "MCP-серверов нет. Их добавляют кнопкой «MCP» в окне Джарвиса (data/mcp.json)."
    out = []
    for s in st:
        head = f"## {s['name']} — " + {"ok": "подключён", "error": f"ошибка: {s['error']}", "off": "выключен",
                                       "connecting": "подключается", "wait": "ждёт запуска"}.get(s["status"], s["status"])
        out.append(head)
        for t in s["tools"]:
            ps = "; ".join(f"{p['name']}{'*' if p['required'] else ''}: {p['type']}"
                           + (f" — {p['description']}" if p["description"] else "") for p in t["params"])
            out.append(f"- {s['name']}.{t['name']}{' [только чтение]' if t['readonly'] else ''}: {t['description']}"
                       + (f"\n  параметры (* — обязательный): {ps}" if ps else ""))
    return "\n".join(out)[:15000]


def _call(h, server, tool, args) -> dict:
    t0 = time.time()
    try:
        out = h.HUB.call(server, tool, args)
    except Exception as e:  # noqa: BLE001
        return {"followup": f"MCP {server}.{tool} не выполнился: {str(e)[:400]}"}
    print(f"[mcp] {server}.{tool} за {time.time() - t0:.1f} с")
    return {"followup": f"Результат MCP {server}.{tool}:\n{out}"}


def run(arg: str, ctx: dict):
    h = _hub()
    if not h.installed():
        return ("Библиотека MCP ещё не установлена — она ставится при запуске Джарвиса (start.bat). "
                "Перезапустите Джарвиса с интернетом.")
    raw = (arg or "").strip()
    head, _, rest = raw.partition("|")
    head, rest = head.strip(), rest.strip()
    low = head.lower()
    if low in ("", "tools", "list", "список"):
        return {"followup": _tools_text(h)}
    if low in ("yes", "да"):
        p = _PENDING.pop("call", None)
        if not p or time.time() - p["at"] > 600:
            return "Нечего подтверждать."
        return _call(h, p["server"], p["tool"], p["args"])
    if low in ("no", "нет", "cancel"):
        _PENDING.pop("call", None)
        return "Отменил."
    if "." not in head:
        return {"followup": "Нужно «сервер.инструмент | {json}». Список:\n" + _tools_text(h)}
    server, tool = head.split(".", 1)
    info = h.HUB.find(server, tool)
    if not info:
        return {"followup": f"Инструмента {server}.{tool} нет. Список:\n" + _tools_text(h)}
    try:
        args = json.loads(rest) if rest else {}
        if not isinstance(args, dict):
            raise ValueError("аргументы — не объект")
    except ValueError as e:
        return {"followup": f"Аргументы для {server}.{tool} — неверный JSON ({e}). Нужен объект {{…}}."}
    auto = next((s.get("auto_approve") for s in h.HUB.status() if s["name"] == server), False)
    if not info["readonly"] and not auto:
        _PENDING["call"] = {"server": server, "tool": tool, "args": args, "at": time.time()}
        return {"followup": (f"Инструмент {server}.{tool} может что-то изменить ({info['description'][:200]}). "
                             f"Аргументы: {json.dumps(args, ensure_ascii=False)[:600]}. Коротко скажи пользователю, "
                             "что будет сделано, и спроси подтверждение. Если он ответит «да» — поставь [[mcp: yes]], "
                             "если «нет» — [[mcp: no]].")}
    return _call(h, server, tool, args)
