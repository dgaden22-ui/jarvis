"""Джарвис · Учёба — курс английского (05.12.2026).

24 урока по темам школьной программы 2–4 классов (слова с картинками-эмодзи, фразы). Младшему — с нуля, старшему —
сначала проверка уровня, плюс короткая грамматика в каждом уроке (DeepSeek, сохраняется). Каждое слово — по
интервальному повторению (1-3-7-14-30 дней), тест по выученным словам каждые 3 урока или раз в неделю, время в день.
Хранилище: data/practice/<ребёнок>/english.json, грамматика — data/english/grammar/<урок>.json.
"""
from __future__ import annotations

import json
import random
import threading
import time
from pathlib import Path

import practice
import tutor

DATA = Path(__file__).resolve().parent / "data"
_LOCK = threading.RLock()
DAY = 86400
BOXES = [0, 1, 3, 7, 14, 30]          # через сколько дней повторять слово в «коробке» N
GOAL_MIN = 25                         # минут в день (родитель выбрал 20–30)


def U(n, title, en, emoji, words, phrases, grammar):
    return {"n": n, "title": title, "en": en, "emoji": emoji,
            "words": [{"en": w[0], "ru": w[1], "pic": w[2]} for w in words],
            "phrases": [{"en": p[0], "ru": p[1]} for p in phrases], "grammar": grammar}


COURSE = [
    U(1, "Привет!", "Hello!", "👋", [("hello", "привет", "👋"), ("goodbye", "до свидания", "🙋"), ("boy", "мальчик", "👦"),
      ("girl", "девочка", "👧"), ("friend", "друг", "🤝"), ("teacher", "учитель", "👩‍🏫"), ("yes", "да", "✅"), ("no", "нет", "❌")],
      [("Hello! My name is Timur.", "Привет! Меня зовут Тимур."), ("What's your name?", "Как тебя зовут?"),
       ("Nice to meet you!", "Приятно познакомиться!")], "to be: I am, you are, he/she is"),
    U(2, "Цвета", "Colours", "🎨", [("red", "красный", "🔴"), ("blue", "синий", "🔵"), ("green", "зелёный", "🟢"),
      ("yellow", "жёлтый", "🟡"), ("black", "чёрный", "⚫"), ("white", "белый", "⚪"), ("orange", "оранжевый", "🟠"), ("brown", "коричневый", "🟤")],
      [("What colour is it?", "Какого это цвета?"), ("It's red.", "Он красный.")], "It is / It isn't — отрицание с to be"),
    U(3, "Числа 1–10", "Numbers 1–10", "🔢", [("one", "один", "1️⃣"), ("two", "два", "2️⃣"), ("three", "три", "3️⃣"),
      ("four", "четыре", "4️⃣"), ("five", "пять", "5️⃣"), ("six", "шесть", "6️⃣"), ("seven", "семь", "7️⃣"), ("eight", "восемь", "8️⃣"),
      ("nine", "девять", "9️⃣"), ("ten", "десять", "🔟")],
      [("How old are you?", "Сколько тебе лет?"), ("I'm nine.", "Мне девять.")], "множественное число: one cat — two cats"),
    U(4, "Игрушки", "Toys", "🧸", [("ball", "мяч", "⚽"), ("doll", "кукла", "🪆"), ("car", "машинка", "🚗"), ("bike", "велосипед", "🚲"),
      ("kite", "воздушный змей", "🪁"), ("robot", "робот", "🤖"), ("teddy bear", "плюшевый мишка", "🧸"), ("train", "поезд", "🚂")],
      [("This is my ball.", "Это мой мяч."), ("I've got a robot.", "У меня есть робот.")], "this / that, these / those"),
    U(5, "Домашние животные", "Pets and farm", "🐶", [("cat", "кошка", "🐱"), ("dog", "собака", "🐶"), ("fish", "рыбка", "🐟"),
      ("bird", "птица", "🐦"), ("horse", "лошадь", "🐴"), ("cow", "корова", "🐮"), ("rabbit", "кролик", "🐰"), ("mouse", "мышь", "🐭")],
      [("I like cats.", "Я люблю кошек."), ("A dog can run.", "Собака умеет бегать.")], "can / can't — умею, не умею"),
    U(6, "Дикие животные", "Wild animals", "🦁", [("lion", "лев", "🦁"), ("tiger", "тигр", "🐯"), ("monkey", "обезьяна", "🐵"),
      ("elephant", "слон", "🐘"), ("bear", "медведь", "🐻"), ("wolf", "волк", "🐺"), ("fox", "лиса", "🦊"), ("frog", "лягушка", "🐸")],
      [("A monkey can climb.", "Обезьяна умеет лазать."), ("There is a lion in the zoo.", "В зоопарке есть лев.")],
      "there is / there are"),
    U(7, "Семья", "Family", "👨‍👩‍👦", [("mother", "мама", "👩"), ("father", "папа", "👨"), ("brother", "брат", "👦"),
      ("sister", "сестра", "👧"), ("grandmother", "бабушка", "👵"), ("grandfather", "дедушка", "👴"), ("baby", "малыш", "👶"),
      ("family", "семья", "👪")],
      [("This is my dad.", "Это мой папа."), ("I've got a brother.", "У меня есть брат.")], "have got / has got"),
    U(8, "Тело", "My body", "🧍", [("head", "голова", "🙂"), ("eyes", "глаза", "👀"), ("ears", "уши", "👂"), ("nose", "нос", "👃"),
      ("mouth", "рот", "👄"), ("hands", "руки", "✋"), ("legs", "ноги", "🦵"), ("hair", "волосы", "💇")],
      [("Touch your nose!", "Дотронься до носа!"), ("I've got two hands.", "У меня две руки.")], "my, your, his, her — чей?"),
    U(9, "Школа", "School", "🎒", [("pen", "ручка", "🖊️"), ("pencil", "карандаш", "✏️"), ("book", "книга", "📕"), ("bag", "портфель", "🎒"),
      ("ruler", "линейка", "📏"), ("rubber", "ластик", "🧽"), ("desk", "парта", "🪑"), ("school", "школа", "🏫")],
      [("Open your book!", "Открой книгу!"), ("I've got a pen.", "У меня есть ручка.")], "a / an и the"),
    U(10, "Еда", "Food", "🍎", [("apple", "яблоко", "🍎"), ("banana", "банан", "🍌"), ("bread", "хлеб", "🍞"), ("milk", "молоко", "🥛"),
      ("cheese", "сыр", "🧀"), ("egg", "яйцо", "🥚"), ("juice", "сок", "🧃"), ("cake", "торт", "🍰")],
      [("I like apples.", "Я люблю яблоки."), ("I don't like milk.", "Я не люблю молоко.")], "Present Simple: I like / I don't like"),
    U(11, "Числа 11–20", "Numbers 11–20", "🔟", [("eleven", "одиннадцать", "11"), ("twelve", "двенадцать", "12"),
      ("thirteen", "тринадцать", "13"), ("fourteen", "четырнадцать", "14"), ("fifteen", "пятнадцать", "15"), ("sixteen", "шестнадцать", "16"),
      ("seventeen", "семнадцать", "17"), ("eighteen", "восемнадцать", "18"), ("nineteen", "девятнадцать", "19"), ("twenty", "двадцать", "20")],
      [("I'm eleven.", "Мне одиннадцать."), ("How many pens?", "Сколько ручек?")], "How many…? — вопрос о количестве"),
    U(12, "Одежда", "Clothes", "👕", [("jacket", "куртка", "🧥"), ("dress", "платье", "👗"), ("hat", "шапка", "🧢"), ("shoes", "туфли", "👟"),
      ("socks", "носки", "🧦"), ("jeans", "джинсы", "👖"), ("gloves", "перчатки", "🧤"), ("scarf", "шарф", "🧣")],
      [("I'm wearing a hat.", "На мне шапка."), ("Put on your jacket!", "Надень куртку!")], "Present Continuous: I'm wearing"),
    U(13, "Дни недели", "Days of the week", "📅", [("Monday", "понедельник", "1"), ("Tuesday", "вторник", "2"),
      ("Wednesday", "среда", "3"), ("Thursday", "четверг", "4"), ("Friday", "пятница", "5"), ("Saturday", "суббота", "6"),
      ("Sunday", "воскресенье", "7"), ("week", "неделя", "📅")],
      [("What day is it today?", "Какой сегодня день?"), ("On Monday I go to school.", "В понедельник я хожу в школу.")],
      "предлоги времени: on Monday, at 5 o'clock, in May"),
    U(14, "Погода", "Weather", "☀️", [("sunny", "солнечно", "☀️"), ("rainy", "дождливо", "🌧️"), ("snowy", "снежно", "❄️"),
      ("windy", "ветрено", "💨"), ("cloudy", "облачно", "☁️"), ("hot", "жарко", "🥵"), ("cold", "холодно", "🥶"), ("warm", "тепло", "🌤️")],
      [("It's sunny today.", "Сегодня солнечно."), ("What's the weather like?", "Какая погода?")], "It is + прилагательное"),
    U(15, "Времена года", "Seasons", "🍂", [("winter", "зима", "⛄"), ("spring", "весна", "🌷"), ("summer", "лето", "🏖️"),
      ("autumn", "осень", "🍂"), ("month", "месяц", "🗓️"), ("year", "год", "📆"), ("birthday", "день рождения", "🎂"), ("holiday", "каникулы", "🎉")],
      [("My birthday is in May.", "Мой день рождения в мае."), ("I like summer.", "Я люблю лето.")], "in + месяц и время года"),
    U(16, "Дом", "My home", "🏠", [("house", "дом", "🏠"), ("kitchen", "кухня", "🍳"), ("bedroom", "спальня", "🛏️"),
      ("bathroom", "ванная", "🛁"), ("sofa", "диван", "🛋️"), ("window", "окно", "🪟"), ("door", "дверь", "🚪"), ("garden", "сад", "🌳")],
      [("There is a sofa in the room.", "В комнате есть диван."), ("The cat is under the table.", "Кошка под столом.")],
      "предлоги места: in, on, under, next to"),
    U(17, "Спорт", "Sport", "🥋", [("judo", "дзюдо", "🥋"), ("football", "футбол", "⚽"), ("swim", "плавать", "🏊"), ("run", "бегать", "🏃"),
      ("jump", "прыгать", "🤸"), ("skate", "кататься на коньках", "⛸️"), ("team", "команда", "👥"), ("win", "побеждать", "🏆")],
      [("I do judo.", "Я занимаюсь дзюдо."), ("I can swim.", "Я умею плавать.")], "play / do / go + спорт"),
    U(18, "Действия", "Actions", "🏃", [("walk", "гулять, идти", "🚶"), ("sing", "петь", "🎤"), ("dance", "танцевать", "💃"),
      ("read", "читать", "📖"), ("write", "писать", "✍️"), ("draw", "рисовать", "🎨"), ("sleep", "спать", "😴"), ("eat", "есть", "🍽️")],
      [("I'm reading.", "Я читаю."), ("Can you dance?", "Ты умеешь танцевать?")], "Present Continuous: вопрос и отрицание"),
    U(19, "Чувства", "Feelings", "😊", [("happy", "радостный", "😊"), ("sad", "грустный", "😢"), ("angry", "сердитый", "😠"),
      ("tired", "уставший", "🥱"), ("hungry", "голодный", "🤤"), ("scared", "испуганный", "😨"), ("fine", "хорошо", "👍"), ("great", "отлично", "🤩")],
      [("How are you?", "Как дела?"), ("I'm fine, thank you.", "Хорошо, спасибо.")], "вопросы с to be: Are you…? Is he…?"),
    U(20, "Профессии", "Jobs", "👨‍⚕️", [("doctor", "врач", "👨‍⚕️"), ("dentist", "стоматолог", "🦷"), ("driver", "водитель", "🚌"),
      ("cook", "повар", "👨‍🍳"), ("pilot", "лётчик", "👨‍✈️"), ("farmer", "фермер", "👨‍🌾"), ("police officer", "полицейский", "👮"),
      ("scientist", "учёный", "🔬")],
      [("I want to be a scientist.", "Я хочу быть учёным."), ("My dad is a dentist.", "Мой папа — стоматолог.")], "want to — хочу"),
    U(21, "Время", "Time", "⏰", [("o'clock", "ровно (о времени)", "🕐"), ("morning", "утро", "🌅"), ("afternoon", "день", "🏙️"),
      ("evening", "вечер", "🌆"), ("night", "ночь", "🌙"), ("today", "сегодня", "📍"), ("early", "рано", "🐓"), ("late", "поздно", "🕙")],
      [("What time is it?", "Который час?"), ("It's seven o'clock.", "Семь часов.")], "Present Simple: he/she + -s"),
    U(22, "Город", "My town", "🏙️", [("shop", "магазин", "🏪"), ("park", "парк", "🏞️"), ("street", "улица", "🛣️"),
      ("hospital", "больница", "🏥"), ("cinema", "кинотеатр", "🎬"), ("zoo", "зоопарк", "🦓"), ("library", "библиотека", "📚"), ("bridge", "мост", "🌉")],
      [("Where is the park?", "Где парк?"), ("Go straight on.", "Иди прямо.")], "Where is…? There is / are — вопросы"),
    U(23, "Природа", "Nature", "🌳", [("tree", "дерево", "🌳"), ("flower", "цветок", "🌸"), ("sea", "море", "🌊"),
      ("mountain", "гора", "⛰️"), ("forest", "лес", "🌲"), ("sun", "солнце", "☀️"), ("moon", "луна", "🌙"), ("star", "звезда", "⭐")],
      [("I can see the sea.", "Я вижу море."), ("The sun is hot.", "Солнце горячее.")], "Past Simple: was / were"),
    U(24, "Праздники", "Holidays", "🎄", [("present", "подарок", "🎁"), ("party", "праздник", "🥳"), ("New Year", "Новый год", "🎄"),
      ("balloon", "воздушный шарик", "🎈"), ("candle", "свеча", "🕯️"), ("card", "открытка", "💌"), ("song", "песня", "🎵"),
      ("fireworks", "салют", "🎆")],
      [("Happy New Year!", "С Новым годом!"), ("Happy birthday!", "С днём рождения!")], "Past Simple: правильные глаголы -ed"),
]
BY_N = {u["n"]: u for u in COURSE}
WORDS = {w["en"]: dict(w, unit=u["n"]) for u in COURSE for w in u["words"]}


def track(child: dict) -> str:
    """kid — с нуля (2–4 класс), teen — начальный уровень с грамматикой (5+ класс)."""
    try:
        return "kid" if int(str(child.get("grade") or "3").split()[0]) <= 4 else "teen"
    except ValueError:
        return "kid"


# ---------------------------------------------------------------- хранение

def _st(cid: str) -> dict:
    d = practice._load(cid, "english", {})
    d.setdefault("words", {})
    d.setdefault("units", {})
    d.setdefault("tests", [])
    d.setdefault("minutes", {})
    d.setdefault("lessons_since_test", 0)
    return d


def _save(cid: str, d: dict):
    practice._save(cid, "english", d)


def current_unit(d: dict) -> int:
    for u in COURSE:
        if d["units"].get(str(u["n"]), {}).get("status") not in ("done", "known"):
            return u["n"]
    return COURSE[-1]["n"]


def due_words(d: dict, limit: int = 12) -> list:
    now = time.time()
    due = [(w, s) for w, s in d["words"].items() if s.get("due", 0) <= now and w in WORDS]
    due.sort(key=lambda x: (x[1].get("box", 1), x[1].get("due", 0)))
    return [w for w, _ in due[:limit]]


def mark(cid: str, en: str, ok: bool, kind: str = "") -> dict:
    """Ответ по слову → коробка и дата повторения."""
    if en not in WORDS:
        return {}
    with _LOCK:
        d = _st(cid)
        s = d["words"].setdefault(en, {"box": 0, "due": 0, "ok": 0, "bad": 0, "t0": time.time()})
        if ok:
            s["ok"] = s.get("ok", 0) + 1
            if s.get("due", 0) <= time.time() or s.get("box", 0) == 0:     # засчитываем рост, только когда слово «созрело»
                s["box"] = min(5, s.get("box", 0) + 1)
                s["due"] = time.time() + BOXES[s["box"]] * DAY - 3600
        else:
            s["bad"] = s.get("bad", 0) + 1
            s["box"] = 1
            s["due"] = time.time() + DAY - 3600
        s["last"] = time.time()
        _save(cid, d)
        return s


def add_time(cid: str, sec: float):
    with _LOCK:
        d = _st(cid)
        day = time.strftime("%Y-%m-%d")
        d["minutes"][day] = round(d["minutes"].get(day, 0) + max(0, min(120, sec)) / 60, 2)
        for k in sorted(d["minutes"])[:-90]:
            d["minutes"].pop(k, None)
        _save(cid, d)
        return d["minutes"][day]


# ---------------------------------------------------------------- экраны

def home(child: dict) -> dict:
    cid = child["id"]
    d = _st(cid)
    cur = current_unit(d)
    units = []
    for u in COURSE:
        us = d["units"].get(str(u["n"]), {})
        units.append({"n": u["n"], "title": u["title"], "en": u["en"], "emoji": u["emoji"],
                      "status": us.get("status") or ("current" if u["n"] == cur else "locked" if u["n"] > cur else "open"),
                      "stars": us.get("stars", 0)})
    learned = sum(1 for s in d["words"].values() if s.get("box", 0) >= 3)
    learning = sum(1 for s in d["words"].values() if 0 < s.get("box", 0) < 3)
    last_test = d["tests"][-1]["t"] if d["tests"] else 0
    test_due = bool(d["words"]) and (d["lessons_since_test"] >= 3 or (last_test and time.time() - last_test > 7 * DAY))
    tr = track(child)
    return {"track": tr, "unit": cur, "units": units, "learned": learned, "learning": learning,
            "due": len(due_words(d, 99)), "today_min": round(d["minutes"].get(time.strftime("%Y-%m-%d"), 0), 1),
            "goal_min": GOAL_MIN, "test_due": test_due, "placement": tr == "teen" and not d.get("placement"),
            "tests": d["tests"][-3:]}


def _options(en: str, pool: list, n: int = 4) -> list:
    others = list(dict.fromkeys(w for w in pool if w != en and w in WORDS))
    random.shuffle(others)
    if len(others) < n - 1:                      # мало знакомых слов — добираем из того же урока и соседних
        u = WORDS[en]["unit"]
        extra = [w for w in WORDS if w != en and w not in others and abs(WORDS[w]["unit"] - u) <= 1]
        random.shuffle(extra)
        others += extra
    opts = [en] + others[:n - 1]
    random.shuffle(opts)
    return opts


def _opt(item: dict) -> dict:
    """Картинка и перевод для каждого варианта ответа (чтобы на экране были картинки, а не подсказки-слова)."""
    item["opt"] = {o: {"en": o, "pic": WORDS[o]["pic"], "ru": WORDS[o]["ru"]} for o in item.get("options") or [] if o in WORDS}
    return item


def lesson(child: dict, n: int, usage=None) -> dict:
    u = BY_N.get(n) or BY_N[1]
    cid = child["id"]
    d = _st(cid)
    pool = list(WORDS)
    review = [_opt(dict(WORDS[w], options=_options(w, [x for x in pool if WORDS[x]["unit"] <= max(n, 3)])))
              for w in due_words(d, 6) if WORDS[w]["unit"] != u["n"]]
    words = [_opt(dict(w, unit=u["n"], options=_options(w["en"], [x["en"] for x in u["words"]]))) for w in u["words"]]
    out = {"unit": u["n"], "title": u["title"], "en": u["en"], "emoji": u["emoji"], "words": words,
           "phrases": u["phrases"], "review": review, "track": track(child)}
    if out["track"] == "teen":
        out["grammar"] = grammar(u, child, usage)
    return out


def lesson_done(child: dict, n: int, score: float) -> dict:
    cid = child["id"]
    with _LOCK:
        d = _st(cid)
        stars = 3 if score >= 0.9 else 2 if score >= 0.7 else 1
        old = d["units"].get(str(n), {})
        d["units"][str(n)] = {"status": "done", "stars": max(stars, old.get("stars", 0)), "t": time.time(),
                              "score": round(score, 2), "times": old.get("times", 0) + 1}
        d["lessons_since_test"] = d.get("lessons_since_test", 0) + (0 if old.get("status") == "done" else 1)
        _save(cid, d)
    return {"stars": stars, "next": current_unit(_st(cid))}


def review_set(child: dict, limit: int = 12) -> list:
    d = _st(child["id"])
    pool = [w for w in d["words"] if w in WORDS] or list(WORDS)[:16]
    return [_opt(dict(WORDS[w], options=_options(w, pool))) for w in due_words(d, limit)]


def test_set(child: dict, n: int = 12) -> list:
    d = _st(child["id"])
    known = [w for w in d["words"] if w in WORDS]
    if not known:
        return []
    weights = [1 + d["words"][w].get("bad", 0) * 2 + (3 if d["words"][w].get("box", 0) < 3 else 0) for w in known]
    pick = []
    for _ in range(min(n, len(known))):
        w = random.choices(known, weights=weights)[0]
        i = known.index(w)
        pick.append(w)
        known.pop(i)
        weights.pop(i)
    pool = [w for w in _st(child["id"])["words"] if w in WORDS]
    kinds = ["listen", "ru2en", "en2ru", "spell"]
    return [_opt(dict(WORDS[w], kind=kinds[i % 4], options=_options(w, pool))) for i, w in enumerate(pick)]


def test_done(child: dict, ok: int, total: int, wrong: list, kind: str = "test") -> dict:
    cid = child["id"]
    with _LOCK:
        d = _st(cid)
        rec = {"t": time.time(), "ok": int(ok), "total": int(total), "wrong": [str(w) for w in wrong][:20], "kind": kind}
        d["tests"] = (d["tests"] + [rec])[-50:]
        if kind == "test":
            d["lessons_since_test"] = 0
        _save(cid, d)
    return rec


def placement_set() -> list:
    """Проверка уровня: по 2 слова из каждого урока, по-русски → выбрать английское."""
    out = []
    for u in COURSE:
        ws = random.sample(u["words"], 2)
        for w in ws:
            out.append(_opt(dict(w, unit=u["n"], options=_options(w["en"], [x["en"] for x in u["words"]] +
                                                                   [x["en"] for x in random.choice(COURSE)["words"]]))))
    return out


def placement_done(child: dict, per_unit: dict) -> dict:
    """per_unit: {урок: сколько из 2 верно}. Уроки, где оба верно (и все предыдущие хотя бы наполовину) — «знает»."""
    cid = child["id"]
    with _LOCK:
        d = _st(cid)
        known = []
        for u in COURSE:
            if int(per_unit.get(str(u["n"]), 0)) >= 2:
                known.append(u["n"])
                d["units"][str(u["n"])] = {"status": "known", "stars": 0, "t": time.time()}
                for w in u["words"]:
                    s = d["words"].setdefault(w["en"], {"box": 2, "ok": 0, "bad": 0, "t0": time.time()})
                    s["due"] = time.time() + DAY - 3600 + random.random() * 4 * DAY   # проверим в ближайшие дни
            else:
                break
        d["placement"] = {"t": time.time(), "per_unit": per_unit, "start": current_unit(d)}
        _save(cid, d)
    return {"known": known, "start": current_unit(_st(cid))}


def words_list(child: dict) -> list:
    d = _st(child["id"])
    out = []
    for en, s in d["words"].items():
        if en in WORDS:
            out.append(dict(WORDS[en], box=s.get("box", 0), ok=s.get("ok", 0), bad=s.get("bad", 0), due=s.get("due", 0)))
    out.sort(key=lambda w: (w["unit"], w["en"]))
    return out


# ---------------------------------------------------------------- грамматика для старшего (DeepSeek, один раз на урок)

GRAMMAR_PROMPT = """Ты — учитель английского для ученика {grade} класса из России с начальным уровнем.
Тема урока: «{title}» ({en}). Грамматика: {grammar}. Слова урока: {words}.
Объясни правило по-русски очень коротко и просто (2–4 предложения, без терминов, где можно), дай 3 примера на английском с переводом
(по словам урока), и 5 упражнений: выбрать правильный вариант из 3. Варианты — короткие (слово или 2–4 слова).
JSON: {{"rule":"…","examples":[{{"en":"…","ru":"…"}}],"exercises":[{{"q":"предложение с ___","options":["…","…","…"],"answer":"…","why":"коротко почему"}}]}}"""


def grammar(u: dict, child: dict, usage=None) -> dict | None:
    p = DATA / "english" / "grammar" / f"{u['n']}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    try:
        txt, _usage = tutor.ds_chat([{"role": "user", "content": GRAMMAR_PROMPT.format(
            grade=child.get("grade") or "7", title=u["title"], en=u["en"], grammar=u["grammar"],
            words=", ".join(w["en"] for w in u["words"]))}], "deepseek-v4-pro", json_mode=True, max_tokens=1400, temperature=0.3)
        if usage is not None:
            usage.add("deepseek-v4-pro", _usage, child["id"])
        g = tutor._json(txt)
        g["exercises"] = [e for e in g.get("exercises") or [] if e.get("answer") in (e.get("options") or [])][:6]
        if not g.get("rule") or not g["exercises"]:
            return None
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
        return g
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- для разговора по-английски и для папы

def speaking_context(child: dict, unit: int) -> str:
    d = _st(child["id"])
    u = BY_N.get(unit) or BY_N[current_unit(d)]
    known = [w for w, s in d["words"].items() if s.get("box", 0) >= 1 and w in WORDS]
    return (f"Урок {u['n']} «{u['en']}». Новые слова урока: {', '.join(w['en'] for w in u['words'])}. "
            f"Фразы: {'; '.join(p['en'] for p in u['phrases'])}. Уже знакомые слова: {', '.join(known[:80]) or '—'}.")


def summary(child: dict) -> dict:
    d = _st(child["id"])
    h = home(child)
    hard = sorted(((w, s) for w, s in d["words"].items() if s.get("bad", 0) and w in WORDS),
                  key=lambda x: -x[1]["bad"])[:8]
    week = sum(v for k, v in d["minutes"].items()
               if k >= time.strftime("%Y-%m-%d", time.localtime(time.time() - 6 * DAY)))
    return {"track": h["track"], "unit": h["unit"], "units_total": len(COURSE),
            "done": sum(1 for u in h["units"] if u["status"] in ("done", "known")),
            "learned": h["learned"], "learning": h["learning"], "due": h["due"],
            "hard": [f"{w} ({WORDS[w]['ru']})" for w, _ in hard], "tests": d["tests"][-5:],
            "today_min": h["today_min"], "week_min": round(week), "placement": d.get("placement")}
