"""Джарвис · Учёба — учим стих наизусть (07.12.2026).

Стих: снимок страницы камерой (ИИ переписывает стих по строкам) или текст, вписанный вручную. Четыре шага на планшете:
1) читаем целиком; 2) каждое третье слово спрятано; 3) спрятана вторая половина каждой строки; 4) наизусть — на экране
ничего, Джарвис подсказывает только начало строки, если ребёнок застрял. Сверка речи со стихом — на планшете
(распознавание Android), сюда приходят итоги шага. Хранится в data/practice/<ребёнок>/poems.json.
"""
from __future__ import annotations

import base64
import re
import time

import extras
import practice
import tutor

STAGES = ["Читаем целиком", "Без каждого третьего слова", "Половина строки", "Наизусть"]
PASS = 85                    # процент слов, чтобы открыть следующий шаг

POEM_READ = """На фото — страница учебника или книги со стихотворением. Перепиши СТИХОТВОРЕНИЕ ДОСЛОВНО, строка за строкой,
как напечатано (знаки препинания сохрани, ударения не ставь), без номеров заданий, вопросов и подписей.
Если на странице несколько стихов — возьми тот, что крупнее или целиком виден. Если стиха нет — пустые lines.
JSON: {"title":"название","author":"автор или пусто","lines":["строка 1","строка 2", "..."],
"quality":"хорошо"|"частично"|"плохо","advice":"если плохо видно — что поправить"}"""


def _all(cid: str) -> list:
    return practice._load(cid, "poems", [])


def _put(cid: str, items: list):
    practice._save(cid, "poems", items[-40:])


def _clean_lines(lines) -> list:
    out = []
    for ln in lines or []:
        ln = re.sub(r"\s+", " ", str(ln or "")).strip()
        if ln:
            out.append(ln[:200])
    return out[:80]


def add(cid: str, title: str, text: str, author: str = "") -> dict:
    lines = _clean_lines(text.split("\n"))
    if len(lines) < 2:
        return {"error": "Нужен текст стиха — хотя бы две строки (каждая строка с новой строки)."}
    p = {"id": time.strftime("%Y%m%d%H%M%S"), "title": (title or lines[0])[:80], "author": author[:60], "lines": lines,
         "stage": 0, "best": {}, "added": time.strftime("%d.%m.%Y"), "used": time.time()}
    items = _all(cid)
    items.append(p)
    _put(cid, items)
    return p


def from_photo(child: dict, jpeg: bytes, cfg: dict, usage) -> dict:
    jpeg = tutor._shrink(jpeg)
    model = (cfg.get("models") or {}).get("read", "deepseek-flash")
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode(), "detail": "high"}},
        {"type": "text", "text": POEM_READ}]}]
    try:
        txt, u = tutor.ds_chat(msgs, model, json_mode=True, max_tokens=2000, temperature=0.1)
        usage.add(model, u, child["id"])
        d = tutor._json(txt)
    except Exception as e:  # noqa: BLE001
        if (cfg.get("models") or {}).get("read_fallback") != "gemini":
            raise
        d = extras._gemini_json(jpeg, POEM_READ, e)
    lines = _clean_lines(d.get("lines"))
    if len(lines) < 2:
        return {"error": d.get("advice") or "Не вижу стиха. Положи книгу ровнее, чтобы стих был виден целиком."}
    return add(child["id"], str(d.get("title") or ""), "\n".join(lines), str(d.get("author") or ""))


def get(cid: str, pid: str) -> dict | None:
    return next((p for p in _all(cid) if p["id"] == pid), None)


def listing(cid: str) -> list:
    return [{k: p.get(k) for k in ("id", "title", "author", "stage", "best", "added")} | {"n": len(p["lines"])}
            for p in sorted(_all(cid), key=lambda x: -x.get("used", 0))]


def result(cid: str, pid: str, stage: int, percent: int, missed: list, hinted: int) -> dict:
    items = _all(cid)
    p = next((x for x in items if x["id"] == pid), None)
    if not p:
        return {"error": "нет такого стиха"}
    stage = max(0, min(3, int(stage)))
    best = p.setdefault("best", {})
    best[str(stage)] = max(int(best.get(str(stage)) or 0), int(percent))
    passed = percent >= PASS and (stage < 3 or hinted <= max(1, len(p["lines"]) // 4))
    if passed and p.get("stage", 0) <= stage:
        p["stage"] = min(3, stage + 1) if stage < 3 else 3
        if stage == 3:
            p["learned"] = time.strftime("%d.%m.%Y")
    p["used"] = time.time()
    p.setdefault("log", []).append({"t": time.time(), "stage": stage, "pct": percent, "missed": missed[:10], "hinted": hinted})
    p["log"] = p["log"][-30:]
    _put(cid, items)
    return {"passed": passed, "stage": p["stage"], "learned": bool(p.get("learned")) and stage == 3 and passed}


def delete(cid: str, pid: str):
    _put(cid, [p for p in _all(cid) if p["id"] != pid])


def current_text(cid: str) -> str:
    """Стих, который учили последние 3 часа, — для отзыва после «Слушаю чтение»."""
    items = sorted(_all(cid), key=lambda x: -x.get("used", 0))
    if items and time.time() - items[0].get("used", 0) < 3 * 3600:
        return items[0]["title"] + "\n" + "\n".join(items[0]["lines"])
    return ""


def touch(cid: str, pid: str):
    items = _all(cid)
    for p in items:
        if p["id"] == pid:
            p["used"] = time.time()
    _put(cid, items)
