"""Джарвис · Учёба — тренажёры и режимы: тетрадь ошибок, счёт и умножение, словарные слова, английский,
диктант, техника чтения, пробная проверочная.

Хранилище: data/practice/<ребёнок>/{mistakes,facts,reading,tests,dictations}.json.
Счёт, умножение, словарные и английские слова — без ИИ (бесплатно). Диктант, тексты для чтения, проверочная
и повторение ошибок — DeepSeek (tutor.ds_chat).
"""
from __future__ import annotations

import json
import random
import re
import time
from pathlib import Path

import tutor

DATA = Path(__file__).resolve().parent / "data" / "practice"
DAY = 86400
REVIEW_STEPS = [1, 3, 7, 14]           # через сколько дней повторять тему ошибки


def _dir(child: str) -> Path:
    return DATA / re.sub(r"[^\w-]", "_", child or "x")


def _load(child: str, name: str, default):
    try:
        return json.loads((_dir(child) / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(child: str, name: str, d):
    p = _dir(child) / f"{name}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (t or "").lower().replace("ё", "е"))).strip()


# ================================================================ тетрадь ошибок

def add_mistakes(child: str, items: list):
    if not items:
        return
    d = _load(child, "mistakes", {})
    now = time.time()
    for m in items:
        topic = str(m.get("topic") or "").strip()[:120]
        if not topic:
            continue
        key = _norm(topic)[:80]
        e = d.get(key) or {"topic": topic, "subject": str(m.get("subject") or "")[:40], "count": 0, "examples": [],
                           "step": 0, "first": now}
        e["count"] += 1
        e["last"] = now
        e["step"] = 0                                  # снова ошибся — повторяем с завтрашнего дня
        e["next"] = now + REVIEW_STEPS[0] * DAY
        ex = str(m.get("example") or "").strip()[:160]
        if ex and ex not in e["examples"]:
            e["examples"] = (e["examples"] + [ex])[-5:]
        d[key] = e
    _save(child, "mistakes", d)


def mistakes(child: str) -> list:
    d = _load(child, "mistakes", {})
    out = []
    for k, e in d.items():
        e = dict(e, key=k, due=e.get("next", 0) <= time.time() and not e.get("done"))
        out.append(e)
    return sorted(out, key=lambda e: (not e["due"], -e.get("count", 0)))


def review_done(child: str, key: str, ok: bool):
    d = _load(child, "mistakes", {})
    e = d.get(key)
    if not e:
        return
    if ok:
        e["step"] = e.get("step", 0) + 1
        if e["step"] >= len(REVIEW_STEPS):
            e["done"] = True
        else:
            e["next"] = time.time() + REVIEW_STEPS[e["step"]] * DAY
    else:
        e["step"] = 0
        e["next"] = time.time() + DAY
    e["reviewed"] = time.time()
    _save(child, "mistakes", d)


def review_tasks(child: dict, cfg: dict, usage) -> dict:
    """2–3 задания на повторение тем из тетради ошибок, срок которых подошёл."""
    due = [e for e in mistakes(child["id"]) if e["due"]][:2]
    if not due:
        return {"empty": True, "say": "Повторять пока нечего — ошибок, которые пора повторить, нет. Молодец!"}
    lst = "\n".join(f"- {e['subject']}: {e['topic']} (пример ошибки: {'; '.join(e['examples'][-2:])})" for e in due)
    prompt = (f"Ребёнок {child.get('grade', '?')} класса раньше ошибался в темах:\n{lst}\n"
              "Составь по 2 коротких задания на КАЖДУЮ тему, по уровню его класса, с другими числами/словами. "
              "Ответы не пиши. JSON: {\"tasks\":[{\"topic\":\"тема\",\"text\":\"задание\"}],"
              "\"say\":\"1 фраза: что сейчас повторим\"}")
    txt, u = tutor.ds_chat([{"role": "user", "content": prompt}], _model(cfg), json_mode=True, max_tokens=900)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    d["keys"] = [e["key"] for e in due]
    return d


def _model(cfg: dict) -> str:
    return (cfg.get("models") or {}).get("tutor", "deepseek-v4-pro")


# ================================================================ счёт и умножение (без ИИ)

def _facts(child: str) -> dict:
    return _load(child, "facts", {})


def drill_math(child: dict, kind: str) -> dict:
    grade = int(re.sub(r"\D", "", str(child.get("grade") or "3")) or 3)
    f = _facts(child["id"])
    if kind == "mult":
        cands = [(a, b) for a in range(2, 10) for b in range(2, 10)]
        w = [1 + 4 * f.get(f"{a}x{b}", {}).get("err", 0) - 0.5 * min(f.get(f"{a}x{b}", {}).get("ok", 0), 1) for a, b in cands]
        a, b = random.choices(cands, weights=[max(.3, x) for x in w])[0]
        if random.random() < 0.3:                       # иногда деление
            return {"kind": kind, "q": f"{a * b} : {a}", "say": f"{a * b} разделить на {a}", "answer": str(b), "fact": f"{a}x{b}"}
        return {"kind": kind, "q": f"{a} × {b}", "say": f"{a} умножить на {b}", "answer": str(a * b), "fact": f"{a}x{b}"}
    top = 20 if grade <= 1 else 100 if grade <= 3 else 1000
    op = random.choice("+-")
    a = random.randint(top // 10, top - 1)
    b = random.randint(1, top - a if op == "+" else a)
    ans = a + b if op == "+" else a - b
    return {"kind": kind, "q": f"{a} {'+' if op == '+' else '−'} {b}", "say": f"{a} {'плюс' if op == '+' else 'минус'} {b}",
            "answer": str(ans), "fact": f"{op}{a // 10 * 10}"}


_NUMS = {"ноль": 0, "один": 1, "одна": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7,
         "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14,
         "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19, "двадцать": 20,
         "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80,
         "девяносто": 90, "сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500, "шестьсот": 600,
         "семьсот": 700, "восемьсот": 800, "девятьсот": 900}


def spoken_number(t: str) -> str:
    """«пятьдесят шесть» → «56»; цифры оставляем."""
    t = _norm(t)
    m = re.search(r"\d+", t)
    if m:
        return m.group(0)
    total, hit = 0, False
    for w in t.split():
        if w in _NUMS:
            total += _NUMS[w]
            hit = True
    return str(total) if hit else ""


def drill_answer(child: str, item: dict, answer: str) -> dict:
    kind = item.get("kind")
    if kind in ("mult", "mental"):
        got = spoken_number(answer)
        ok = got == str(item.get("answer"))
        f = _facts(child)
        e = f.setdefault(item.get("fact", "?"), {"ok": 0, "err": 0})
        if ok:
            e["ok"] += 1
            e["err"] = max(0, e["err"] - 1)
        else:
            e["err"] += 1
        _save(child, "facts", f)
        _log_drill(child, kind, ok)
        return {"ok": ok, "got": got}
    if kind == "words":
        ok = _norm(answer) == _norm(item.get("answer", ""))
        _log_drill(child, kind, ok)
        return {"ok": ok}
    if kind == "english":
        heard = [_norm(x) for x in (item.get("heard") or [answer])]
        target = _norm(item.get("answer", ""))
        ok = any(target == h or target in h.split() or h.replace(" ", "") == target.replace(" ", "") for h in heard if h)
        _log_drill(child, kind, ok)
        return {"ok": ok}
    return {"ok": False}


def _log_drill(child: str, kind: str, ok: bool):
    d = _load(child, "drills", {})
    day = time.strftime("%Y-%m-%d")
    r = d.setdefault(day, {}).setdefault(kind, {"ok": 0, "err": 0})
    r["ok" if ok else "err"] += 1
    for k in sorted(d)[:-90]:
        d.pop(k, None)
    _save(child, "drills", d)


# ================================================================ словарные слова (без ИИ)
# в скобках — буква, которую нужно запомнить; класс — с какого класса слово встречается
WORDS = {
    1: "в(о)рона в(о)робей к(о)рова с(о)бака м(а)шина м(о)локо р(е)бята п(е)нал к(а)рандаш т(е)традь д(е)вочка",
    2: "б(е)рёза м(е)дведь (о)гурец п(о)мидор к(а)пуста м(о)рковь (я)блоко яг(о)да г(о)род м(о)роз с(о)рока п(о)суда "
       "п(а)льто к(о)ньки л(о)пата м(а)газин р(а)бота т(о)пор уч(е)ник уч(и)тель х(о)рошо з(а)втра в(е)тер",
    3: "(а)втобус б(и)лет в(а)гон в(о)кзал г(а)зета д(о)рога к(а)ртофель к(а)рман к(о)стёр л(о)пата п(о)года "
       "п(о)ртфель р(а)стение с(о)лома тр(а)мвай ф(а)милия з(е)мляника к(а)стрюля п(е)сок р(е)бята с(а)поги "
       "т(а)релка ш(о)ссе (а)ккуратно ж(е)лать т(о)варищ",
    4: "(а)втомобиль б(и)блиотека б(о)гатство в(е)ртолёт г(о)ризонт д(и)ректор (и)нженер к(о)мандир л(и)тература "
       "м(е)тро п(а)ссажир п(а)мятник пр(о)фессия св(о)бодный т(е)рритория (э)кскурсия к(о)смонавт",
}


def drill_words(child: dict) -> dict:
    grade = int(re.sub(r"\D", "", str(child.get("grade") or "3")) or 3)
    pool = [w for g, s in WORDS.items() if g <= grade for w in s.split()]
    stats = _load(child["id"], "words", {})
    w = [1 + 3 * stats.get(x, 0) for x in pool]
    word = random.choices(pool, weights=w)[0]
    m = re.search(r"\((\w+)\)", word)
    letter = m.group(1)
    shown = word.replace(m.group(0), "_")
    full = word.replace("(", "").replace(")", "")
    variants = {"о": "оа", "а": "ао", "е": "еи", "и": "ие", "я": "яе", "э": "эе", "р": "рр", "в": "вф"}.get(letter, letter + "о")
    opts = sorted(set(variants))
    return {"kind": "words", "q": shown, "say": "Какую букву вставить?", "answer": letter, "full": full, "options": opts}


def words_answer(child: str, full: str, ok: bool):
    s = _load(child, "words", {})
    key = next((w for g in WORDS.values() for w in g.split() if w.replace("(", "").replace(")", "") == full), full)
    s[key] = max(0, s.get(key, 0) + (-1 if ok else 2))
    _save(child, "words", s)


# ================================================================ английский (без ИИ)
EN = ("cat кошка;dog собака;bird птица;fish рыба;frog лягушка;horse лошадь;cow корова;pig свинья;mouse мышь;lion лев;"
      "tiger тигр;monkey обезьяна;apple яблоко;banana банан;milk молоко;bread хлеб;water вода;juice сок;egg яйцо;"
      "red красный;blue синий;green зелёный;yellow жёлтый;black чёрный;white белый;one один;two два;three три;four четыре;"
      "five пять;six шесть;seven семь;eight восемь;nine девять;ten десять;mother мама;father папа;sister сестра;"
      "brother брат;friend друг;school школа;book книга;pen ручка;pencil карандаш;bag сумка;desk парта;window окно;"
      "door дверь;house дом;room комната;bed кровать;table стол;chair стул;sun солнце;rain дождь;snow снег;tree дерево;"
      "flower цветок;big большой;small маленький;happy весёлый;sad грустный;run бегать;jump прыгать;swim плавать;"
      "read читать;write писать;sing петь;dance танцевать;play играть;eat есть;sleep спать;head голова;hand рука;"
      "eye глаз;nose нос;mouth рот;winter зима;summer лето;spring весна;autumn осень;today сегодня;morning утро")
EN_PAIRS = [tuple(x.split(" ", 1)) for x in EN.split(";")]


def drill_english(child: dict, mode: str = "") -> dict:
    stats = _load(child["id"], "english", {})
    w = [1 + 3 * stats.get(en, 0) for en, _ in EN_PAIRS]
    en, ru = random.choices(EN_PAIRS, weights=w)[0]
    mode = mode or random.choice(["repeat", "translate"])
    if mode == "repeat":
        return {"kind": "english", "mode": mode, "q": en, "hint": ru, "say_en": en, "say": "Повтори за мной:", "answer": en}
    return {"kind": "english", "mode": mode, "q": ru, "hint": "", "say": f"Как по-английски «{ru}»?", "answer": en}


def english_stat(child: str, en: str, ok: bool):
    s = _load(child, "english", {})
    s[en] = max(0, s.get(en, 0) + (-1 if ok else 2))
    _save(child, "english", s)


# ================================================================ диктант

def _chunks(text: str) -> list:
    """Делим текст для диктовки: предложения → части по знакам препинания, не длиннее 5 слов."""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        parts = re.split(r"(?<=[,;:—])\s+", sent)
        for p in parts:
            ws = p.split()
            while len(ws) > 5:
                out.append(" ".join(ws[:4]))
                ws = ws[4:]
            if ws:
                out.append(" ".join(ws))
    return out


def new_dictation(child: dict, cfg: dict, usage, kind: str = "text", topic: str = "") -> dict:
    grade = child.get("grade") or "3"
    weak = [e["topic"] for e in mistakes(child["id"]) if "рус" in (e.get("subject") or "").lower()][:3]
    if kind == "words":
        prompt = (f"Составь словарный диктант для {grade} класса: 8 слов" + (f" на тему «{topic}»" if topic else "")
                  + (f", включи слова на правила, где ребёнок ошибался: {', '.join(weak)}" if weak else "")
                  + ". JSON: {\"title\":\"...\",\"text\":\"слово1, слово2, ...\"}")
    else:
        prompt = (f"Составь короткий диктант для {grade} класса русской школы (по программе, 3–5 простых предложений, "
                  f"{'25–35' if str(grade) in ('1', '2') else '40–60'} слов)" + (f" на тему «{topic}»" if topic else "")
                  + (f". Включи орфограммы, где ребёнок ошибался: {', '.join(weak)}" if weak else "")
                  + ". Только слова, которые ребёнок этого класса знает. JSON: {\"title\":\"название\",\"text\":\"текст\"}")
    txt, u = tutor.ds_chat([{"role": "user", "content": prompt}], _model(cfg), json_mode=True, max_tokens=700, temperature=0.7)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    text = str(d.get("text") or "").strip()
    did = time.strftime("%Y%m%d%H%M%S")
    chunks = [w.strip() for w in text.split(",")] if kind == "words" else _chunks(text)
    rec = {"id": did, "kind": kind, "title": d.get("title") or "Диктант", "text": text, "chunks": chunks, "t": time.time()}
    lst = _load(child["id"], "dictations", [])
    _save(child["id"], "dictations", (lst + [rec])[-60:])
    return {k: rec[k] for k in ("id", "kind", "title", "chunks")}      # сам текст на экран не отдаём


CHECK_DICT = """Ребёнок {grade} класса написал диктант. Сравни ОРИГИНАЛ и то, что он написал (переписано с фото дословно).
Найди орфографические и пунктуационные ошибки, пропущенные и лишние слова. Не считай ошибкой разницу в регистре
первой буквы, если не видно, и [?] (неразборчиво). Не исправляй за ребёнка: укажи МЕСТО и правило.
ОРИГИНАЛ:
{orig}
НАПИСАЛ:
{work}
JSON: {{"errors":[{{"sentence":номер предложения с 1,"written":"как написал","rule":"правило коротко (безударная гласная, парные согласные…)","hint":"подсказка, без правильного ответа"}}],
"say":"1–2 фразы вслух: сколько ошибок и похвала","grade_hint":"оценка как в школе: 5/4/3/2 (по числу ошибок)",
"mistakes":[{{"subject":"русский язык","topic":"тема правила","example":"слово"}}]}}"""


def check_dictation(child: dict, did: str, shot: dict, cfg: dict, usage) -> dict:
    rec = next((r for r in _load(child["id"], "dictations", []) if r["id"] == did), None)
    if not rec:
        return {"error": "диктант не найден"}
    work = shot.get("work") or ""
    if not work.strip():
        return {"error": "На снимке не видно написанного текста. Положи тетрадь под камеру и сними ещё раз."}
    txt, u = tutor.ds_chat([{"role": "user", "content": CHECK_DICT.format(grade=child.get("grade", "?"), orig=rec["text"], work=work)}],
                           _model(cfg), json_mode=True, max_tokens=1200, temperature=0.2)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    add_mistakes(child["id"], d.get("mistakes") or [])
    lst = _load(child["id"], "dictations", [])
    for r in lst:
        if r["id"] == did:
            r.update(checked=time.time(), errors=len(d.get("errors") or []), grade_hint=d.get("grade_hint"))
    _save(child["id"], "dictations", lst)
    d["original"] = rec["text"]          # показываем после проверки, по кнопке «Показать правильный текст»
    return d


# ================================================================ техника чтения

def reading_text(child: dict, cfg: dict, usage, page_text: str = "") -> dict:
    grade = child.get("grade") or "3"
    if page_text and len(page_text.split()) > 40:
        prompt = ("Из этой страницы учебника выбери связный отрывок для чтения вслух (60–120 слов), без номеров заданий "
                  f"и подписей. Не меняй слова.\n<<<\n{page_text[:3000]}\n>>>\n"
                  "Придумай 2 вопроса на понимание. JSON: {\"title\":\"...\",\"text\":\"...\",\"questions\":[\"...\",\"...\"]}")
    else:
        n = {"1": "40–60", "2": "60–80"}.get(str(grade), "90–120")
        prompt = (f"Напиши интересный текст для проверки техники чтения ученика {grade} класса ({n} слов), "
                  "простые знакомые слова, про природу, животных или приключения детей. И 2 вопроса на понимание. "
                  "JSON: {\"title\":\"...\",\"text\":\"...\",\"questions\":[\"...\",\"...\"]}")
    txt, u = tutor.ds_chat([{"role": "user", "content": prompt}], _model(cfg), json_mode=True, max_tokens=900, temperature=0.7)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    d["id"] = time.strftime("%Y%m%d%H%M%S")
    d["words"] = len(re.findall(r"\w+", d.get("text", "")))
    _save(child["id"], "reading_cur", d)
    return d


def reading_result(child: str, rid: str, heard: str, seconds: float) -> dict:
    cur = _load(child, "reading_cur", {})
    ref = re.findall(r"\w+", _norm(cur.get("text", "")))
    got = re.findall(r"\w+", _norm(heard))
    # выравнивание: идём по образцу, ищем каждое слово в ближайших 4 словах распознанного
    j, matched, miss, last = 0, 0, [], -1
    for i, w in enumerate(ref):
        found = False
        for k in range(j, min(j + 4, len(got))):
            if got[k] == w or (len(w) > 4 and got[k][:4] == w[:4]):
                matched += 1
                j = k + 1
                found = True
                last = i
                break
        if not found:
            miss.append((i, w))
    skipped = [w for i, w in miss if i < last]          # пропуски — только внутри прочитанного куска
    minutes = max(seconds, 1) / 60
    wpm = round(matched / minutes) if minutes else 0
    res = {"id": rid, "t": time.time(), "seconds": round(seconds), "words": len(ref), "matched": matched,
           "wpm": wpm, "accuracy": round(100 * matched / ((last + 1) or 1)), "skipped": skipped[:20],
           "finished": last >= len(ref) - 2,
           "questions": cur.get("questions") or [], "title": cur.get("title")}
    hist = _load(child, "reading", [])
    _save(child, "reading", (hist + [{k: res[k] for k in ("t", "seconds", "words", "matched", "wpm", "accuracy", "title")}])[-200:])
    return res


def reading_norm(grade: str) -> str:
    return {"1": "к концу 1 класса — 25–30 слов в минуту", "2": "к концу 2 класса — 55–60 слов в минуту",
            "3": "к концу 3 класса — 75–80 слов в минуту", "4": "к концу 4 класса — 90–100 слов в минуту"}.get(str(grade), "")


# ================================================================ пробная проверочная

def new_test(child: dict, cfg: dict, usage, subject: str, topic: str, page_text: str = "") -> dict:
    grade = child.get("grade") or "3"
    src = f"\nОпирайся на эту страницу учебника:\n<<<\n{page_text[:3000]}\n>>>" if page_text else ""
    prompt = (f"Составь пробную проверочную работу для ученика {grade} класса. Предмет: {subject or 'математика'}. "
              f"Тема: {topic or 'текущая тема по программе'}.{src}\n5–6 заданий от лёгкого к сложному, как в школьной "
              "проверочной (короткие, решаются в тетради). Ответы держи отдельно — их увидит только проверка. "
              "JSON: {\"title\":\"...\",\"tasks\":[{\"n\":1,\"text\":\"...\",\"answer\":\"...\"}]}")
    txt, u = tutor.ds_chat([{"role": "user", "content": prompt}], _model(cfg), json_mode=True, max_tokens=1500, temperature=0.5)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    tid = time.strftime("%Y%m%d%H%M%S")
    rec = {"id": tid, "subject": subject, "topic": topic, "title": d.get("title") or "Проверочная", "tasks": d.get("tasks") or [],
           "t": time.time()}
    lst = _load(child["id"], "tests", [])
    _save(child["id"], "tests", (lst + [rec])[-60:])
    return {"id": tid, "title": rec["title"], "tasks": [{"n": t.get("n"), "text": t.get("text")} for t in rec["tasks"]]}


CHECK_TEST = """Проверь пробную проверочную ученика {grade} класса. Задания и верные ответы:
{tasks}
Что ребёнок написал в тетради (дословно с фото):
{work}
Для каждого задания: верно / неверно / не сделано / не видно. Для неверных — где ошибка и подсказка, правильный ответ НЕ называй.
JSON: {{"results":[{{"n":1,"status":"верно|неверно|не сделано|не видно","hint":"..."}}],"score":"сколько верно из скольких",
"mark":"оценка 5/4/3/2","say":"1–2 фразы вслух","mistakes":[{{"subject":"...","topic":"...","example":"..."}}]}}"""


def check_test(child: dict, tid: str, shot: dict, cfg: dict, usage) -> dict:
    rec = next((r for r in _load(child["id"], "tests", []) if r["id"] == tid), None)
    if not rec:
        return {"error": "проверочная не найдена"}
    tasks = "\n".join(f"{t.get('n')}. {t.get('text')}  → ответ: {t.get('answer')}" for t in rec["tasks"])
    work = (shot.get("work") or "") + ("\n" + "\n".join(t.get("text", "") for t in shot.get("tasks") or []) if not shot.get("work") else "")
    txt, u = tutor.ds_chat([{"role": "user", "content": CHECK_TEST.format(grade=child.get("grade", "?"), tasks=tasks, work=work)}],
                           _model(cfg), json_mode=True, max_tokens=1400, temperature=0.2)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    add_mistakes(child["id"], d.get("mistakes") or [])
    lst = _load(child["id"], "tests", [])
    for r in lst:
        if r["id"] == tid:
            r.update(checked=time.time(), score=d.get("score"), mark=d.get("mark"))
    _save(child["id"], "tests", lst)
    return d


# ================================================================ сводка для родителя

def summary(child: str, days: int = 14) -> dict:
    since = time.time() - days * DAY
    reading = [r for r in _load(child, "reading", []) if r["t"] >= since]
    drills = _load(child, "drills", {})
    dsum = {}
    for day, kinds in drills.items():
        if time.mktime(time.strptime(day, "%Y-%m-%d")) >= since - DAY:
            for k, v in kinds.items():
                s = dsum.setdefault(k, {"ok": 0, "err": 0})
                s["ok"] += v["ok"]
                s["err"] += v["err"]
    f = _facts(child)
    hard = sorted(((k, v["err"]) for k, v in f.items() if v.get("err", 0) > 0), key=lambda x: -x[1])[:6]
    tests = [{k: r.get(k) for k in ("title", "score", "mark", "t")} for r in _load(child, "tests", []) if r.get("checked")][-5:]
    dicts = [{k: r.get(k) for k in ("title", "errors", "grade_hint", "t")} for r in _load(child, "dictations", []) if r.get("checked")][-5:]
    bl = _load(child, "blitz", {"best": {}, "hist": []})
    quizzes = [r for r in _load(child, "quizs", []) if r["t"] >= since][-10:]
    explains = [r for r in _load(child, "explains", []) if r["t"] >= since][-10:]
    return {"blitz": bl.get("best") or {}, "quizzes": quizzes, "explains": explains,
            "reading": reading, "drills": dsum, "hard_facts": [h[0].replace("x", "×") for h in hard],
            "mistakes": [{k: e.get(k) for k in ("topic", "subject", "count", "due", "done", "examples")} for e in mistakes(child)][:20],
            "tests": tests, "dictations": dicts}


# ================================================================ блиц, вечерняя викторина, «Объясни мне» (06.12.2026)

def blitz_done(child: str, kind: str, ok: int, total: int, seconds: float) -> dict:
    """Блиц на время (3–5 мин): сколько верных. Рекорд — по виду тренажёра и длительности."""
    kind = kind if kind in ("mult", "mental", "words") else "mult"
    mins = 5 if seconds >= 270 else 3
    d = _load(child, "blitz", {"best": {}, "hist": []})
    key = f"{kind}{mins}"
    best = int(d["best"].get(key) or 0)
    rec = ok > best
    if rec:
        d["best"][key] = ok
    d["hist"] = (d["hist"] + [{"t": time.time(), "kind": kind, "min": mins, "ok": ok, "total": total}])[-200:]
    _save(child, "blitz", d)
    return {"best": max(ok, best), "record": rec and best > 0, "first": best == 0, "min": mins}


def quiz_new(child: dict, cfg: dict, usage, material: str) -> dict:
    """Вечерняя викторина: 5 вопросов по тому, что ребёнок делал сегодня."""
    grade = child.get("grade") or "?"
    due = [e for e in mistakes(child["id"]) if e.get("due")][:3]
    extra = "; ".join(e["topic"] for e in due)
    prompt = (f"Ученик {grade} класса сегодня занимался. Вот что было на занятии (задания, разговор, проверки):\n<<<\n"
              f"{(material or '')[-6000:]}\n>>>\n"
              + (f"Темы, где он раньше ошибался: {extra}.\n" if extra else "")
              + "Составь вечернюю викторину из 5 коротких вопросов на устный ответ ПО ПРОЙДЕННОМУ СЕГОДНЯ (если сегодня "
                "занятий почти не было — по темам его класса и ошибок): от лёгкого к чуть сложнее, весело, без подвохов. "
                "У каждого — короткий верный ответ. JSON: {\"title\":\"тема\",\"questions\":[{\"q\":\"вопрос\",\"a\":\"ответ\"}]}")
    txt, u = tutor.ds_chat([{"role": "user", "content": prompt}], _model(cfg), json_mode=True, max_tokens=900, temperature=0.6)
    usage.add(_model(cfg), u, child["id"])
    d = tutor._json(txt)
    d["questions"] = [q for q in (d.get("questions") or []) if isinstance(q, dict) and q.get("q")][:5]
    d["id"] = time.strftime("%Y%m%d%H%M%S")
    _save(child["id"], "quiz_cur", d)
    return d


def practice_result(child: str, kind: str, topic: str, score: int, total: int, gaps: list) -> dict:
    """Итог викторины или «Объясни мне»: в историю; пробелы — в тетрадь ошибок."""
    kind = "quiz" if kind == "quiz" else "explain"
    rec = {"t": time.time(), "topic": str(topic or "")[:120], "score": int(score or 0), "total": int(total or 0),
           "gaps": [str(g)[:120] for g in (gaps or [])][:5]}
    _save(child, kind + "s", (_load(child, kind + "s", []) + [rec])[-200:])
    if rec["gaps"]:
        add_mistakes(child, [{"topic": g, "subject": "", "example": f"{'викторина' if kind == 'quiz' else 'объяснял тему'}: {rec['topic']}"}
                             for g in rec["gaps"]])
    return rec
