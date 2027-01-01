"""Остаток лимита подписки Claude (23.12.2026, просьба пользователь): показывается рядом с балансами.

Claude Code в режиме stream-json после каждого ответа присылает событие rate_limit_event: сколько использовано
за 5 часов и за неделю и когда счётчик обнулится. Отдельных запросов ради этих цифр Джарвис не делает.
Пишут сюда agent.py и brain.py, читает plugins/balance.py (GET /api/balance). Файл — data/claude_limits.json.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import safe_io

FILE = Path(__file__).resolve().parent / "data" / "claude_limits.json"
NAMES = {"five_hour": "за 5 часов", "seven_day": "за неделю", "seven_day_opus": "за неделю, Opus",
         "seven_day_sonnet": "за неделю, Sonnet"}
LOW = 0.15                     # осталось меньше — предупреждаем цветом
_lock = threading.Lock()
_state: dict | None = None


def _load() -> dict:
    global _state
    if _state is None:
        try:
            _state = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _state = {}
    return _state


def note(ev: dict):
    """Событие rate_limit_event из потока Claude Code."""
    info = ev.get("rate_limit_info") or {}
    wins = {}
    for k, w in (info.get("unifiedWindows") or {}).items():
        if isinstance(w, dict) and isinstance(w.get("utilization"), (int, float)):
            wins[k] = {"used": float(w["utilization"]), "resets": float(w.get("resetsAt") or 0)}
    if not wins and isinstance(info.get("utilization"), (int, float)):      # старые версии: только одно окно
        wins[str(info.get("rateLimitType") or "five_hour")] = {"used": float(info["utilization"]),
                                                               "resets": float(info.get("resetsAt") or 0)}
    if not wins:
        return
    with _lock:
        st = _load()
        st.setdefault("windows", {}).update(wins)
        st["at"] = time.time()
        try:
            safe_io.write_text(FILE, json.dumps(st, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            print(f"[лимит Claude] не записался: {e}", file=sys.stderr)


def windows() -> list[dict]:
    """[{id, name, left (0…100), resets}] — окно, время которого прошло, считается обнулённым."""
    now = time.time()
    with _lock:
        ws = dict(_load().get("windows") or {})
    out = []
    for k in sorted(ws, key=lambda x: (list(NAMES).index(x) if x in NAMES else 99, x)):
        w = ws[k]
        fresh = not w["resets"] or w["resets"] > now
        used = min(1.0, max(0.0, w["used"])) if fresh else 0.0
        out.append({"id": k, "name": NAMES.get(k, k), "left": round((1 - used) * 100), "resets": w["resets"] if fresh else 0})
    return out


def _when(ts: float) -> str:
    if not ts:
        return "уже обнулился"
    day = time.strftime("%d.%m", time.localtime(ts))
    today = day == time.strftime("%d.%m")
    return "обнулится " + ("" if today else day + " ") + "в " + time.strftime("%H:%M", time.localtime(ts))


def item() -> dict | None:
    """Строка для списка балансов; None — Claude ещё ни разу не прислал цифры."""
    ws = windows()
    if not ws:
        return None
    main = ws[0]
    return {"id": "claude_sub", "title": "Claude", "text": f"{main['left']}%", "windows": ws,
            "low": min(w["left"] for w in ws) < LOW * 100, "url": "https://claude.ai/settings/usage",
            "hint": "Осталось лимита: " + "; ".join(f"{w['name']} {w['left']}%, {_when(w['resets'])}" for w in ws)
                    + f". Данные от {time.strftime('%d.%m %H:%M', time.localtime(_load().get('at') or 0))}."}
