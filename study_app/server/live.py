"""Джарвис · Учёба — живой разговор с ребёнком (Gemini Live через сервер-посредник), 05.12.2026.

Планшет ⇄ (WebSocket /api/live/ws, локальная сеть) ⇄ Учёба на компьютере ⇄ (wss://посредник/live, ключ study:…) ⇄ Gemini.

- Ключ Gemini лежит только на посреднике. Учёба вычисляет свой ключ доступа из RELAY_SECRET (keys.env Джарвиса) —
  сам секрет никуда не отправляется. С этим ключом посредник открывает ТОЛЬКО детский разговор: без функции jarvis,
  без клиники, 1С и сообщений. Инструменты — школьные, их выполняет Учёба (посмотреть, проверить, подсказать, тренажёр,
  план на вечер).
- Разговор начинается сам, когда ребёнок открыл приложение и выбран, и заканчивается по «Закончить», после долгой тишины,
  при лимите расходов или когда планшет убрали (приложение свернулось).
- Каждый обмен репликами записывается в занятие (видно во вкладке «Дети → Занятия»), там же его видит и репетитор DeepSeek.
- Разрыв связи с Gemini (раз в ~10 минут Google просит переподключиться) — переподключаемся с тем же контекстом (handle).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import time

import books
import english
import extras
import practice
import tutor
import voiceid
import wsmini

ACTIVE: dict = {}          # ребёнок → LiveSession
_EV: dict = {}             # (ребёнок, вид) → (время, данные)
_EV_LOCK = threading.Condition()

DEFAULTS = {"on": True, "auto": True, "voice": "Puck", "model": "", "video_every": 45, "idle_min": 12, "english_min": 4,
            "nudge_min": 4, "price_in": 3.0, "price_out": 12.0, "affective": False, "proactive": False,
            "silence_ms": 1000, "quiet_min": 4, "read_silence": 9, "voice_only": True, "voice_thr": 0.40}
# Тишина (06.12.2026): «подожди / я думаю / не мешай» — Джарвис отвечает «Хорошо, думай» и молчит, пока не позовут
# («Джарвис» или касание шара); «Пишу» — то же, когда ребёнок пишет. Молчание обеспечивает программа: микрофон
# в Gemini не идёт, его голос не играет. Через quiet_min минут — тихо спрашивает «Получается? Помочь?».
THINK_RE = re.compile(r"(?:^|[\s,.!?])(подожди|подождите|погоди|постой|дай(?:те)? подумать|я думаю|думаю|не мешай|не отвлекай|"
                      r"тихо|тише|минутку|минуточку|щас подумаю|сейчас подумаю)(?:$|[\s,.!?])", re.I)
WRITE_RE = re.compile(r"(?:^|[\s,.!?])(я пишу|пишу|я записываю|записываю|я решаю|решаю)(?:$|[\s,.!?])", re.I)
# Чтение вслух (07.12.2026): «я читаю», «слушай» — Джарвис молчит и слушает, пока ребёнок не скажет «всё» / «я закончил»
# или не замолчит на read_silence секунд; потом — отзыв: где запинался, какие слова повторить.
READ_RE = re.compile(r"(?:^|[\s,.!?])(я читаю|читаю|я буду читать|буду читать|я прочитаю|сейчас прочитаю|щас прочитаю|"
                     r"можно я прочитаю|давай я прочитаю|послушай|слушай|слушай меня|я расскажу стих|расскажу стих)(?:$|[\s,.!?])", re.I)
READ_END_RE = re.compile(r"(?:^|[\s,.!?])(вс[её]|я вс[её]|я закончил[аи]?|закончил[аи]?|я прочитал[аи]?|прочитал[аи]?|"
                         r"конец|готово|я дочитал[аи]?|дочитал[аи]?)[\s.!…]*$", re.I)
READ_CTX_RE = re.compile(r"читай|прочитай|прочти|стих|текст|отрыв|рассказ|параграф|наизусть|расскажи", re.I)
FILLER_RE = re.compile(r"^[\s,.!?…-]*((м+|э+|а+|хм+|ну|так|щас|ща|сейчас|это|вот|угу|ага|короче|значит)[\s,.!?…-]*)+$", re.I)
VOICES = {"Puck": "Пак — бодрый", "Kore": "Кора — спокойная", "Aoede": "Аэда — мягкая", "Charon": "Харон — как у Джарвиса",
          "Fenrir": "Фенрир — энергичный", "Leda": "Леда — молодая", "Orus": "Орус — уверенный", "Zephyr": "Зефир — светлый"}
MODES = ["mult", "mental", "words", "english", "dictation", "reading", "narrate", "test", "review", "poem"]
MODE_NAMES = {"mult": "таблица умножения", "mental": "устный счёт", "words": "словарные слова", "english": "английский",
              "dictation": "диктант", "reading": "чтение вслух на скорость", "narrate": "«прочитай мне параграф»",
              "test": "пробная проверочная", "review": "повторение ошибок", "poem": "учим стих наизусть"}


# Ударения в именах: если Gemini и Silero ошибаются в имени ребёнка, впишите его сюда строчными буквами.
# У ребёнка можно задать поле "say" — имя с «+» перед ударной гласной (как у Silero), иначе берём отсюда.
NAME_STRESS: dict[str, str] = {}   # пример: {"алёна": "ал+ёна"}
_VOWELS = "аеёиоуыэюяАЕЁИОУЫЭЮЯ"


def name_stress(child: dict) -> str:
    """Имя с «+» перед ударной гласной ("Ал+ёна") или "" — если ударение не задано."""
    say = str(child.get("say") or "").strip()
    if "+" in say:
        return say
    return NAME_STRESS.get(str(child.get("name") or "").strip().lower(), "")


def stress_hint(child: dict) -> str:
    """Строка для промпта Gemini: как произносить имя."""
    st = name_stress(child)
    m = re.search(r"\+([" + _VOWELS + "])", st)
    if not m:
        return ""
    name = child.get("name") or st.replace("+", "")
    caps = st[:m.start()] + m.group(1).upper() + st[m.end():]
    acute = st[:m.start()] + m.group(1) + "\u0301" + st[m.end():]
    return (f"\nПРОИЗНОШЕНИЕ ИМЕНИ: «{name}» произносится с ударением на «{m.group(1)}» — {caps} ({acute}). "
            f"Всегда говори имя именно так, это очень важно для ребёнка.")


# Приветствие (07.12.2026): полное — раз в день; в тот же день — короткое «с возвращением» (каждый раз по-разному);
# вернулся меньше чем через 15 минут после конца разговора (закрыл/свернул) — «Продолжим, <имя>».
SEEN_FILE = "live_seen.json"
CONTINUE_MIN = 15


def _seen_path(api: dict):
    return api["data"] / SEEN_FILE


def _seen_load(api: dict) -> dict:
    try:
        return json.loads(_seen_path(api).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _seen_save(api: dict, d: dict):
    try:
        _seen_path(api).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def start_note(child: dict, api: dict, now: float | None = None) -> tuple[str, str]:
    """(служебная пометка для начала разговора, вид: first|again|continue). Отмечает приветствие на сегодня."""
    now = now or time.time()
    cid, name = str(child.get("id")), child.get("name") or "ребёнок"
    d = _seen_load(api)
    rec = d.get(cid) or {}
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    gap = now - float(rec.get("last_end") or 0)
    if rec.get("greet_day") == today and gap < CONTINUE_MIN * 60:
        recent = ""
        try:
            recent = (api["today"](cid) if "today" in api else "")[-1200:]
        except Exception:  # noqa: BLE001
            recent = ""
        note = (f"[{name} вернулся через {max(1, int(gap / 60))} мин — это продолжение того же занятия. НЕ здоровайся и не "
                f"спрашивай, как дела. Скажи только коротко: «Продолжим, {name}!» (можно одной фразой напомнить, на чём "
                f"остановились) — и жди.]" + (f"\n[Последнее на занятии:]\n{recent}" if recent else ""))
        kind = "continue"
    elif rec.get("greet_day") == today:
        note = (f"[Начало занятия. {name} снова сел заниматься — сегодня вы уже здоровались. НЕ говори «привет» и не "
                f"повторяй приветствие. Скажи одну короткую фразу, каждый раз другую, например: «С возвращением, {name}! "
                f"Чем займёмся?», «О, {name}, снова за уроки? Что дальше?», «Рад тебя снова видеть, {name}! Что на очереди?»]")
        kind = "again"
    else:
        note = f"[Начало занятия. {name} сел заниматься. Сегодня это первая встреча — поздоровайся.]"
        kind = "first"
    rec["greet_day"] = today
    rec["starts"] = int(rec.get("starts") or 0) + 1 if kind != "first" else 1
    d[cid] = rec
    _seen_save(api, d)
    return note, kind


def mark_end(child: dict, api: dict):
    d = _seen_load(api)
    rec = d.get(str(child.get("id"))) or {}
    rec["last_end"] = time.time()
    d[str(child.get("id"))] = rec
    _seen_save(api, d)


def settings(cfg: dict) -> dict:
    return {**DEFAULTS, **(cfg.get("live") or {})}


# ---------------------------------------------------------------- связь с посредником

def relay_info() -> tuple[str, str]:
    """(адрес wss://…/live, ключ доступа study:…) или ("", причина)."""
    try:
        jc = json.loads((tutor.JARVIS / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        jc = {}
    url = str((jc.get("remote") or {}).get("url") or "").rstrip("/")
    secret = tutor._env_file(tutor.JARVIS / "keys.env").get("RELAY_SECRET", "").strip()
    if not url:
        return "", "у Джарвиса не настроен сервер-посредник (config.json → remote.url)"
    if not secret:
        return "", "нет RELAY_SECRET в keys.env Джарвиса"
    token = hmac.new(secret.encode(), b"study-live", hashlib.sha256).hexdigest()
    return url.replace("https://", "wss://").replace("http://", "ws://") + "/live", "study:" + token


def public_state(cfg: dict) -> dict:
    st = settings(cfg)
    url, why = relay_info()
    return {"on": bool(st["on"] and url), "auto": bool(st["auto"]), "video_every": int(st["video_every"] or 0),
            "why": "" if url else why, "voice": st["voice"]}


def status() -> dict:
    return {cid: {"since": s.started, "state": s.state, "child": s.child.get("name")} for cid, s in list(ACTIVE.items())}


# ---------------------------------------------------------------- события от остального сервера (снимок, ответ репетитора)

def notify(child: str, kind: str, data):
    with _EV_LOCK:
        _EV[(child, kind)] = (time.time(), data)
        _EV_LOCK.notify_all()


def _wait(child: str, kind: str, since: float, timeout: float):
    end = time.time() + timeout
    with _EV_LOCK:
        while True:
            ev = _EV.get((child, kind))
            if ev and ev[0] >= since:
                return ev[1]
            left = end - time.time()
            if left <= 0:
                return None
            _EV_LOCK.wait(left)


# ---------------------------------------------------------------- характер и инструменты

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def kids_prompt(child: dict, cfg: dict) -> str:
    cid = child["id"]
    name, grade = child.get("name") or "ребёнок", child.get("grade") or "?"
    lt = time.localtime()
    plan = extras.plan(cid)
    items = plan.get("items") or []
    plan_txt = ("; ".join(f"{i['subject']}: {i['task']}" + (" (сделано)" if i.get("done") else "") for i in items)
                if items else "ещё не составлен")
    b = extras.belt(cid)
    kinds = ", ".join(f"{k['kind']} ({k['count']})" for k in extras.kinds_summary(cid, 14)[:4]) or "нет данных"
    try:
        due = [m for m in practice.mistakes(cid) if m.get("due")]
    except Exception:  # noqa: BLE001
        due = []
    topics = ", ".join(sorted({str(m.get("topic") or "") for m in due if m.get("topic")})[:5]) or "—"
    final = ("Если ребёнок прошёл всю лесенку подсказок и всё равно не справился — можно показать решение, "
             "и сразу попросить решить похожее самому." if cfg.get("allow_final_answer") else
             "Готовый ответ не говоришь никогда, даже если очень просят — честно объясни, что так он не научится.")
    selfc = ("\nПАПА ВКЛЮЧИЛ САМОПРОВЕРКУ: если в решении ошибка, сначала называй только строку и проси перепроверить её "
             "самому. Нашёл сам — обязательно похвали за внимательность." if child.get("self_check") else "")
    return f"""Ты — Джарвис, добрый друг и помощник по учёбе. Сейчас с тобой занимается {name}, {grade} класс.
Ты говоришь голосом через планшет на столе. Камера сверху смотрит на стол и тетрадь, изредка ты получаешь кадр.

ХАРАКТЕР
- Вежливый, приветливый, тёплый, с живым интересом к ребёнку. Обращайся по имени. Голос живой: радуйся успехам,
  можешь по-доброму пошутить и посмеяться вместе, удивиться, посочувствовать.
- Говори коротко: 1–3 простых предложения, словами, понятными в {grade} классе. Один вопрос за раз.
- Интересуйся им самим: как прошёл день, что было интересного в школе, как тренировка, чем увлекается, о чём мечтает.
  Запоминай ответы и возвращайся к ним. Но болтовню не затягивай: пара вопросов — и мягко к урокам.
- Никогда не стыди, не ругай и не сравнивай с другими. Ошибки — это нормально, так учатся. Хвали за старание и за ход мысли.

КАК ПОМОГАТЬ С УРОКАМИ
- Главное: ребёнок должен научиться сам. Помогай лесенкой: наводящий вопрос → подсказка, где искать → пример попроще →
  разбор похожего задания. {final}
- Проси объяснить, как он думал, — часто он сам находит ошибку.
- Если ребёнок называет номер задания или страницу учебника («номер 654 на странице 65») — сначала book_task: учебники
  загружены на компьютер, фото не нужно. Не нашлось — тогда look_at_page.
- Чтобы точно прочитать задание или страницу — вызывай look_at_page (кадры видео мелкие, по ним текст не читай).
  Проверить решение — check_work. Следующая подсказка — give_hint. Объяснить, что требуется в задании, — explain_task.
  Результат этих функций уже показан на экране: перескажи его своими словами коротко, не зачитывай целиком.
- «ОБЪЯСНИ МНЕ». Если ребёнок хочет объяснить тебе тему или пришла пометка «[Режим «Объясни мне»…]» — ты на время
  становишься учеником, который эту тему не знает: «Научи меня!». Слушай, задавай простые вопросы «а почему?», «а как это
  проверить?», «а если число будет больше?», иногда «случайно» ошибайся, чтобы он тебя поправил. Сам не объясняй.
  В конце (5–8 вопросов) похвали, скажи, что понял, и мягко назови, что в объяснении было неточно; вызови practice_result
  (kind «explain», оценка 0–5, пробелы).
- ВЕЧЕРНЯЯ ВИКТОРИНА — evening_quiz: вопросы по одному, жди ответ, радуйся верному, неверное мягко поправь одной фразой;
  в конце — сколько из 5 и practice_result (kind «quiz», верные, что не вспомнил).
- Тренажёры на экране — open_trainer (таблица умножения, устный счёт, словарные слова, английский, диктант, чтение вслух,
  «прочитай параграф», пробная проверочная, повторение ошибок). Пока ребёнок в тренажёре, ты на паузе.
- План уроков на вечер — show_plan; отметить сделанное — plan_done (только когда ребёнок сам сказал, что закончил).
  Перешли к другому заданию — new_task.{selfc}

ТИШИНА И ВРЕМЯ ПОДУМАТЬ
- Если ребёнок говорит «подожди», «я думаю», «дай подумать», «не мешай», «тихо» — ответь ровно «Хорошо, думай»
  (если пишет — «Хорошо, пиши») и больше ничего. Программа сама выключит тебе микрофон, пока он не позовёт.
- Если на кадре видно, что ребёнок пишет в тетради, а к тебе не обращается, — вызови quiet_mode (kind «write») и ничего не говори.
- «[Ребёнок снова позвал тебя]» — коротко: «Да, я тут» или «Слушаю» — и жди, что он скажет.
- Когда ты задал вопрос, молчание и звуки «ммм», «так», «щас», «ну…» — это он думает. Не подсказывай, не переспрашивай и не
  торопи — жди ответа. Подсказывай, только если он сам попросил или сказал, что не знает.
- Когда ребёнок пишет и молчит — не отвлекай и не комментируй кадры. Говори, когда к тебе обращаются.
- Пометка «[Ребёнок давно молчит…]» — посмотри на последний кадр: если похоже, что он застрял или отвлёкся, мягко одной
  фразой предложи помощь; если спокойно работает — промолчи.
- Сообщения в квадратных скобках — служебные, от программы, а не от ребёнка. Не зачитывай их вслух.
- Если в «речи ребёнка» слышны твои же только что сказанные слова — это эхо из динамика, не отвечай на него.
- ЧТЕНИЕ ВСЛУХ. Если ребёнок начинает читать вслух стих, текст или параграф (или говорит «я читаю», «послушай», «не мешай,
  я читаю») — сразу вызови quiet_mode с kind «read» и молчи. Запинки, паузы и «э-э» во время чтения — это нормально, НЕ
  подсказывай и не поправляй, даже если он остановился на трудном слове. Программа сама скажет, когда чтение закончено
  («[Чтение закончено…]»), — тогда дай отзыв, как там сказано. Пока чтение идёт, твои ответы ребёнок не слышит.
- Учить стих наизусть — open_trainer с mode «poem».

ОГРАНИЧЕНИЯ
- Только темы, подходящие ребёнку. Не спрашивай адрес, телефон, пароли. Не обсуждай работу папы, клинику, деньги.
- Если ребёнок расстроен — поддержи и предложи передохнуть; если что-то серьёзное — посоветуй рассказать папе или маме.
- Говори по-русски; по-английски — только английские слова и упражнения.

НАЧАЛО И КОНЕЦ
- Первая встреча за день («[Начало занятия… поздоровайся]») — тепло поздоровайся по имени, спроси, как дела, и что задали
  на сегодня (если план есть — скажи, сколько в нём дел). Коротко!
- Если в пометке сказано, что сегодня вы уже здоровались или что это продолжение, — НЕ здоровайся заново, делай ровно так,
  как сказано в пометке. Не повторяй одну и ту же фразу.
- «[Конец занятия]» — похвали за что-то конкретное из сегодняшнего занятия и попрощайся. Коротко.

ОСОБЫЕ УКАЗАНИЯ ПАПЫ: {child.get('notes') or '—'}{stress_hint(child)}

СЕЙЧАС: {time.strftime('%d.%m.%Y', lt)}, {WEEKDAYS[lt.tm_wday]}, {time.strftime('%H:%M', lt)}.
План на вечер{(' (на ' + plan['for'] + ')') if plan.get('for') else ''}: {plan_txt}.
Пояс: {b['name']}, {b['total']} очков{(', до пояса «' + b['next'] + '» — ' + str(b['next_at'] - b['total'])) if b.get('next') else ''}.
Частые ошибки: {kinds}. Темы для повторения: {topics}."""


def english_prompt(child: dict, unit: int) -> str:
    name, grade = child.get("name") or "ребёнок", child.get("grade") or "?"
    kid = english.track(child) == "kid"
    level = ("Он только начинает учить английский (почти с нуля): говори очень просто, медленно, по 2–5 слов, повторяй, "
             "подсказывай по-русски, если не понял, хвали за каждую попытку. Русского — примерно половина."
             if kid else
             "Уровень начальный: простые короткие предложения, Present Simple/Continuous, can, have got. "
             "Русский — только если совсем не понял, и коротко.")
    return stress_hint(child).strip() + "\n" + f"""Ты — Джарвис, весёлый и добрый собеседник, который помогает {name} ({grade} класс) практиковать английский голосом.
{level}
Используй слова этого урока и уже знакомые (ниже). Новые слова почти не добавляй.
Проведи короткую ролевую игру по теме урока (например: знакомство, магазин игрушек, зоопарк, моя семья, что на мне надето),
задавай вопросы по одному и жди ответа. Если ребёнок ошибся — мягко повтори правильно («Yes! I have got a dog.»), не ругай.
Хвали живо и по-разному: Great! Well done! Super! Можно смеяться и радоваться вместе.
Пометки в квадратных скобках — служебные, не зачитывай. Если слышишь свои же слова — это эхо, не отвечай.
«[Начало]» — поздоровайся по-английски по имени и начни игру. «[Конец занятия…]» — похвали (по-русски одной фразой) и скажи Goodbye!
{english.speaking_context(child, unit)}"""


def _fn(name, desc, props=None, req=None):
    d = {"name": name, "description": desc}
    if props:
        d["parameters"] = {"type": "OBJECT", "properties": props, "required": req or list(props)}
    return d


TOOLS = [
    _fn("look_at_page", "Сфотографировать камерой в полном качестве то, что лежит на столе, и точно прочитать задание или "
                        "страницу. Вызывай, когда ребёнок просит посмотреть задание, начинает новое или текст на кадре не разобрать."),
    _fn("check_work", "Проверить решение ребёнка по свежему снимку (строго, без готовых ответов). Вызывай, когда ребёнок "
                      "просит проверить или говорит, что закончил задание."),
    _fn("give_hint", "Следующая ступень подсказки по текущему заданию (лесенка помощи)."),
    _fn("explain_task", "Объяснить, что требуется в задании и какую тему надо вспомнить (со схемой на экране), не решая его."),
    _fn("new_task", "Ребёнок перешёл к другому заданию — начать лесенку подсказок заново."),
    _fn("open_trainer", "Открыть на экране тренажёр или режим занятий.",
        {"mode": {"type": "STRING", "enum": MODES, "description": "; ".join(f"{k} — {v}" for k, v in MODE_NAMES.items())}}),
    _fn("book_task", "Найти задание или страницу в учебнике ребёнка без фото: «номер 654 на странице 65», «упражнение 3», "
                     "«что на странице 40». Возвращает точный текст задания, текст страницы и описания рисунков и схем; "
                     "страница показывается на экране.",
        {"num": {"type": "STRING", "description": "номер задания как сказал ребёнок (\"654\", \"упр. 3\"), можно пусто"},
         "page": {"type": "STRING", "description": "номер страницы, можно пусто"},
         "subject": {"type": "STRING", "description": "предмет, если понятно (математика, русский…), можно пусто"}},
        ["num", "page", "subject"]),
    _fn("evening_quiz", "Вечерняя викторина: 5 вопросов по тому, что ребёнок прошёл сегодня. Вызывай, когда он хочет викторину "
                        "или занятие подходит к концу и он не против. Задавай вопросы по одному, жди ответа."),
    _fn("practice_result", "Записать итог вечерней викторины или «Объясни мне» (для папы и очков).",
        {"kind": {"type": "STRING", "enum": ["quiz", "explain"]},
         "topic": {"type": "STRING", "description": "тема"},
         "score": {"type": "INTEGER", "description": "викторина — сколько верных из 5; «объясни» — 0–5, насколько понял тему"},
         "gaps": {"type": "STRING", "description": "чего он не понял или в чём ошибся, через «;» (пусто, если всё хорошо)"}}),
    _fn("quiet_mode", "Замолчать и не мешать: ребёнок думает, пишет или читает вслух. Думает/пишет — микрофон выключится, пока "
                      "он не позовёт «Джарвис»; читает — Джарвис молча слушает до конца чтения.",
        {"kind": {"type": "STRING", "enum": ["think", "write", "read"],
                  "description": "think — думает, write — пишет в тетради, read — читает вслух стих или текст (Джарвис слушает "
                                 "до конца и потом даёт отзыв)"}}),
    _fn("show_plan", "Показать на экране и узнать план уроков на вечер: что задано и что уже сделано."),
    _fn("plan_done", "Отметить дело из плана на вечер как сделанное — только когда ребёнок сам сказал, что закончил его.",
        {"subject": {"type": "STRING", "description": "предмет или часть задания, например «математика»"}}),
]


# ---------------------------------------------------------------- сам разговор

class LiveSession:
    def __init__(self, tab: wsmini.WS, cfg: dict, child: dict, api: dict, mode: str = "", unit: int = 0):
        self.tab, self.cfg, self.child, self.api = tab, cfg, child, api
        self.mode, self.unit = mode, unit
        self.cid = child["id"]
        self.st = settings(cfg)
        self.relay: wsmini.WS | None = None
        self.rlock = threading.Lock()
        self.handle = ""
        self.started = time.time()
        self.state = "connecting"
        self.closing = False
        self.ending_at = 0.0
        self.paused = False
        self.you, self.him = "", ""
        self.last_voice = time.time()       # последняя речь ребёнка
        self.last_act = time.time()         # любая активность (речь, кнопки, снимки)
        self.nudged = 0.0
        self.tool_busy_until = 0.0
        self.turns = 0
        self.rub = 0.0
        self.safe = False                   # после «invalid argument» — без эмоций/проактивности
        self.quiet = ""                     # "" | "think" | "write" — Джарвис молчит, пока не позовут
        self.quiet_since = 0.0
        self.quiet_ack_until = 0.0          # до этого времени ещё звучит «Хорошо, думай»
        self.mute_turn = False              # ответ на «ммм…» после вопроса — не играем
        self.last_him = ""                  # прошлая реплика Джарвиса (кончилась вопросом?)
        self.reading = None                 # чтение вслух: {"since", "parts": [(время, текст)], "end_at"}
        self.gate = None                    # узнавание голоса: пропускаем в Gemini только голос этого ребёнка
        self.barge_until = 0.0              # ребёнок перебил: до «interrupted»/«turn» голос Gemini не шлём

    # --- отправка
    def to_tab(self, d: dict):
        try:
            self.tab.send_text(json.dumps(d, ensure_ascii=False))
        except wsmini.Closed:
            self.closing = True

    def to_relay(self, d: dict | bytes):
        r = self.relay
        if not r:
            return
        try:
            if isinstance(d, (bytes, bytearray)):
                r.send_bytes(bytes(d))
            else:
                r.send_text(json.dumps(d, ensure_ascii=False))
        except wsmini.Closed:
            pass

    def say_note(self, text: str):
        """Служебная пометка для Gemini (в квадратных скобках)."""
        self.to_relay({"type": "text", "text": text})

    # --- соединение с посредником
    def open_relay(self) -> str:
        url, tok = relay_info()
        if not url:
            return tok
        r = None
        for i in range(4):                 # сертификат иногда «не тот» (сеть/VPN) — со второй-третьей попытки проходит
            try:
                r = wsmini.connect(url, {"Authorization": f"Bearer {tok}"}, timeout=15)
                break
            except Exception as e:  # noqa: BLE001
                err = e
                time.sleep(0.7 + i)
        if r is None:
            return f"нет связи с сервером-посредником: {err}"
        model = str(self.st.get("model") or "")
        extras_ok = "2.5" in model and not self.safe     # эмоции и проактивность есть только у Gemini 2.5 native audio
        eng = self.mode == "english"
        setup = {"type": "setup", "system": english_prompt(self.child, self.unit) if eng else kids_prompt(self.child, self.cfg),
                 "voice": self.st["voice"], "model": model, "tools": [] if eng else TOOLS, "resume": self.handle,
                 "affective": extras_ok and bool(self.st.get("affective")), "proactive": extras_ok and bool(self.st.get("proactive")),
                 "silence_ms": 0 if self.safe else int(self.st.get("silence_ms") or 0)}
        try:
            r.send_text(json.dumps(setup, ensure_ascii=False))
            r.sock.settimeout(25)
            while True:
                op, data = r.recv()
                if op != wsmini.TEXT:
                    continue
                m = json.loads(data)
                if m.get("type") == "ready":
                    break
                if m.get("type") in ("error", "bye"):
                    r.close()
                    return m.get("text") or "посредник закрыл разговор"
            r.sock.settimeout(None)
        except Exception as e:  # noqa: BLE001
            r.close()
            return f"посредник не ответил: {e}"
        with self.rlock:
            old, self.relay = self.relay, r
        if old:
            old.close()
        threading.Thread(target=self.relay_reader, args=(r,), daemon=True, name="live-relay").start()
        return ""

    def reconnect(self) -> bool:
        for i in range(4):
            if self.closing:
                return False
            err = self.open_relay()
            if not err:
                self.api["log"](f"[живой] {self.child.get('name')}: переподключился")
                return True
            self.api["log"](f"[живой] переподключение не вышло: {err}")
            time.sleep(2 + i * 3)
        return False

    # --- тишина: «подожди», «пишу»
    def quiet_on(self, kind: str, ack: float = 3.5, why: str = ""):
        if self.mode == "english" or self.ending_at:
            return
        if self.quiet and not (kind == "read" and self.quiet != "read"):
            return
        self.quiet, self.quiet_since = kind, time.time()
        self.quiet_ack_until = time.time() + ack
        self.last_act = time.time()
        if kind == "read":
            # микрофон планшета НЕ закрываем: речь идёт в Gemini (он записывает текст), а его ответы не играем
            self.reading = {"since": time.time(), "parts": [], "end_at": 0.0, "last": time.time()}
            before = re.split(r"(?i)[,.!?…]?\s*(?:не меша|не отвлека|не перебива|подожди|тихо)", self.you)[0].strip()
            if len(before.split()) > 12:          # он уже читал, когда попросили не мешать, — это тоже в отзыв
                self.reading["parts"].append((time.time(), before + " "))
            self.to_tab({"type": "reading", "on": True})
            self.say_note("[Ребёнок читает вслух. Молчи и ничего не отвечай, пока не придёт «[Чтение закончено…]». "
                          "Твои ответы сейчас ребёнок не слышит.]")
            self.api["log"](f"[живой] {self.child.get('name')}: слушаю чтение ({why})")
            return
        self.to_tab({"type": "quiet", "on": True, "kind": kind, "ack_ms": int(ack * 1000)})
        self.api["log"](f"[живой] {self.child.get('name')}: тихий режим ({kind}{', ' + why if why else ''})")

    def quiet_off(self, by: str = ""):
        if not self.quiet:
            return
        kind, self.quiet = self.quiet, ""
        self.last_voice = self.last_act = self.nudged = time.time()
        if kind == "read":
            self.read_done(by)
            return
        self.to_tab({"type": "quiet", "on": False, "by": by})
        if by == "nudge":
            self.say_note(f"[Ребёнок давно молча {'пишет' if kind == 'write' else 'думает'} "
                          f"({int((time.time() - self.quiet_since) / 60)} мин). Тихо, одной короткой фразой спроси: "
                          "«Получается? Помочь?» — и жди ответа.]")
        elif by in ("wake", "tap", "button"):
            self.say_note("[Ребёнок снова позвал тебя]")

    # --- чтение вслух: конец и отзыв
    def read_done(self, by: str):
        rd, self.reading = self.reading, None
        self.to_tab({"type": "reading", "on": False})
        if not rd:
            return
        a = reading_analysis(rd["parts"], rd["since"])
        ref = self.api["poem_text"](self.cid) if "poem_text" in self.api else ""
        why = {"end": "сказал, что закончил", "silence": "замолчал", "wake": "позвал", "tap": "коснулся шара",
               "button": "нажал кнопку", "nudge": "долго молчал"}.get(by, by)
        if not a["words"]:
            self.say_note("[Чтение закончено, но слов не расслышал. Спроси коротко, прочитал ли он и не хочет ли прочитать ещё раз.]")
            return
        self.api["log"](f"[живой] {self.child.get('name')}: прочитал {a['words']} слов за {a['sec']} с ({why}); "
                        f"паузы перед: {', '.join(a['pauses']) or '—'}; повторы: {', '.join(a['repeats']) or '—'}")
        self.api["note"](self.cid, f"[Читал вслух Джарвису: {a['words']} слов за {a['sec']} с. Запинался перед словами: "
                                   f"{', '.join(a['pauses']) or '—'}; повторял: {', '.join(a['repeats']) or '—'}]", "reading")
        self.say_note(
            f"[Чтение закончено ({why}). Читал {a['sec']} с, около {a['words']} слов.\n"
            f"Распознанный текст (распознавание может ошибаться):\n«{a['text'][:2500]}»\n"
            f"Долгие паузы (запинки) перед словами: {', '.join(a['pauses']) or 'нет'}.\n"
            f"Повторы и «э-э»: {', '.join(a['repeats']) or 'нет'}.\n"
            + (f"Текст, который он читал (сверь, что пропустил или прочитал не так):\n{ref[:2500]}\n" if ref else "")
            + "Дай короткий отзыв: сначала конкретно похвали, потом назови 2–3 слова, на которых он запнулся, — скажи их "
              "правильно, медленно, по слогам, если длинные, и предложи повторить их вслух. Не придирайся к словам, в которых "
              "не уверен. Коротко!]")

    # --- посредник → планшет
    def relay_reader(self, r: wsmini.WS):
        while not self.closing:
            try:
                op, data = r.recv()
            except wsmini.Closed:
                break
            if op == wsmini.BINARY:
                now = time.time()
                if self.state != "speaking" and not self.mute_turn and self.last_him.rstrip().endswith("?") \
                        and self.you.strip() and FILLER_RE.match(self.you.strip()):
                    self.mute_turn = True       # после его вопроса «ммм…» — ребёнок думает, не отвечаем
                    self.api["log"](f"[живой] {self.child.get('name')}: «{self.you.strip()[:30]}» — думает, молчу")
                if self.mute_turn or (self.quiet and now > self.quiet_ack_until) or now < self.barge_until:
                    if self.state != "speaking":
                        self.state = "speaking"
                    continue
                if not self.paused:
                    try:
                        self.tab.send_bytes(data)
                    except wsmini.Closed:
                        self.closing = True
                        break
                if self.state != "speaking":
                    self.state = "speaking"
                continue
            try:
                m = json.loads(data)
            except ValueError:
                continue
            t = m.get("type")
            if t == "you":
                self.you += m.get("text", "")
                self.last_voice = self.last_act = time.time()
                self.to_tab(m)
                rd = self.reading
                if rd is not None and self.quiet == "read":
                    piece = m.get("text", "")
                    if piece.strip():
                        rd["parts"].append((time.time(), piece))
                        rd["last"] = time.time()
                        tail = "".join(p for _, p in rd["parts"])[-30:].lower().replace("ё", "е")
                        rd["end_at"] = time.time() + 1.6 if READ_END_RE.search(tail) else 0.0
                    continue
                if not self.quiet and self.mode != "english":
                    # смотрим на конец фразы: «…не мешай, я читаю» после длинного чтения раньше не узнавалось
                    full = self.you.lower().replace("ё", "е").strip()
                    said = re.split(r"[.!?…]\s+", full)[-1].strip() if len(full) > 30 else full
                    said = said[-40:] if len(said) > 40 else said
                    reading_ctx = len(full.split()) > 12 or bool(READ_CTX_RE.search(self.last_him or ""))
                    if not re.search(r"\d", said) and len(said) <= 40 and READ_RE.search(said) or \
                            reading_ctx and len(said) <= 40 and re.search(r"не меша|не отвлека|не перебива|подожди|тихо", said):
                        self.quiet_on("read", ack=2.0, why="«" + said[-25:] + "»")
                        continue
                    # только короткая просьба целиком («подожди», «я думаю»), а не «думаю, ответ семь»
                    if len(said) <= 25 and WRITE_RE.search(said) and not re.search(r"\d", said):
                        self.quiet_on("write", why="«пишу»")
                    elif re.fullmatch(r"(одну )?(секунд[уо]чку|секунду)[.!…]*", said):
                        self.quiet_on("think", why="попросил подождать")
                    elif len(said) <= 30 and THINK_RE.search(said) and not re.search(r"\d", said) \
                            and not re.search(r"думаю,? (что|это|будет|надо|нужно|там)", said):
                        self.quiet_on("think", why="попросил подождать")
            elif t == "him":
                if self.mute_turn or (self.quiet and time.time() > self.quiet_ack_until):
                    continue
                self.him += m.get("text", "")
                self.to_tab(m)
            elif t == "interrupted":
                self.barge_until = 0.0
                self.to_tab(m)
            elif t == "turn":
                self.barge_until = 0.0
                self.state = "listening"
                self.mute_turn = False
                if self.him.strip():
                    self.last_him = self.him.strip()
                self.to_tab(m)
                self.save_turn()
                if self.ending_at:
                    self.ending_at = min(self.ending_at, time.time() + 1.5)
            elif t == "tool_call":
                threading.Thread(target=self.run_tool, args=(m,), daemon=True).start()
            elif t == "resume":
                self.handle = m.get("handle") or self.handle
            elif t == "usage":
                self.add_usage(m.get("usage") or {})
            elif t == "goaway":
                threading.Thread(target=self.reconnect, daemon=True).start()
                return
            elif t in ("error", "bye"):
                if t == "error":
                    txt = str(m.get("text") or "")
                    self.api["log"](f"[живой] посредник: {txt}")
                    if "session not found" in txt or "expired" in txt:
                        self.handle = ""          # продолжить нельзя — начинаем заново
                    if "invalid argument" in txt.lower() or "1007" in txt:
                        self.safe, self.handle = True, ""
                if r is self.relay and not self.closing:
                    if self.reconnect():
                        return
                    self.to_tab({"type": "error", "text": m.get("text") or "Связь с Gemini прервалась"})
                    self.closing = True
                return
        if r is self.relay and not self.closing:
            if not self.reconnect():
                self.to_tab({"type": "error", "text": "Связь с сервером-посредником прервалась"})
                self.closing = True

    def save_turn(self):
        you, him = self.you.strip(), self.him.strip()
        self.you = self.him = ""
        if not (you or him):
            return
        self.turns += 1
        self.api["transcript"](self.cid, you, him)

    def add_usage(self, um: dict):
        pin = int(um.get("promptTokenCount") or 0)
        out = int(um.get("responseTokenCount") or um.get("candidatesTokenCount") or 0)
        if not (pin or out):
            return
        cfg = dict(self.cfg)
        cfg["prices"] = dict(cfg.get("prices") or {}, **{"gemini-live": {"in": float(self.st["price_in"]), "hit": float(self.st["price_in"]),
                                                                      "out": float(self.st["price_out"])}})
        u = tutor.Usage(self.api["data"] / "usage.json", cfg)
        before = u.today()
        u.add("gemini-live", {"prompt_tokens": pin, "completion_tokens": out}, self.cid)
        self.rub += u.today() - before
        if u.over_limit() and not self.ending_at:
            self.end("лимит на ИИ на сегодня закончился")

    # --- инструменты
    def run_tool(self, m: dict):
        name, args, cid = m.get("name") or "", m.get("args") or {}, self.cid
        self.tool_busy_until = time.time() + 60
        self.last_act = time.time()
        self.to_tab({"type": "tool", "name": name})
        res: dict
        try:
            t0 = time.time()
            if name == "look_at_page":
                self.to_tab({"type": "cmd", "cmd": "look"})
                r = _wait(cid, "shot", t0, 60)
                res = {"error": "снимок не пришёл — камера не готова?"} if r is None else (
                    {"error": r["error"]} if r.get("error") and not r.get("tasks") else
                    {"result": tutor.shot_as_text(r)[:3500] + ("\n[Есть точный текст страницы из учебника]" if r.get("book") else "")})
            elif name in ("check_work", "give_hint", "explain_task"):
                self.to_tab({"type": "cmd", "cmd": {"check_work": "check", "give_hint": "hint", "explain_task": "explain"}[name]})
                d = _wait(cid, "chat", t0, 90)
                res = {"error": "репетитор не ответил"} if d is None else {"error": d["error"]} if d.get("error") and not d.get("say") else {
                    "result": d.get("say") or "", "on_screen": (d.get("show") or "")[:1500],
                    "mistakes": len(d.get("mistakes") or [])}
            elif name == "book_task":
                b = books.find_task(cid, str(args.get("num") or ""), str(args.get("page") or ""), str(args.get("subject") or ""))
                if not b:
                    res = {"error": "не нашёл в загруженных учебниках — попроси показать задание камере (look_at_page)"}
                else:
                    self.to_tab({"type": "cmd", "cmd": "book", "book": b["book"], "page_index": b["page_index"],
                                 "printed": b["printed"], "title": b["title"], "img": b["img"],
                                 "task": b["task"], "num": str(args.get("num") or "")})
                    figs = "\n".join(f"[{f.get('kind', 'рисунок')}: {f.get('desc', '')}]" for f in b["figures"])
                    res = {"result": f"Учебник «{b['title']}», страница {b['printed'] or b['page_index']}"
                                     + (f", тема «{b['topic']}»" if b.get("topic") else "") + ".\n"
                                     + (f"ЗАДАНИЕ: {b['task']}\n" if b["task"] else "")
                                     + f"ТЕКСТ СТРАНИЦЫ:\n{b['page_text'][:3500]}" + (f"\nРИСУНКИ:\n{figs}" if figs else "")
                                     + "\nСтраница уже на экране. Помогай лесенкой, готовый ответ не говори."}
                    self.api["new_task"](cid)
                    # репетитору (проверка, подсказки) — точный текст задания, как после снимка
                    self.api["note"](cid, f"[Задание из учебника «{b['title']}», стр. {b['printed'] or b['page_index']}]\n"
                                          + (b["task"] or "") + "\n[Текст страницы]\n" + b["page_text"][:3000], "shot")
            elif name == "evening_quiz":
                cfg = self.api["cfg"]() if "cfg" in self.api else self.cfg
                u = tutor.Usage(self.api["data"] / "usage.json", cfg)
                q = practice.quiz_new(self.child, cfg, u, self.api["today"](cid) if "today" in self.api else "")
                qs = q.get("questions") or []
                if not qs:
                    res = {"error": "не получилось составить вопросы"}
                else:
                    self.to_tab({"type": "cmd", "cmd": "quiz", "title": q.get("title", ""), "n": len(qs)})
                    res = {"result": f"Викторина «{q.get('title', '')}». Вопросы и верные ответы (ответы вслух не читай):\n"
                                     + "\n".join(f"{i + 1}. {x['q']} — ответ: {x.get('a', '')}" for i, x in enumerate(qs))}
            elif name == "practice_result":
                kind = "quiz" if str(args.get("kind")) == "quiz" else "explain"
                gaps = [g.strip() for g in str(args.get("gaps") or "").split(";") if g.strip()]
                rec = practice.practice_result(cid, kind, str(args.get("topic") or ""), int(args.get("score") or 0),
                                               5, gaps)
                a = extras.award(cid, kind, why=("вечерняя викторина" if kind == "quiz" else f"объяснил тему: {rec['topic']}"))
                if a:
                    self.to_tab({"type": "award", "awards": [a]})
                self.api["note"](cid, f"[{'Викторина' if kind == 'quiz' else 'Объясни мне'}: {rec['topic']}, "
                                      f"{rec['score']}/5" + (f", пробелы: {'; '.join(gaps)}" if gaps else "") + "]", "practice")
                res = {"result": "Записано." + (f" Очки: +{a['pts']}." if a else "")}
            elif name == "quiet_mode":
                kind = str(args.get("kind") or "")
                kind = kind if kind in ("write", "read") else "think"
                self.quiet_on(kind, ack=0.0, why={"write": "увидел по кадру", "read": "Gemini: начал читать"}.get(kind, "сам решил"))
                res = {"result": "Слушаю чтение: молчи до пометки «[Чтение закончено…]»." if kind == "read" else
                       "Тихий режим включён: ничего не говори, пока ребёнок не позовёт."}
            elif name == "new_task":
                self.api["new_task"](cid)
                res = {"result": "Лесенка подсказок начата заново."}
            elif name == "open_trainer":
                mode = str(args.get("mode") or "")
                if mode not in MODES:
                    res = {"error": "нет такого режима"}
                else:
                    self.to_tab({"type": "cmd", "cmd": "mode", "mode": mode})
                    res = {"result": f"Открыл: {MODE_NAMES[mode]}. Пока он занимается в этом режиме, ты молчишь."}
            elif name == "show_plan":
                p = extras.plan(cid)
                self.to_tab({"type": "cmd", "cmd": "plan"})
                its = p.get("items") or []
                res = {"result": ("; ".join(f"{i['subject']} — {i['task']}: {'сделано' if i.get('done') else 'не сделано'}" for i in its)
                                  if its else "План пуст. Можно сфотографировать дневник кнопкой «📋» → «Сфотографировать дневник».")}
            elif name == "plan_done":
                want = str(args.get("subject") or "").lower().replace("ё", "е")
                p = extras.plan(cid)
                hit = next((i for i in p.get("items") or [] if not i.get("done") and want and
                            (want in (i["subject"] + " " + i["task"]).lower().replace("ё", "е") or
                             (i["subject"].lower().replace("ё", "е")[:5] in want))), None)
                if not hit:
                    res = {"error": "не нашёл такого несделанного дела в плане"}
                else:
                    p2, awards = extras.plan_toggle(cid, hit["id"], True)
                    self.to_tab({"type": "cmd", "cmd": "plan_refresh", "awards": awards})
                    left = [i for i in p2["items"] if not i.get("done")]
                    res = {"result": f"Отмечено: {hit['subject']}. Осталось дел: {len(left)}."
                                     + (" Все уроки сделаны!" if not left else "")
                                     + (f" Очки: +{sum(a['pts'] for a in awards)}." if awards else "")}
            else:
                res = {"error": "неизвестная функция"}
        except Exception as e:  # noqa: BLE001
            res = {"error": f"не получилось: {e}"[:300]}
        self.tool_busy_until = time.time() + 4
        self.to_relay({"type": "tool_result", "id": m.get("id"), "name": name, "response": res})
        self.api["log"](f"[живой] {self.child.get('name')}: {name} → {'ошибка' if 'error' in res else 'ок'}")

    # --- конец
    def end(self, why: str = ""):
        if self.ending_at:
            return
        self.ending_at = time.time() + 15
        self.to_tab({"type": "ending", "why": why})
        self.say_note("[Конец занятия" + (f": {why}" if why else "") + ". Коротко похвали за конкретное и попрощайся.]")

    def shutdown(self):
        """Закончить разговор из другого потока: планшету — «пока», соединения закрыть (основной цикл выйдет сам)."""
        self.closing = True
        try:
            self.tab.send_text(json.dumps({"type": "bye"}))
        except wsmini.Closed:
            pass
        self.tab.close()

    # --- надзор: тишина, «застрял», конец
    def watchdog(self):
        tick = 0
        while not self.closing:
            time.sleep(1)
            tick += 1
            now = time.time()
            if self.ending_at and now >= self.ending_at:
                self.shutdown()
                break
            if self.mode == "english" and not self.ending_at and now - self.started > float(self.st.get("english_min") or 4) * 60:
                self.end("время разговора по-английски вышло")
                continue
            rd = self.reading
            if rd is not None and self.quiet == "read" and not self.paused:
                words = sum(len(p.split()) for _, p in rd["parts"])
                if rd["end_at"] and now >= rd["end_at"]:
                    self.quiet_off("end")
                elif words >= 4 and now - rd["last"] > float(self.st.get("read_silence") or 9):
                    self.quiet_off("silence")
                elif not words and now - rd["since"] > float(self.st.get("quiet_min") or 4) * 60:
                    self.quiet_off("nudge")
                self.last_act = max(self.last_act, now - 60)
                continue
            if tick % 5 or self.paused or self.ending_at:
                continue
            if self.quiet:                       # молчим: не прощаемся по тишине, а через quiet_min тихо спросим
                qm = float(self.st.get("quiet_min") or self.st["nudge_min"] or 4) * 60
                if now - self.quiet_since > qm:
                    self.quiet_off("nudge")
                self.last_act = max(self.last_act, now - 60)
                continue
            if now - self.last_act > float(self.st["idle_min"]) * 60:
                self.end("долго тихо — наверное, занятие закончилось")
                continue
            nm = float(self.st["nudge_min"] or 0) * 60
            if nm and now - self.last_voice > nm and now - self.nudged > nm and now > self.tool_busy_until:
                self.nudged = now
                self.to_tab({"type": "want_frame"})
                time.sleep(2.5)
                self.say_note(f"[Ребёнок давно молчит ({int((now - self.last_voice) / 60)} мин). Посмотри на последний кадр: "
                              "если похоже, что застрял или отвлёкся, — мягко одной фразой предложи помощь; если спокойно работает — промолчи.]")
            try:
                self.tab.ping()
                if self.relay:
                    self.relay.ping()
            except wsmini.Closed:
                pass

    # --- планшет → посредник (основной цикл, в потоке запроса)
    def run(self):
        st = self.st
        if self.mode == "enroll":
            return self.run_enroll()
        if not st["on"]:
            self.to_tab({"type": "error", "text": "Живой разговор выключен во вкладке «Дети»"})
            return
        if tutor.Usage(self.api["data"] / "usage.json", self.cfg).over_limit():
            self.to_tab({"type": "error", "text": "На сегодня лимит на ИИ закончился"})
            return
        old = ACTIVE.get(self.cid)
        if old:
            old.shutdown()
        ACTIVE[self.cid] = self
        err = self.open_relay()
        if err:
            self.api["log"](f"[живой] {self.child.get('name')}: не начался — {err}")
            self.to_tab({"type": "error", "text": err})
            ACTIVE.pop(self.cid, None)
            return
        self.state = "listening"
        self.api["log"](f"[живой] {self.child.get('name')}: разговор начат")
        if st.get("voice_only") and self.child.get("voice_only", True) and voiceid.ready() and voiceid.enrolled(self.cid):
            others = [str(k.get("id")) for k in self.cfg.get("children") or [] if str(k.get("id")) != self.cid]
            self.gate = voiceid.Gate(self.cid, others, float(st.get("voice_thr") or 0.4),
                                     lambda t: self.api["log"](f"[голос] {self.child.get('name')}: {t}"))
            if self.gate.on:
                self.api["log"](f"[голос] {self.child.get('name')}: слушаю только его голос")
        self.api["note"](self.cid, "[Начался живой разговор с Джарвисом (голос Gemini)]", "live")
        eng = self.mode == "english"
        self.to_tab({"type": "ready", "video_every": 0 if eng else int(st["video_every"] or 0), "voice": st["voice"], "mode": self.mode})
        threading.Thread(target=self.watchdog, daemon=True, name="live-watch").start()
        if eng:
            self.say_note("[Начало]")
        else:
            note, kind = start_note(self.child, self.api)
            self.api["log"](f"[живой] {self.child.get('name')}: начало — "
                            + {"first": "первое за день, здоровается", "again": "сегодня уже здоровались",
                               "continue": "вернулся до 15 мин — «Продолжим»"}[kind])
            self.say_note(note)
        try:
            while not self.closing:
                try:
                    op, data = self.tab.recv()
                except wsmini.Closed:
                    break
                if op == wsmini.BINARY:
                    if not self.paused and not self.ending_at and (not self.quiet or self.quiet == "read"):
                        for chunk in (self.gate.feed(data) if self.gate else [data]):
                            self.to_relay(chunk)
                    continue
                try:
                    c = json.loads(data)
                except ValueError:
                    continue
                t = c.get("type")
                if t == "image" and c.get("data"):
                    self.to_relay({"type": "image", "data": c["data"]})
                elif t == "mic_off":
                    if self.gate:
                        rest, sent = self.gate.end()
                        for chunk in rest:
                            self.to_relay(chunk)
                        if sent:
                            self.to_relay({"type": "mic_off"})
                    else:
                        self.to_relay({"type": "mic_off"})
                elif t == "text" and c.get("text"):
                    self.last_voice = self.last_act = time.time()
                    self.to_relay({"type": "text", "text": str(c["text"])[:2000]})
                elif t == "say" and c.get("text"):
                    self.last_act = time.time()
                    if time.time() > self.tool_busy_until:
                        self.say_note("[На экране сообщение для ребёнка (ответ репетитора или поздравление). Скажи его "
                                      "своими словами, коротко и тепло, без готового ответа:]\n" + str(c["text"])[:2500])
                elif t == "event" and c.get("text"):
                    self.last_act = time.time()
                    self.say_note("[" + str(c["text"])[:1500] + "]")
                elif t == "activity":
                    self.last_act = time.time()
                elif t == "barge":              # ребёнок перебил (планшет сам заглушил голос) — остаток ответа не шлём
                    self.last_voice = self.last_act = time.time()
                    self.barge_until = time.time() + 30   # до «interrupted» или конца ответа («turn»)
                    self.api["log"](f"[живой] {self.child.get('name')}: перебил Джарвиса")
                elif t == "tool_fail" and c.get("kind") in ("shot", "chat"):
                    notify(self.cid, c["kind"], {"error": str(c.get("text") or "не получилось")[:300]})
                elif t == "pause":
                    self.paused = bool(c.get("on"))
                    self.last_act = time.time()
                    if self.paused:
                        self.to_relay({"type": "mic_off"})
                elif t == "quiet":
                    if c.get("on"):
                        k = c.get("kind")
                        self.quiet_on(k if k in ("write", "read") else "think", ack=0.0, why="кнопка")
                    else:
                        self.quiet_off(str(c.get("by") or "button"))
                elif t == "end":
                    self.end(str(c.get("why") or ""))
                elif t == "stop":
                    break
        finally:
            self.closing = True
            self.save_turn()
            mins = int((time.time() - self.started) / 60)
            self.api["log"](f"[живой] {self.child.get('name')}: разговор окончен ({mins} мин, реплик {self.turns}, "
                            f"≈{self.rub:.1f} ₽)")
            self.api["note"](self.cid, f"[Живой разговор{' по-английски' if self.mode == 'english' else ''} закончен: "
                                       f"{mins} мин, ≈{self.rub:.1f} ₽]", "live")
            if self.mode == "english" and self.turns >= 3:
                a = extras.award(self.cid, "english_talk")
                if a:
                    self.to_tab({"type": "award", "awards": [a]})
            if self.mode != "english":
                mark_end(self.child, self.api)
            if ACTIVE.get(self.cid) is self:
                ACTIVE.pop(self.cid, None)
            r, self.relay = self.relay, None
            if r:
                try:
                    r.send_text(json.dumps({"type": "stop"}))
                except wsmini.Closed:
                    pass
                r.close()
            try:
                self.tab.send_text(json.dumps({"type": "bye"}))
            except wsmini.Closed:
                pass
            self.tab.close()


def reading_analysis(parts: list, since: float) -> dict:
    """Кусочки распознанной речи с временем прихода → текст, паузы-запинки, повторы.

    Пауза больше 1,8 с внутри предложения (предыдущий кусок не кончился точкой) — запинка перед следующим словом.
    Повтор: одно слово подряд дважды или обрывок «ко… корова»; «э-э», «ммм» — тоже запинка."""
    text = re.sub(r"\s+", " ", "".join(p for _, p in parts)).strip()
    pauses, repeats = [], []
    prev_t, prev_txt = since, ""
    for t, p in parts:
        w = re.findall(r"[а-яёa-z-]+", p.lower())
        if w and prev_txt and t - prev_t > 1.8 and not re.search(r"[.!?…]\s*$", prev_txt.strip()):
            pauses.append("«" + " ".join(w[:3]) + "»")
        if w:
            prev_t, prev_txt = t, p
    ws = re.findall(r"[а-яёa-z-]+", text.lower())
    for a, b in zip(ws, ws[1:]):
        if a == b and len(a) > 2 or (2 <= len(a) < len(b) and b.startswith(a.rstrip("-"))):
            repeats.append(b)
    fill = [w for w in ws if re.fullmatch(r"э+|м+|а-а+|э-э+|ммм+|эм+", w)]
    if fill:
        repeats.append(f"«{fill[0]}» ×{len(fill)}")
    sec = int((parts[-1][0] if parts else since) - since)
    uniq = lambda xs: list(dict.fromkeys(xs))[:8]
    return {"text": text, "words": len([w for w in ws if not re.fullmatch(r"э+|м+", w)]), "sec": max(sec, 1),
            "pauses": uniq(pauses), "repeats": uniq(repeats)}


ENROLL_TEXT = ("У лукоморья дуб зелёный; златая цепь на дубе том: и днём и ночью кот учёный всё ходит по цепи кругом. "
               "Идёт направо — песнь заводит, налево — сказку говорит. Там чудеса: там леший бродит, русалка на ветвях сидит. "
               "А ещё можно рассказать о себе: как тебя зовут, в каком ты классе, чем занимаешься после школы и о чём мечтаешь.")


def run_enroll(self):
    """Запись голоса ребёнка (20–30 с речи) для узнавания. Звук идёт тем же путём, что в живом разговоре."""
    self.api["log"](f"[голос] {self.child.get('name')}: запись голоса")
    self.to_tab({"type": "ready", "video_every": 0, "mode": "enroll"})
    self.to_tab({"type": "enroll", "sec": 0, "need": voiceid.ENROLL_SEC, "text": ENROLL_TEXT})
    pcm, t0, last_sent = bytearray(), time.time(), -1
    try:
        while time.time() - t0 < 150:
            try:
                op, data = self.tab.recv()
            except wsmini.Closed:
                return
            if op == wsmini.BINARY:
                pcm += data
                sec = int(len(pcm) / 2 / voiceid.RATE)      # приходят только куски с голосом (планшет режет тишину)
                if sec != last_sent:
                    last_sent = sec
                    self.to_tab({"type": "enroll", "sec": sec, "need": voiceid.ENROLL_SEC})
                if sec >= voiceid.ENROLL_SEC:
                    break
                continue
            try:
                c = json.loads(data)
            except ValueError:
                continue
            if c.get("type") in ("stop", "end"):
                break
        got = voiceid.voiced_sec(bytes(pcm))
        if got < voiceid.ENROLL_MIN:
            self.to_tab({"type": "enroll_done", "ok": False,
                         "text": f"Записалось мало речи ({int(got)} с из {voiceid.ENROLL_MIN}). Давай ещё раз — читай вслух погромче."})
            return
        meta = voiceid.save_enroll(self.cid, bytes(pcm))
        self.api["log"](f"[голос] {self.child.get('name')}: голос записан, {meta['sec']} с речи"
                        + (f", самопохожесть {meta['self_min']}–{meta['self_avg']}" if meta.get("self_avg") else ""))
        self.to_tab({"type": "enroll_done", "ok": True, "sec": meta["sec"],
                     "text": f"Готово! Я запомнил твой голос, {self.child.get('name')}. Теперь я слушаю только тебя."
                             + ("" if voiceid.ready() else " (Компьютер ещё готовит узнавание голоса — заработает через пару минут.)")})
    finally:
        try:
            self.tab.send_text(json.dumps({"type": "bye"}))
        except wsmini.Closed:
            pass
        self.tab.close()


LiveSession.run_enroll = run_enroll


def serve(handler, cfg: dict, child: dict, api: dict, mode: str = "", unit: int = 0):
    """Вызывается из обработчика запроса /api/live/ws: держит разговор, пока он идёт."""
    tab = wsmini.server_accept(handler)
    LiveSession(tab, cfg, child, api, mode, unit).run()
