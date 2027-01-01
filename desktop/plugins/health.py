"""Здоровье и сон с часов (11.12.2026).

Часы → их приложение (Mi Fitness, Zepp, Samsung Health…) → Health Connect на телефоне → приложение Джарвиса
(HealthSync.kt) → команда health_push → data/health.json здесь, на ПК. Наружу данные никуда не уходят.

Что умеет:
- Телефон: health_push {sleep, days, offset_now, …} — принять данные; health_get — сводка для карточки «Сон и здоровье».
- Утро: как только пришёл сон за прошедшую ночь — один раз в день тихое push-уведомление «к сведению»
  («Сон 6 ч 40 мин, 0:50–7:30…»), и та же строка — Джарвису в разговор. Мало сна 3 ночи подряд — добавляет мягкое замечание.
- «Мозг» видит короткую строку о сне/шагах/пульсе, когда разговор про сон, усталость, шаги, пульс, и в первой фразе утра.
- Умение [[health: сон | неделя | шаги]] — сводка словами.
server.py и remote_link.py не правятся: команды регистрируются при запуске, brain._stamp оборачивается.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAME = "health"
DESCRIPTION = ("сон, шаги и пульс с часов пользователь (через Health Connect на телефоне). Аргумент: «сон» — прошлая ночь, "
               "«неделя» — сон за 7 ночей, «шаги» — шаги и пульс за сегодня.")
EXAMPLE = "[[health: неделя]]"

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "health.json"
LOCK = threading.Lock()
_S: dict = {"core": None, "brain": None, "conv": None, "morning_ctx": ""}

LOW_SLEEP_MIN = 6 * 60        # меньше 6 часов — «мало»
MERGE_GAP = 90 * 60           # куски сна одного источника с перерывом до 1,5 ч — одна ночь
WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
TOPIC_RE = re.compile(r"сон|сна\b|спал|спат|выспал|проснул|устал|бодр|самочувств|шаг|прош[её]л|ходил|пульс|сердц|"
                      r"здоров|часы|браслет|фитнес|утро|утра\b", re.I)


# ------------------------------------------------------------------ хранение
def _load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(FILE)


def _tz(d: dict) -> timezone:
    return timezone(timedelta(seconds=int(d.get("offset") or 5 * 3600)))   # по умолчанию — Екатеринбург


def _local(ts: float, d: dict) -> datetime:
    return datetime.fromtimestamp(ts, _tz(d))


def _today(d: dict) -> str:
    return datetime.now(_tz(d)).date().isoformat()


def _dur(minutes: float | None) -> str:
    if minutes is None:
        return "—"
    m = int(round(minutes))
    return f"{m // 60} ч {m % 60} мин" if m >= 60 else f"{m} мин"


def _nights_word(k: int) -> str:
    if k % 10 == 1 and k % 100 != 11:
        return f"{k} ночь"
    if 2 <= k % 10 <= 4 and not 12 <= k % 100 <= 14:
        return f"{k} ночи"
    return f"{k} ночей"


def _hm(ts: float, d: dict) -> str:
    t = _local(ts, d)
    return f"{t.hour}:{t.minute:02d}"


# ------------------------------------------------------------------ сон: из сессий — ночи
def _nights(sessions: list[dict], d: dict) -> dict[str, dict]:
    """Сессии Health Connect → одна главная ночь на дату пробуждения (дремота днём и дубли других источников — мимо)."""
    by_src: dict[str, list[dict]] = {}
    for s in sessions:
        try:
            a, b = float(s["start"]), float(s["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if b - a < 20 * 60:
            continue
        by_src.setdefault(str(s.get("src") or "?"), []).append(
            {"start": a, "end": b, "stages": dict(s.get("stages") or {}), "src": str(s.get("src") or "?")})
    nights: dict[str, list[dict]] = {}
    for src, items in by_src.items():
        items.sort(key=lambda x: x["start"])
        merged: list[dict] = []
        for x in items:
            if merged and x["start"] - merged[-1]["end"] <= MERGE_GAP:
                m = merged[-1]
                m["end"] = max(m["end"], x["end"])
                for k, v in x["stages"].items():
                    m["stages"][k] = m["stages"].get(k, 0) + v
            else:
                merged.append(dict(x))
        for m in merged:
            st = m["stages"]
            asleep = sum(float(st.get(k, 0)) for k in ("deep", "light", "rem", "sleep"))
            m["minutes"] = round(asleep if asleep > 0 else (m["end"] - m["start"]) / 60 - float(st.get("awake", 0)))
            end_local = _local(m["end"], d)
            if not (3 <= end_local.hour < 15) and m["minutes"] < 4 * 60:
                continue                                       # короткий дневной/вечерний сон — не «ночь»
            nights.setdefault(end_local.date().isoformat(), []).append(m)
    out = {}
    for day, cands in nights.items():
        # предпочитаем источник с фазами (часы), среди них — самый длинный
        best = max(cands, key=lambda m: (1 if any(k in m["stages"] for k in ("deep", "rem", "light")) else 0, m["minutes"]))
        st = best["stages"]
        out[day] = {"date": day, "start": int(best["start"]), "end": int(best["end"]), "minutes": best["minutes"],
                    "src": best["src"], **{k: round(float(st[k])) for k in ("deep", "light", "rem", "awake") if k in st}}
    return out


# ------------------------------------------------------------------ сводки
def _sorted_nights(d: dict) -> list[dict]:
    return [d["nights"][k] for k in sorted(d.get("nights") or {})]


def _last_night(d: dict) -> dict | None:
    ns = _sorted_nights(d)
    if not ns:
        return None
    yday = (datetime.now(_tz(d)).date() - timedelta(days=1)).isoformat()
    return ns[-1] if ns[-1]["date"] >= yday else None


def _avg(ns: list[dict]) -> float | None:
    return sum(n["minutes"] for n in ns) / len(ns) if ns else None


def night_text(n: dict, d: dict) -> str:
    parts = [f"сон {_dur(n['minutes'])} ({_hm(n['start'], d)}–{_hm(n['end'], d)}"]
    if n.get("deep") is not None:
        parts.append(f", глубокий {_dur(n['deep'])}")
    if n.get("rem") is not None:
        parts.append(f", быстрый {_dur(n['rem'])}")
    if (n.get("awake") or 0) >= 10:
        parts.append(f", просыпались на {_dur(n['awake'])}")
    return "".join(parts) + ")"


def _low_streak(d: dict) -> int:
    k = 0
    for n in reversed(_sorted_nights(d)):
        if n["minutes"] < LOW_SLEEP_MIN:
            k += 1
        else:
            break
    return k


def _today_day(d: dict) -> dict | None:
    return (d.get("days") or {}).get(_today(d))


def summary(d: dict | None = None, what: str = "") -> str:
    d = d if d is not None else _load()
    if not d.get("nights") and not d.get("days"):
        return ("Данных с часов пока нет. В приложении Джарвиса на телефоне: «Сегодня» → «Сон и здоровье» → "
                "«Подключить сон и шаги».")
    w = (what or "").lower()
    ns = _sorted_nights(d)
    if "недел" in w:
        last = ns[-7:]
        if not last:
            return "Сна за неделю нет в данных."
        rows = [f"{WD[datetime.fromisoformat(n['date']).weekday()]} {_dur(n['minutes'])}" for n in last]
        return (f"Сон за {_nights_word(len(last))}: в среднем {_dur(_avg(last))}. " + ", ".join(rows) + ".")
    if "шаг" in w or "пульс" in w:
        t = _today_day(d)
        if not t:
            return "За сегодня шагов и пульса пока нет."
        out = [f"Сегодня {t.get('steps', 0)} шагов"]
        if t.get("rhr"):
            out.append(f"пульс в покое {t['rhr']}")
        elif t.get("hr_avg"):
            out.append(f"средний пульс {t['hr_avg']}")
        return ", ".join(out) + "."
    n = _last_night(d)
    if not n:
        return "Сна за прошлую ночь пока нет — часы ещё не передали данные."
    avg = _avg(ns[-7:])
    return f"Прошлой ночью {night_text(n, d)}. В среднем за неделю {_dur(avg)}."


def context_line(d: dict | None = None) -> str:
    """Короткая строка для «мозга»."""
    d = d if d is not None else _load()
    if not d.get("nights") and not d.get("days"):
        return ""
    bits = []
    n = _last_night(d)
    if n:
        bits.append("прошлой ночью " + night_text(n, d))
    avg = _avg(_sorted_nights(d)[-7:])
    if avg:
        bits.append(f"в среднем за 7 ночей {_dur(avg)}")
    t = _today_day(d)
    if t:
        if t.get("steps") is not None:
            bits.append(f"сегодня {t['steps']} шагов")
        if t.get("rhr"):
            bits.append(f"пульс в покое {t['rhr']}")
    if not bits:
        return ""
    return ("[Данные с часов пользователя: " + "; ".join(bits) +
            ". Упоминай, только если спрашивают про сон/здоровье или это к месту утром; без нравоучений.]\n")


# ------------------------------------------------------------------ утро: один раз в день, когда пришёл сон
def _morning(d: dict) -> str:
    today = _today(d)
    n = (d.get("nights") or {}).get(today)
    if not n or d.get("morning_sent") == today:
        return ""
    if time.time() - n["end"] > 10 * 3600:            # данные пришли к вечеру — уже не «утро»
        d["morning_sent"] = today
        return ""
    d["morning_sent"] = today
    text = "Сон: " + night_text(n, d).removeprefix("сон ")
    avg = _avg(_sorted_nights(d)[-7:])
    if avg:
        text += f". В среднем за неделю {_dur(avg)}"
    k = _low_streak(d)
    if k >= 3:
        text += f". Уже {_nights_word(k)} подряд меньше 6 часов — может, сегодня лечь пораньше"
    return text + "."


def _announce(text: str):
    try:
        import remote_link
        if remote_link.S.get("online"):
            remote_link.notify(text, title="Джарвис · сон", kind="info")
    except Exception as e:  # noqa: BLE001
        print(f"[здоровье] push не ушёл: {e}", file=sys.stderr)
    brain = _S.get("brain")
    if brain is not None and hasattr(brain, "note"):
        try:
            brain.note(f"С часов пришли данные о сне: {text}")
        except Exception:  # noqa: BLE001
            pass
    _S["morning_ctx"] = text


# ------------------------------------------------------------------ команды телефона
def m_health_push(p: dict):
    with LOCK:
        d = _load()
        if p.get("offset_now") is not None:
            d["offset"] = int(p["offset_now"])
        nights = d.setdefault("nights", {})
        new = _nights([x for x in (p.get("sleep") or []) if isinstance(x, dict)], d)
        nights.update(new)                       # свежие данные за эти даты заменяют старые
        days = d.setdefault("days", {})
        for x in p.get("days") or []:
            if isinstance(x, dict) and x.get("date"):
                days[str(x["date"])] = {k: (round(v) if isinstance(v, float) else v) for k, v in x.items()}
        srcs = sorted({str(x.get("src")) for x in (p.get("sleep") or []) if isinstance(x, dict) and x.get("src")})
        if srcs:
            d["sources"] = srcs
        d["granted"] = p.get("granted") or d.get("granted") or []
        d["updated"] = time.time()
        if p.get("errors"):
            d["errors"] = p["errors"]
        else:
            d.pop("errors", None)
        for key in ("nights", "days"):          # храним год
            for k in sorted(d[key])[:-400]:
                d[key].pop(k, None)
        morning = _morning(d)
        _save(d)
    if morning:
        threading.Thread(target=_announce, args=(morning,), daemon=True).start()
    n = len(new)
    return {"ok": True, "nights": n, "days": len(p.get("days") or []),
            "text": f"отправлено: ночей {n}, дней {len(p.get('days') or [])}"}


def m_health_get(_p: dict):
    d = _load()
    ns = _sorted_nights(d)[-14:]
    nights = [{**n, "wd": WD[datetime.fromisoformat(n["date"]).weekday()]} for n in ns]
    days = [d["days"][k] for k in sorted(d.get("days") or {})][-14:]
    k = _low_streak(d)
    return {"nights": nights, "days": days, "last_night": _last_night(d), "today": _today_day(d),
            "updated": d.get("updated"), "sources": d.get("sources") or [], "errors": d.get("errors") or [],
            "note": f"{_nights_word(k)} подряд меньше 6 часов" if k >= 3 else ""}


METHODS = {"health_push": m_health_push, "health_get": m_health_get}


# ------------------------------------------------------------------ «мозг»: строка о здоровье к месту
def _wrap_brain(brain):
    if brain is None or getattr(brain, "_health_wrapped", False) or not hasattr(brain, "_stamp"):
        return False
    orig = brain._stamp
    seen = {"day": ""}

    def stamped(text: str) -> str:
        out = orig(text)
        try:
            d = _load()
            today = _today(d) if d else ""
            first_morning = bool(d) and seen["day"] != today and 4 <= datetime.now(_tz(d)).hour < 13
            if d and (TOPIC_RE.search(text or "") or first_morning):
                seen["day"] = today
                line = context_line(d)
                if line:
                    return line + out
        except Exception as e:  # noqa: BLE001
            print(f"[здоровье] {e}", file=sys.stderr)
        return out

    brain._stamp = stamped
    brain._health_wrapped = True
    return True


def start(ctx: dict):
    _S["core"] = ctx.get("core")
    _S["brain"] = ctx.get("brain")
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
    except Exception as e:  # noqa: BLE001
        print(f"[здоровье] команды для телефона не подключились: {e}", file=sys.stderr)
    ok = _wrap_brain(_S["brain"])
    print("[здоровье] сон и шаги с часов: готово" + ("" if ok else " (без подсказки мозгу)"))


def run(arg: str, ctx: dict):
    return summary(None, arg or "")
