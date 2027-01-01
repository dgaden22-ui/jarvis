"""Джарвис · Учёба — пояса (очки за занятия), план на вечер, «Прочитай мне параграф», типы ошибок, взгляд издалека.

Хранилище: data/practice/<ребёнок>/{points,narrations,mistake_kinds}.json, data/plans/<ребёнок>/<дата>.json.
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
from pathlib import Path

import practice
import tutor

DATA = Path(__file__).resolve().parent / "data"
_LOCK = threading.RLock()

# ================================================================ пояса

# очков за действие и потолок очков за день по виду (чтобы не «накручивали» одним тренажёром)
POINTS = {
    "drill": (1, 40),            # верный ответ в тренажёре / английском
    "check_clean": (5, 30),      # «Проверь» — ошибок нет
    "self_fix": (8, 48),         # нашёл и исправил ошибку сам после подсказки «проверь строку»
    "review": (10, 40),          # тема из тетради ошибок повторена
    "dictation": (15, 30),
    "reading": (10, 30),
    "test": (15, 30),
    "narrate": (10, 30),         # прослушал параграф и ответил на вопросы
    "narrate_good": (5, 15),     # хорошо пересказал
    "plan_task": (5, 50),        # дело из плана на вечер сделано
    "plan_all": (15, 15),        # все дела плана сделаны
    "english_lesson": (15, 45),  # урок английского
    "english_test": (15, 15),    # тест по выученным словам
    "english_review": (5, 15),   # повторение слов
    "english_talk": (5, 10),     # поговорил с Джарвисом по-английски
    "blitz": (10, 30),           # блиц на время
    "quiz": (10, 10),            # вечерняя викторина
    "explain": (10, 20),         # объяснил тему Джарвису
    "gift": (0, 10 ** 6),        # подарок от родителя (очки указываются явно)
}
BELTS = [  # (с какого числа очков, название, цвет)
    (0, "белый", "#f2f2f2"), (150, "жёлтый", "#ffd83a"), (400, "оранжевый", "#ff9a2e"),
    (800, "зелёный", "#3fbf5f"), (1400, "синий", "#3b82f6"), (2200, "коричневый", "#8b5a2b"),
    (3500, "чёрный", "#111111"),
]
KIND_NAMES = {"drill": "тренажёр", "check_clean": "задание без ошибок", "self_fix": "сам нашёл ошибку",
              "review": "повторил тему ошибок", "dictation": "диктант", "reading": "чтение вслух",
              "test": "проверочная", "narrate": "параграф", "narrate_good": "хороший пересказ",
              "plan_task": "дело из плана", "plan_all": "весь план сделан", "gift": "подарок от папы",
              "english_lesson": "урок английского", "english_test": "тест по английскому",
              "english_review": "повторил английские слова", "english_talk": "разговор по-английски",
              "blitz": "блиц на время", "quiz": "вечерняя викторина", "explain": "объяснил тему Джарвису"}


def _belt(total: int) -> dict:
    cur, nxt = BELTS[0], None
    for i, b in enumerate(BELTS):
        if total >= b[0]:
            cur, nxt = b, (BELTS[i + 1] if i + 1 < len(BELTS) else None)
    return {"name": cur[1], "color": cur[2], "from": cur[0],
            "next": nxt[1] if nxt else "", "next_at": nxt[0] if nxt else None, "next_color": nxt[2] if nxt else ""}


def belt(child: str) -> dict:
    d = practice._load(child, "points", {"total": 0, "days": {}, "log": []})
    today = time.strftime("%Y-%m-%d")
    b = _belt(int(d.get("total", 0)))
    b.update(total=int(d.get("total", 0)), today=sum((d.get("days") or {}).get(today, {}).values()))
    return b


def award(child: str, kind: str, n: int = 1, pts: int | None = None, why: str = "") -> dict | None:
    """Начислить очки. Возвращает {pts,total,belt,new_belt} или None, если очков нет (потолок дня)."""
    if not child or kind not in POINTS:
        return None
    per, cap = POINTS[kind]
    want = int(pts if pts is not None else per * max(1, n))
    if want <= 0:
        return None
    with _LOCK:
        d = practice._load(child, "points", {"total": 0, "days": {}, "log": []})
        today = time.strftime("%Y-%m-%d")
        day = d.setdefault("days", {}).setdefault(today, {})
        got = min(want, max(0, cap - day.get(kind, 0)))
        if got <= 0:
            return None
        before = _belt(int(d.get("total", 0)))["name"]
        day[kind] = day.get(kind, 0) + got
        d["total"] = int(d.get("total", 0)) + got
        d["log"] = (d.get("log", []) + [{"t": time.time(), "kind": kind, "pts": got, "why": why[:80]}])[-300:]
        for k in sorted(d["days"])[:-120]:
            d["days"].pop(k, None)
        practice._save(child, "points", d)
    b = _belt(int(d["total"]))
    return {"pts": got, "why": why or KIND_NAMES.get(kind, ""), "total": d["total"], "belt": b,
            "new_belt": b["name"] if b["name"] != before else ""}


def points_summary(child: str, days: int = 14) -> dict:
    d = practice._load(child, "points", {"total": 0, "days": {}, "log": []})
    b = belt(child)
    dates = [time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400)) for i in range(days)][::-1]
    by_day = [{"date": x, "pts": sum((d.get("days") or {}).get(x, {}).values())} for x in dates]
    by_kind: dict = {}
    for x in dates:
        for k, v in ((d.get("days") or {}).get(x) or {}).items():
            by_kind[KIND_NAMES.get(k, k)] = by_kind.get(KIND_NAMES.get(k, k), 0) + v
    return {"belt": b, "days": by_day, "by_kind": by_kind, "log": (d.get("log") or [])[-15:][::-1],
            "belts": [{"from": x[0], "name": x[1], "color": x[2]} for x in BELTS]}


# ================================================================ типы ошибок (досадные ошибки)

MISTAKE_KINDS = ["вычисление", "знак", "переписал неверно", "единицы", "порядок действий",
                 "не дочитал условие", "оформление", "правило"]


def add_kinds(child: str, items: list):
    """Посчитать типы ошибок по дням (для статистики «какие ошибки повторяются»)."""
    if not items:
        return
    with _LOCK:
        d = practice._load(child, "mistake_kinds", {})
        today = time.strftime("%Y-%m-%d")
        day = d.setdefault(today, {})
        for m in items:
            k = str(m.get("kind") or "").strip().lower()
            if k not in MISTAKE_KINDS:
                k = "правило" if not k else ("вычисление" if "вычисл" in k or "счёт" in k or "счет" in k else
                                             "знак" if "знак" in k else "правило")
            day[k] = day.get(k, 0) + 1
        for k in sorted(d)[:-120]:
            d.pop(k, None)
        practice._save(child, "mistake_kinds", d)


def kinds_summary(child: str, days: int = 30) -> list:
    d = practice._load(child, "mistake_kinds", {})
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    tot: dict = {}
    for day, v in d.items():
        if day >= since:
            for k, n in v.items():
                tot[k] = tot.get(k, 0) + n
    return sorted(({"kind": k, "count": n} for k, n in tot.items()), key=lambda x: -x["count"])


SELF_CHECK = tutor.SELF_CHECK


# ================================================================ план на вечер

def _plan_path(child: str, day: str | None = None) -> Path:
    return DATA / "plans" / re.sub(r"[^\w-]", "_", child or "x") / f"{day or time.strftime('%Y-%m-%d')}.json"


def plan(child: str, day: str | None = None) -> dict:
    return _jload(_plan_path(child, day), {"items": [], "for": ""})


def _jload(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _jsave(p: Path, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _plan_save(child: str, d: dict):
    _jsave(_plan_path(child), d)


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (t or "").lower().replace("ё", "е"))).strip()


def plan_add(child: str, items: list, for_day: str = "") -> dict:
    with _LOCK:
        d = plan(child)
        have = {_norm(i["subject"] + " " + i["task"]) for i in d["items"]}
        for it in items:
            subj = str(it.get("subject") or "").strip()[:40]
            task = str(it.get("task") or "").strip()[:300]
            if not (subj or task) or _norm(subj + " " + task) in have:
                continue
            d["items"].append({"id": f"{int(time.time() * 1000) % 10 ** 9}{len(d['items'])}", "subject": subj, "task": task,
                               "done": False, "t": time.time()})
            have.add(_norm(subj + " " + task))
        if for_day:
            d["for"] = for_day[:40]
        _plan_save(child, d)
    return d


def plan_toggle(child: str, iid: str, done: bool) -> tuple[dict, list]:
    awards = []
    with _LOCK:
        d = plan(child)
        for it in d["items"]:
            if it["id"] == iid:
                was = it.get("done")
                it["done"] = bool(done)
                it["done_t"] = time.time() if done else None
                if done and not was and not it.get("rewarded"):
                    it["rewarded"] = True
                    a = award(child, "plan_task", why=f"сделал: {it['subject']}")
                    if a:
                        awards.append(a)
        if d["items"] and all(i.get("done") for i in d["items"]) and not d.get("all_rewarded"):
            d["all_rewarded"] = True
            a = award(child, "plan_all", why="весь план на вечер")
            if a:
                awards.append(a)
        _plan_save(child, d)
    return d, awards


def plan_delete(child: str, iid: str) -> dict:
    with _LOCK:
        d = plan(child)
        d["items"] = [i for i in d["items"] if i["id"] != iid]
        _plan_save(child, d)
    return d


WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

PLAN_PROMPT = """На фото — школьный дневник (бумажный или экран электронного дневника) ученика {grade} класса.
Сегодня {today}, {weekday}. Найди домашнее задание на БЛИЖАЙШИЙ следующий учебный день (обычно завтра;
если сегодня пятница или суббота — на понедельник). Если видно задания только на один день — возьми их.
Перепиши каждое задание по предметам дословно, как записано (номера упражнений, страницы, параграфы).
Если по предмету «нет» или пусто — пропусти. Не выдумывай.
Ответь JSON: {{"for":"на какой день (например: понедельник, 7 декабря)","items":[{{"subject":"Математика","task":"с. 34 № 5, 7"}}],
"quality":"хорошо"|"частично"|"плохо","advice":"если плохо видно — что поправить, иначе пусто"}}"""


def plan_from_shot(child: dict, jpeg: bytes, cfg: dict, usage) -> dict:
    jpeg = tutor._shrink(jpeg)
    model = (cfg.get("models") or {}).get("read", "deepseek-flash")
    lt = time.localtime()
    prompt = PLAN_PROMPT.format(grade=child.get("grade") or "?", today=time.strftime("%d.%m.%Y", lt),
                                weekday=WEEKDAYS[lt.tm_wday])
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode(), "detail": "high"}},
        {"type": "text", "text": prompt}]}]
    try:
        txt, u = tutor.ds_chat(msgs, model, json_mode=True, max_tokens=1200, temperature=0.1)
        usage.add(model, u, child["id"])
        r = tutor._json(txt)
    except Exception as e:  # noqa: BLE001
        if (cfg.get("models") or {}).get("read_fallback") != "gemini":
            raise
        r = _gemini_json(jpeg, prompt, e)
    items = [i for i in (r.get("items") or []) if isinstance(i, dict) and (i.get("task") or i.get("subject"))]
    d = plan_add(child["id"], items, str(r.get("for") or ""))
    return {"plan": d, "found": len(items), "quality": r.get("quality", ""), "advice": r.get("advice", ""), "for": r.get("for", "")}


def _gemini_json(jpeg: bytes, prompt: str, first_err) -> dict:
    import sys
    if str(tutor.JARVIS) not in sys.path:
        sys.path.insert(0, str(tutor.JARVIS))
    import google_net  # noqa: WPS433
    from google.genai import types
    cl = google_net.client()
    r = cl.models.generate_content(model="gemini-2.5-flash", contents=[
        types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"), prompt + "\nОтветь только JSON."])
    return tutor._json(r.text or "")


# ================================================================ «Прочитай мне параграф»

NARRATE_READ = """На фото — страница учебника для ученика {grade} класса. Перепиши ОСНОВНОЙ текст параграфа ДОСЛОВНО
(без номеров заданий, вопросов в конце, подписей к картинкам, колонтитулов). Исправь только явные переносы слов.
Если основного текста нет (только задания) — верни пустой text.
Потом составь {nq} коротких вопроса на понимание прочитанного (по порядку текста) — так, чтобы ответ был в тексте,
и 4–6 главных мыслей текста для проверки пересказа.
JSON: {{"title":"заголовок или тема","subject":"предмет","text":"текст, абзацы через \\n",
"questions":[{{"q":"вопрос","a":"короткий верный ответ по тексту"}}],"points":["главная мысль 1", "..."],
"quality":"хорошо"|"частично"|"плохо","advice":"если плохо видно — что поправить"}}"""

NARRATE_CHECK = """Ученик {grade} класса послушал текст и ответил на вопросы, потом пересказал. Оцени по-доброму.
ТЕКСТ:
<<<
{text}
>>>
ВОПРОСЫ, верные ответы и что ответил ребёнок (распознано голосом, возможны ошибки распознавания — не придирайся):
{qa}
ГЛАВНЫЕ МЫСЛИ для пересказа: {points}
ПЕРЕСКАЗ РЕБЁНКА (распознан голосом): {retell}
Для каждого вопроса: "верно" | "частично" | "неверно" | "нет ответа". Для неверных — коротко подскажи, где в тексте
об этом сказано (можно назвать верный ответ — это проверка понимания, а не домашка).
Пересказ: какие главные мысли он назвал, какие пропустил. Оценка пересказа: "хорошо" | "неплохо" | "попробуем ещё".
JSON: {{"answers":[{{"n":1,"status":"верно","hint":""}}],"covered":["..."],"missed":["..."],
"retell":"хорошо"|"неплохо"|"попробуем ещё","say":"2–3 фразы вслух: похвала и что запомнить"}}"""


def narrate_new(child: dict, jpeg: bytes, cfg: dict, usage, book_text: str = "") -> dict:
    jpeg = tutor._shrink(jpeg)
    model = (cfg.get("models") or {}).get("read", "deepseek-flash")
    nq = 3 if str(child.get("grade") or "3") in ("1", "2", "3", "4") else 4
    prompt = NARRATE_READ.format(grade=child.get("grade") or "?", nq=nq)
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode(), "detail": "high"}},
        {"type": "text", "text": prompt}]}]
    try:
        txt, u = tutor.ds_chat(msgs, model, json_mode=True, max_tokens=3000, temperature=0.1)
        usage.add(model, u, child["id"])
        d = tutor._json(txt)
    except Exception as e:  # noqa: BLE001
        if (cfg.get("models") or {}).get("read_fallback") != "gemini":
            raise
        d = _gemini_json(jpeg, prompt, e)
    d["text"] = str(d.get("text") or "").strip()
    if len(d["text"].split()) < 15 and book_text and len(book_text.split()) > 40:
        d["text"] = book_text.strip()[:4000]
        d["from_book"] = True
    d["questions"] = [q for q in (d.get("questions") or []) if isinstance(q, dict) and q.get("q")][:5]
    d["points"] = [str(p) for p in (d.get("points") or [])][:8]
    d["id"] = time.strftime("%Y%m%d%H%M%S")
    d["sentences"] = sentences(d["text"])
    practice._save(child["id"], "narrate_cur", d)
    return {k: d.get(k) for k in ("id", "title", "subject", "text", "sentences", "quality", "advice", "from_book")} | \
        {"questions": [q["q"] for q in d["questions"]]}


def sentences(text: str) -> list:
    """Текст → предложения для чтения по одному (длинные режем по запятой)."""
    out = []
    for para in (text or "").split("\n"):
        for s in re.split(r"(?<=[.!?…])\s+(?=[А-ЯЁA-Z«\"—-])", para.strip()):
            s = s.strip()
            if not s:
                continue
            while len(s) > 260:
                cut = s.rfind(",", 0, 220)
                if cut < 60:
                    break
                out.append(s[:cut + 1])
                s = s[cut + 1:].strip()
            out.append(s)
    return out


def narrate_check(child: dict, nid: str, answers: list, retell: str, cfg: dict, usage) -> dict:
    cur = practice._load(child["id"], "narrate_cur", {})
    if not cur or cur.get("id") != nid:
        return {"error": "Текст не найден — сфотографируй страницу ещё раз."}
    qs = cur.get("questions") or []
    qa = "\n".join(f"{i + 1}. {q.get('q')} (верно: {q.get('a')}) → ребёнок: {(answers[i] if i < len(answers) else '') or '—'}"
                   for i, q in enumerate(qs))
    model = (cfg.get("models") or {}).get("tutor", "deepseek-v4-pro")
    txt, u = tutor.ds_chat([{"role": "user", "content": NARRATE_CHECK.format(
        grade=child.get("grade") or "?", text=cur.get("text", "")[:5000], qa=qa or "—",
        points="; ".join(cur.get("points") or []) or "—", retell=(retell or "—")[:3000])}],
        model, json_mode=True, max_tokens=1200, temperature=0.3)
    usage.add(model, u, child["id"])
    d = tutor._json(txt)
    ok = sum(1 for a in d.get("answers") or [] if a.get("status") == "верно")
    half = sum(1 for a in d.get("answers") or [] if a.get("status") == "частично")
    rec = {"t": time.time(), "title": cur.get("title"), "subject": cur.get("subject"), "questions": len(qs),
           "ok": ok, "half": half, "retell": d.get("retell", ""), "missed": (d.get("missed") or [])[:6]}
    lst = practice._load(child["id"], "narrations", [])
    practice._save(child["id"], "narrations", (lst + [rec])[-100:])
    awards = [a for a in (award(child["id"], "narrate", why=f"параграф «{cur.get('title') or ''}»"[:60]),
                          award(child["id"], "narrate_good", why="хороший пересказ") if d.get("retell") == "хорошо" else None) if a]
    d["score"] = f"{ok} из {len(qs)}" + (f" (+{half} частично)" if half else "")
    d["awards"] = awards
    return d


def narrations(child: str, days: int = 14) -> list:
    since = time.time() - days * 86400
    return [r for r in practice._load(child, "narrations", []) if r.get("t", 0) >= since][-10:]


# ================================================================ взгляд издалека

LIVE: dict = {"want": 0.0, "frames": {}}       # frames: устройство → (время, jpeg, ребёнок)


def live_want() -> bool:
    return time.time() - LIVE["want"] < 20


def live_frame(device: str, jpeg: bytes, child: str):
    LIVE["frames"][device] = (time.time(), jpeg, child)


def live_latest() -> tuple[float, bytes, str, str] | None:
    LIVE["want"] = time.time()
    best = None
    for dev, (t, j, c) in LIVE["frames"].items():
        if not best or t > best[0]:
            best = (t, j, c, dev)
    return best
