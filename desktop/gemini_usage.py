"""Расход Gemini API, посчитанный самим Джарвисом (у Google нет API, чтобы узнать остаток предоплаты по ключу).

Каждый запрос Джарвиса к Gemini записывается: модель, токены (вход / выход, «размышления» считаются как выход),
картинки, секунды видео. Расход = цены из PRICES (или config.json → gemini.prices). Остаток = пополнения − расход.
Это ОЦЕНКА: цены взяты с запасом, ключ должен использоваться только Джарвисом. Сверять — в AI Studio (Dashboard > Usage).
Пополнения: голосом «пополнил Gemini на 20 долларов» ([[gemini: topup | 20]]) или «на Gemini осталось 25» ([[gemini: set | 25]]).
Хранится в data/gemini_usage.json; на главном экране — строка «Gemini ≈ …» рядом с балансом DeepSeek (plugins/balance.py).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "gemini_usage.json"
AI_STUDIO = "https://aistudio.google.com/usage"
_lock = threading.Lock()

# $ за 1 млн токенов (вход, выход); с запасом — лучше показать остаток чуть меньше настоящего, чем больше.
# Ноябрь 2026: 3.5 Flash $1.50/$9.00; 3.6 Flash $1.50/$7.50; 3.7 Flash по вводной цене дешевле — берём как 3.6;
# 3.5 Flash-Lite $0.30/$2.50. Картинка и секунда видео — оценка сверху.
PRICES = {
    "gemini-3.7-flash": (1.50, 7.50),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.30, 2.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "*pro*": (2.50, 15.00),
    "*": (1.50, 9.00),
}
IMAGE_PRICE = 0.07           # за одну созданную картинку
VIDEO_SECOND = 0.15          # за секунду видео (Veo / Omni)


def _cfg() -> dict:
    try:
        return (json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("gemini") or {})
    except (OSError, ValueError):
        return {}


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
    except (OSError, ValueError):
        pass
    return {"topups": [], "spent": 0.0, "months": {}, "models": {}, "log": []}


def _save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(FILE)


def price(model: str) -> tuple[float, float]:
    m = (model or "").lower().split("/")[-1]
    custom = _cfg().get("prices") or {}
    for table in (custom, PRICES):
        if m in table:
            v = table[m]
            return float(v[0]), float(v[1])
    for table in (custom, PRICES):
        for k, v in table.items():
            if k.startswith("*") and k != "*" and k.strip("*") in m:
                return float(v[0]), float(v[1])
    v = custom.get("*") or PRICES["*"]
    return float(v[0]), float(v[1])


def record(model: str, inp: int = 0, out: int = 0, images: int = 0, video_sec: float = 0, source: str = "") -> float:
    """Записать один запрос; вернуть его стоимость в $."""
    pin, pout = price(model)
    cost = inp / 1e6 * pin + out / 1e6 * pout + images * float(_cfg().get("image_price", IMAGE_PRICE)) \
        + video_sec * float(_cfg().get("video_second", VIDEO_SECOND))
    if cost <= 0:
        return 0.0
    with _lock:
        d = _load()
        month = time.strftime("%Y-%m")
        d["spent"] = round(float(d.get("spent", 0)) + cost, 6)
        d.setdefault("months", {})[month] = round(float(d["months"].get(month, 0)) + cost, 6)
        mm = d.setdefault("models", {}).setdefault(model or "?", {"cost": 0.0, "in": 0, "out": 0, "n": 0})
        mm["cost"] = round(mm["cost"] + cost, 6)
        mm["in"] += int(inp)
        mm["out"] += int(out)
        mm["n"] += 1
        log = d.setdefault("log", [])
        log.append({"t": int(time.time()), "m": model, "in": int(inp), "out": int(out), "img": images,
                    "vid": video_sec, "$": round(cost, 5), "src": source})
        d["log"] = log[-300:]
        _save(d)
    return cost


def record_google(model: str, resp, images: int = 0, source: str = "") -> float:
    """Ответ google-genai (usage_metadata)."""
    um = getattr(resp, "usage_metadata", None)
    inp = int(getattr(um, "prompt_token_count", 0) or 0) if um else 0
    out = (int(getattr(um, "candidates_token_count", 0) or 0) + int(getattr(um, "thoughts_token_count", 0) or 0)) if um else 0
    return record(model, inp, out, images=images, source=source)


def record_openai(model: str, usage, source: str = "") -> float:
    """Ответ в формате OpenAI (usage: prompt_tokens, completion_tokens) — объект или словарь."""
    if not usage:
        return 0.0
    get = (lambda k: usage.get(k)) if isinstance(usage, dict) else (lambda k: getattr(usage, k, None))
    inp = int(get("prompt_tokens") or 0)
    out = int(get("completion_tokens") or 0)
    det = get("completion_tokens_details")
    if det:                                         # «размышления», если Google вынес их отдельно от completion
        r = det.get("reasoning_tokens") if isinstance(det, dict) else getattr(det, "reasoning_tokens", None)
        tot = int(get("total_tokens") or 0)
        if r and tot and tot > inp + out:
            out += int(r)
    return record(model, inp, out, source=source)


def topup(amount: float) -> dict:
    with _lock:
        d = _load()
        d.setdefault("topups", []).append({"amount": round(float(amount), 2), "at": int(time.time())})
        _save(d)
    return summary()


def set_balance(left: float) -> dict:
    """«По AI Studio осталось X» — подгоняем: добавляем поправку к пополнениям."""
    with _lock:
        d = _load()
        cur = sum(float(t["amount"]) for t in d.get("topups", [])) - float(d.get("spent", 0))
        d.setdefault("topups", []).append({"amount": round(float(left) - cur, 4), "at": int(time.time()),
                                           "note": f"сверка: по AI Studio осталось {left}"})
        _save(d)
    return summary()


def summary() -> dict:
    d = _load()
    paid = sum(float(t["amount"]) for t in d.get("topups", []))
    spent = float(d.get("spent", 0))
    month = float((d.get("months") or {}).get(time.strftime("%Y-%m"), 0))
    return {"has_topups": bool(d.get("topups")), "paid": round(paid, 2), "spent": round(spent, 4),
            "left": round(paid - spent, 4), "month": round(month, 4), "models": d.get("models", {})}
