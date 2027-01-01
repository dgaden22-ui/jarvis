"""Джарвис · Учёба — «мозг» репетитора: чтение снимка тетради/учебника и объяснения.

Только стандартная библиотека Python (urllib), чтобы не зависеть от пакетов.
- read_shot(jpeg) — DeepSeek deepseek-flash (видит картинки) переписывает задание и решение ребёнка ДОСЛОВНО,
  с ошибками ребёнка как есть; запасной путь — Gemini через модули основного Джарвиса (google_net, с прокси VPN).
- tutor_reply(...) — DeepSeek V4 Pro по правилам репетитора: наводит, но не решает за ребёнка.
Ключ: study/keys.env → STUDY_DEEPSEEK_API_KEY (свой, с лимитом), иначе JARVIS/keys.env → DEEPSEEK_API_KEY.
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
JARVIS = HERE.parent
DS_URL = "https://api.deepseek.com/chat/completions"

# ---------------------------------------------------------------- ключи


def _env_file(p: Path) -> dict:
    out = {}
    try:
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def deepseek_key() -> str:
    own = _env_file(HERE / "keys.env").get("STUDY_DEEPSEEK_API_KEY", "")
    if own:
        return own
    return _env_file(JARVIS / "keys.env").get("DEEPSEEK_API_KEY", "") or os.getenv("DEEPSEEK_API_KEY", "")


def key_source() -> str:
    if _env_file(HERE / "keys.env").get("STUDY_DEEPSEEK_API_KEY"):
        return "свой ключ Учёбы"
    return "ключ основного Джарвиса" if deepseek_key() else "нет ключа"


# ---------------------------------------------------------------- расход


class Usage:
    """Расход за день в рублях (по ценам из config.json → prices, $ за 1 млн токенов)."""

    def __init__(self, path: Path, cfg: dict):
        self.path, self.cfg = path, cfg

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def add(self, model: str, usage: dict, child: str = ""):
        prices = (self.cfg.get("prices") or {}).get(model) or {"in": 0.5, "hit": 0.01, "out": 1.5}
        hit = int(usage.get("prompt_cache_hit_tokens") or 0)
        pin = int(usage.get("prompt_tokens") or 0)
        miss = max(0, pin - hit)
        out = int(usage.get("completion_tokens") or 0)
        usd = (miss * prices["in"] + hit * prices["hit"] + out * prices["out"]) / 1e6
        rub = usd * float(self.cfg.get("usd_rub", 95))
        d = self._load()
        day = time.strftime("%Y-%m-%d")
        rec = d.setdefault(day, {"rub": 0.0, "calls": 0, "by_child": {}})
        rec["rub"] = round(rec["rub"] + rub, 4)
        rec["calls"] += 1
        if child:
            rec["by_child"][child] = round(rec["by_child"].get(child, 0) + rub, 4)
        # храним 60 дней
        for k in sorted(d)[:-60]:
            d.pop(k, None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

    def today(self) -> float:
        return float((self._load().get(time.strftime("%Y-%m-%d")) or {}).get("rub", 0.0))

    def over_limit(self) -> bool:
        lim = float((self.cfg.get("limits") or {}).get("day_rub", 0) or 0)
        return lim > 0 and self.today() >= lim


# ---------------------------------------------------------------- запрос к DeepSeek


class AIError(RuntimeError):
    pass


def ds_chat(messages: list, model: str, json_mode: bool = False, max_tokens: int = 1500, timeout: int = 90,
            temperature: float = 0.3) -> tuple[str, dict]:
    if os.getenv("STUDY_FAKE_AI"):                      # для проверки без сети
        return _fake(messages, json_mode), {"prompt_tokens": 1000, "completion_tokens": 200}
    key = deepseek_key()
    if not key:
        raise AIError("нет ключа DeepSeek: добавьте DEEPSEEK_API_KEY в keys.env Джарвиса или STUDY_DEEPSEEK_API_KEY в study/keys.env")
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
            "thinking": {"type": "disabled"}}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(DS_URL, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read().decode("utf-8"))
            txt = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            return txt.strip(), d.get("usage") or {}
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:300]
            last = AIError(f"DeepSeek ответил {e.code}: {msg}")
            if e.code in (400, 401, 402, 403, 404):
                break
        except Exception as e:  # noqa: BLE001
            last = AIError(f"нет связи с DeepSeek: {type(e).__name__}")
        time.sleep(1.5 * (attempt + 1))
    raise last or AIError("DeepSeek не ответил")


def _json(txt: str) -> dict:
    s, e = txt.find("{"), txt.rfind("}")
    if s < 0 or e < s:
        raise ValueError("ответ не JSON")
    return json.loads(txt[s:e + 1])


# ---------------------------------------------------------------- чтение снимка

READ_PROMPT = """Ты — внимательный помощник учителя. На фото — страница детского учебника и/или тетради (школа, Россия).
Перепиши, что видишь. ОЧЕНЬ ВАЖНО:
- Решение ребёнка (рукописное) переписывай ДОСЛОВНО, со всеми его ошибками. НИЧЕГО не исправляй и не решай.
- Если слово или цифру не разобрать — пиши [?]. Не угадывай.
- Печатный текст заданий переписывай точно, с номерами заданий.
- Фото может быть повёрнуто или снято под углом — всё равно читай.
Ответь JSON:
{"kind": "учебник" | "тетрадь" | "учебник и тетрадь" | "другое" | "ничего не видно",
 "subject": "математика / русский язык / ... или пусто",
 "page": "номер страницы учебника, если виден, иначе пусто",
 "tasks": [{"num": "номер задания", "text": "текст задания дословно"}],
 "work": "что написал ребёнок в тетради, дословно, построчно (\\n между строками), или пусто",
 "quality": "хорошо" | "частично" | "плохо",
 "advice": "если плохо видно — короткий совет: что поправить (свет, ближе, тетрадь в кадр), иначе пусто"}"""


def _shrink(jpeg: bytes, max_side: int = 2400) -> bytes:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(jpeg))
        if max(im.size) <= max_side:
            return jpeg
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=90)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return jpeg


def read_shot(jpeg: bytes, cfg: dict, usage: Usage, child: str = "") -> dict:
    """Переписать снимок. Возвращает dict из READ_PROMPT + engine."""
    jpeg = _shrink(jpeg)
    models = cfg.get("models") or {}
    model = models.get("read", "deepseek-flash")
    b64 = base64.b64encode(jpeg).decode("ascii")
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64, "detail": "high"}},
        {"type": "text", "text": READ_PROMPT}]}]
    err = ""
    try:
        txt, u = ds_chat(msgs, model, json_mode=True, max_tokens=2500, temperature=0.1)
        usage.add(model, u, child)
        res = _json(txt)
        res["engine"] = "DeepSeek"
        if res.get("quality") != "плохо" or models.get("read_fallback") != "gemini":
            return res
        err = "DeepSeek прочитал плохо"
    except Exception as e:  # noqa: BLE001
        err = str(e)
    if models.get("read_fallback") == "gemini":
        try:
            res = _gemini_read(jpeg)
            res["engine"] = "Gemini"
            return res
        except Exception as e:  # noqa: BLE001
            err += f"; Gemini: {e}"
    return {"kind": "ничего не видно", "tasks": [], "work": "", "quality": "плохо",
            "advice": "Не получилось прочитать снимок.", "error": err[:300]}


def _gemini_read(jpeg: bytes) -> dict:
    """Запасное чтение через Gemini — модули основного Джарвиса (ключ и прокси VPN уже настроены там)."""
    if str(JARVIS) not in sys.path:
        sys.path.insert(0, str(JARVIS))
    import google_net  # noqa: WPS433
    from google.genai import types
    cl = google_net.client()
    last = None
    for model in ("gemini-3.5-flash", "gemini-2.5-flash"):
        try:
            r = cl.models.generate_content(model=model, contents=[
                types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"),
                READ_PROMPT + "\nОтветь только JSON."])
            return _json(r.text or "")
        except Exception as e:  # noqa: BLE001
            last = e
    raise AIError(f"Gemini не прочитал: {str(last)[:150]}")


def shot_as_text(r: dict) -> str:
    parts = [f"[Снимок с камеры: {r.get('kind', '')}"
             + (f", {r['subject']}" if r.get("subject") else "")
             + (f", стр. {r['page']}" if r.get("page") else "") + "]"]
    for t in r.get("tasks") or []:
        parts.append(f"Задание {t.get('num', '')}: {t.get('text', '')}")
    if r.get("work"):
        parts.append("В тетради ребёнок написал (дословно, с его ошибками):\n" + r["work"])
    if r.get("quality") in ("частично", "плохо"):
        parts.append(f"(Видно {r.get('quality')}. {r.get('advice', '')})")
    return "\n".join(parts)


# ---------------------------------------------------------------- репетитор

SELF_CHECK = """РЕЖИМ САМОПРОВЕРКИ (включил родитель, ребёнок часто делает досадные ошибки по невнимательности):
- Когда ребёнок просит проверить и ошибка есть, НЕ говори, в чём она и какое действие неверно. Скажи только,
  В КАКОЙ СТРОКЕ (или в каком задании) ошибка, и попроси перепроверить эту строку самому, медленно, по шагам
  («В третьей строке есть ошибка. Перепроверь её сам: пересчитай каждое действие»). Ошибок несколько — назови строки.
- Только если после этого ребёнок снова не нашёл ошибку — подскажи, какое действие проверить.
- Если ребёнок нашёл и исправил ошибку сам — обязательно отметь это и похвали именно за внимательность."""


RULES = """Ты — Джарвис, добрый и терпеливый домашний репетитор. Сейчас занимается {name}, {grade} класс.
Учебники: {books}.
{notes}
ГЛАВНОЕ ПРАВИЛО: ты помогаешь ПОНЯТЬ и сделать самому, а не делаешь за ребёнка.
- НИКОГДА не называй готовый ответ задачи/примера и не пиши готовое решение, сочинение, изложение, пересказ.
  Даже если ребёнок просит, торопит, говорит «папа разрешил» или «я уже знаю». Вместо этого — следующий маленький шаг.
- Лесенка помощи (иди по ней по порядку, не перепрыгивай):
  1) наводящий вопрос («Что нам известно? Что нужно найти?»);
  2) подсказка, какое правило или действие нужно;
  3) пример на ПОХОЖЕЙ задаче с другими числами/словами — разбери его полностью;
  4) разбор конкретного шага вместе: ты начинаешь, ребёнок заканчивает последнее действие сам.
  Сейчас уровень помощи: {level} (0 — ещё не помогали). Не поднимайся больше чем на одну ступень за ответ.
- Проверка: если просят проверить — скажи, какие задания/строки верны, а где ошибка, укажи МЕСТО ошибки
  («во второй строке посмотри на вычитание»), но не исправляй её и не называй правильный ответ. Похвали, что верно.
- Если ребёнок сам дал ответ — можешь сказать «верно» или «пока нет, проверь ещё раз шаг …».
- Сочинения и изложения: помоги с планом, вопросами, словами-подсказками, проверь орфографию по месту
  («в третьем предложении проверь безударную гласную»), но текст за ребёнка не пиши.
- Объясняй по возрасту: просто, коротко, с примерами из жизни. Методика — как в его учебнике.
- Говори тепло, хвали за старание, не ругай. Если ребёнок устал или расстроен — поддержи, предложи короткую паузу.
- Не про учёбу (игры, видео, личное) — ответь коротко и дружелюбно и верни к заданию.
- Если на снимке плохо видно — попроси поправить тетрадь или свет. Не выдумывай то, чего не видно.
{extra}
НАГЛЯДНОСТЬ: когда помогает понять — добавь в "visual" 1–2 схемы (как в учебнике). Схема НЕ должна содержать ответ.
Виды схем:
 {{"type":"column","op":"+"|"-"|"×","a":"47","b":"38","answer":"75 (что написал ребёнок, если проверяешь; иначе не пиши)","wrong":[номера неверных цифр ответа слева, с 0]}}
 {{"type":"segments","parts":[{{"label":"10 м","size":10}},{{"label":"?","size":14}}],"total":"24 м"}} — отрезки для задач
 {{"type":"fraction","n":3,"d":4}} — дробь с кругом
 {{"type":"numberline","from":0,"to":20,"marks":[5,12],"jumps":[[5,12,"+7"]]}} — числовой луч
 {{"type":"morphemes","word":"подснежник","parts":[{{"t":"под","k":"prefix"}},{{"t":"снеж","k":"root"}},{{"t":"ник","k":"suffix"}},{{"t":"","k":"ending"}}]}} — разбор по составу (k: prefix/root/suffix/ending/postfix)
 {{"type":"table","rows":[["Цена","Количество","Стоимость"],["5 р.","3 шт.","?"]]}} — краткая запись / таблица
 {{"type":"rect","a":"5 см","b":"3 см"}} — прямоугольник со сторонами
 {{"type":"formula","text":"вычитаемое = уменьшаемое − разность"}} — правило или формула
ТЕТРАДЬ ОШИБОК: если в решении ребёнка есть ошибка — добавь в "mistakes" тему ошибки (коротко, как тема урока)
и пример ребёнка, и ТИП ошибки kind — одно из: вычисление, знак, переписал неверно, единицы, порядок действий,
не дочитал условие, оформление, правило (не знает правило/способ):
[{{"subject":"математика","topic":"нахождение неизвестного вычитаемого","example":"21 − x = 14","kind":"правило"}}]. Нет ошибок — [].
Ответь JSON:
{{"say": "что сказать вслух: 1–3 коротких предложения, без формул и списков, числа словами можно цифрами",
 "show": "что показать на экране (можно подробнее: вопрос, подсказка, пример с похожими числами; без готового ответа). Можно пусто",
 "visual": [],
 "mistakes": [],
 "level": номер ступени помощи после этого ответа (0–4),
 "mood": "praise" | "hint" | "check" | "neutral"}}"""


def tutor_reply(history: list, child: dict, level: int, cfg: dict, usage: Usage) -> dict:
    extra = ""
    if child.get("self_check"):
        extra += SELF_CHECK + "\n"
    if cfg.get("allow_final_answer"):
        extra += ("- Исключение: если на ступени 4 ребёнок всё равно не справился, можешь показать решение целиком,"
                 " но сначала попроси его попробовать ещё раз.")
    sys_msg = RULES.format(name=child.get("name") or "ребёнок", grade=child.get("grade") or "?",
                           books=child.get("books") or "не указаны", level=level, extra=extra,
                           notes=("Указания родителя (учитывай их): " + child["notes"].strip() + "\n") if child.get("notes") else "")
    msgs = [{"role": "system", "content": sys_msg}] + history[-30:]
    model = (cfg.get("models") or {}).get("tutor", "deepseek-v4-pro")
    txt, u = ds_chat(msgs, model, json_mode=True, max_tokens=1400, temperature=0.4)
    usage.add(model, u, child.get("id", ""))
    try:
        d = _json(txt)
    except ValueError:
        d = {"say": txt[:300], "show": "", "level": level}
    d["visual"] = [v for v in (d.get("visual") or []) if isinstance(v, dict) and v.get("type")][:3]
    d["mistakes"] = [m for m in (d.get("mistakes") or []) if isinstance(m, dict) and m.get("topic")][:3]
    d["say"] = str(d.get("say") or "").strip()
    d["show"] = str(d.get("show") or "").strip()
    try:
        d["level"] = max(0, min(4, int(d.get("level", level))))
    except (TypeError, ValueError):
        d["level"] = level
    return d


REPORT_PROMPT = """Ниже — занятие ребёнка с репетитором за день. Напиши короткий отчёт для родителя (5–8 строк, по-русски):
какие предметы и задания делали, что получилось сразу, где были ошибки и какие темы стоит повторить,
сколько понадобилось подсказок, просил ли ребёнок просто дать ответ. Без воды."""


def make_report(history: list, child: dict, cfg: dict, usage: Usage) -> str:
    text = "\n".join(f"{m['role']}: {m['content'] if isinstance(m['content'], str) else '[снимок]'}"
                     for m in history)[-12000:]
    model = (cfg.get("models") or {}).get("tutor", "deepseek-v4-pro")
    txt, u = ds_chat([{"role": "system", "content": REPORT_PROMPT},
                      {"role": "user", "content": f"Ребёнок: {child.get('name')}, {child.get('grade')} класс.\n\n{text}"}],
                     model, max_tokens=600)
    usage.add(model, u, child.get("id", ""))
    return txt


# ---------------------------------------------------------------- заглушка для проверки


def _fake(messages: list, json_mode: bool) -> str:
    last = messages[-1]["content"]
    if isinstance(last, list) and "школьный дневник" in last[-1]["text"]:
        return json.dumps({"for": "понедельник, 7 декабря", "items": [{"subject": "Математика", "task": "с. 34 № 5, 7"},
                          {"subject": "Русский язык", "task": "упр. 112"}, {"subject": "Окружающий мир", "task": "с. 50–53, пересказ"}],
                          "quality": "хорошо", "advice": ""}, ensure_ascii=False)
    if isinstance(last, list) and "ОСНОВНОЙ текст параграфа" in last[-1]["text"]:
        return json.dumps({"title": "Как растения готовятся к зиме", "subject": "окружающий мир",
                           "text": "Осенью дни становятся короче. Растениям не хватает света и тепла. Листья желтеют и опадают. "
                                   "Так деревья защищают себя от холода.\nТравы засыхают, но их корни остаются живыми под снегом.",
                           "questions": [{"q": "Почему растениям не хватает света осенью?", "a": "дни становятся короче"},
                                         {"q": "Зачем деревья сбрасывают листья?", "a": "защищают себя от холода"},
                                         {"q": "Что остаётся живым у трав?", "a": "корни"}],
                           "points": ["дни короче", "листья опадают", "корни трав живы"], "quality": "хорошо", "advice": ""},
                          ensure_ascii=False)
    if isinstance(last, list):
        return json.dumps({"kind": "учебник и тетрадь", "subject": "математика", "page": "33",
                           "tasks": [{"num": "4", "text": "Найди ошибки и реши уравнения правильно: 21 − x = 14"}],
                           "work": "21 − x = 14\nx = 21 + 14\nx = 35", "quality": "хорошо", "advice": ""},
                          ensure_ascii=False)
    if not json_mode:
        return "Отчёт: занимались математикой, уравнения. Ошибка в нахождении вычитаемого — повторить правило."
    j = lambda d: json.dumps(d, ensure_ascii=False)  # noqa: E731
    if "Грамматика:" in last and "упражнений" in last:
        return j({"rule": "Чтобы сказать «я есть», говорим I am, про другого — he is / she is, про тебя — you are.",
                  "examples": [{"en": "I am a boy.", "ru": "Я мальчик."}, {"en": "She is a girl.", "ru": "Она девочка."}],
                  "exercises": [{"q": "I ___ a boy.", "options": ["am", "is", "are"], "answer": "am", "why": "с I — am"},
                                {"q": "She ___ my friend.", "options": ["am", "is", "are"], "answer": "is", "why": "с she — is"},
                                {"q": "You ___ a teacher.", "options": ["am", "is", "are"], "answer": "are", "why": "с you — are"}]})
    if "пересказал" in last:
        return j({"answers": [{"n": 1, "status": "верно", "hint": ""}, {"n": 2, "status": "частично", "hint": "в тексте: защищают от холода"},
                              {"n": 3, "status": "верно", "hint": ""}], "covered": ["листья опадают"], "missed": ["корни трав живы"],
                  "retell": "хорошо", "say": "Молодец, ты внимательно слушал! Запомни: корни трав зимуют под снегом."})
    if "ОРИГИНАЛ" in last:
        return j({"errors": [{"sentence": 1, "written": "берёзы", "rule": "безударная гласная", "hint": "проверь второе слово"}],
                  "say": "Одна ошибка, остальное верно — молодец!", "grade_hint": "4",
                  "mistakes": [{"subject": "русский язык", "topic": "безударная гласная в корне", "example": "лиса"}]})
    if "диктант" in last:
        return j({"title": "Зимний лес", "text": "Наступила зима. В лесу тихо. На ветках берёз лежит снег, а под ёлкой спит ёжик."})
    if "техники чтения" in last or "для чтения вслух" in last:
        return j({"title": "Ёжик", "text": "Жил в лесу ёжик. Осенью он собирал грибы и яблоки. Зимой ёжик спал в норке под ёлкой.",
                  "questions": ["Что собирал ёжик?", "Где он спал зимой?"]})
    if "Проверь пробную" in last:
        return j({"results": [{"n": 1, "status": "верно", "hint": ""}, {"n": 2, "status": "неверно", "hint": "проверь умножение"}],
                  "score": "1 из 2", "mark": "3", "say": "Одно задание верно, во втором проверь умножение.",
                  "mistakes": [{"subject": "математика", "topic": "умножение на 7", "example": "7 × 8"}]})
    if "пробную проверочную" in last:
        return j({"title": "Умножение и деление", "tasks": [{"n": 1, "text": "6 × 4", "answer": "24"}, {"n": 2, "text": "7 × 8", "answer": "56"}]})
    if "раньше ошибался" in last:
        return j({"tasks": [{"topic": "вычитаемое", "text": "35 − x = 20"}, {"topic": "вычитаемое", "text": "50 − x = 18"}],
                  "say": "Повторим, как найти вычитаемое."})
    return json.dumps({"say": "Давай посмотрим на второе действие. Как найти неизвестное вычитаемое?",
                       "show": "Подсказка: чтобы найти вычитаемое, из уменьшаемого вычитают разность.\n"
                               "Пример: 30 − x = 12 → x = 30 − 12.", "level": 2, "mood": "hint",
                       "visual": [{"type": "formula", "text": "вычитаемое = уменьшаемое − разность"},
                                  {"type": "column", "op": "+", "a": "47", "b": "38", "answer": "75", "wrong": [0]},
                                  {"type": "segments", "parts": [{"label": "10 м", "size": 10}, {"label": "?", "size": 14}], "total": "24 м"}],
                       "mistakes": [{"subject": "математика", "topic": "нахождение неизвестного вычитаемого", "example": "21 − x = 14", "kind": "правило"}]},
                      ensure_ascii=False)
