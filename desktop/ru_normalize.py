"""Подготовка текста к офлайн-озвучке (Silero, Piper): цифры, деньги, даты, время, сокращения
и латиница → русские слова. Синтезаторы без интернета сами этого не умеют: цифры и латиницу они
пропускают или читают по буквам.

    normalize("Выручка 12 500 ₽, записей — 21, с 9:00 до 18:00") →
    "Выручка двенадцать тысяч пятьсот рублей, записей — двадцать одна, с девяти до восемнадцати"
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ числа
_U = {"m": ["ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]}
_U["f"] = ["ноль", "одна", "две"] + _U["m"][3:]
_U["n"] = ["ноль", "одно", "два"] + _U["m"][3:]
_TEENS = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
          "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"]
_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят",
         "восемьдесят", "девяносто"]
_HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот",
             "восемьсот", "девятьсот"]
_SCALES = [(10 ** 12, ("триллион", "триллиона", "триллионов"), "m"),
           (10 ** 9, ("миллиард", "миллиарда", "миллиардов"), "m"),
           (10 ** 6, ("миллион", "миллиона", "миллионов"), "m"),
           (10 ** 3, ("тысяча", "тысячи", "тысяч"), "f")]


def plural(n: int, forms) -> str:
    """forms = (1, 2–4, 5+): «1 рубль», «2 рубля», «5 рублей»."""
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return forms[2]
    return forms[0] if n % 10 == 1 else forms[1] if 2 <= n % 10 <= 4 else forms[2]


def _under_1000(n: int, g: str) -> list[str]:
    w = []
    if n >= 100:
        w.append(_HUNDREDS[n // 100])
        n %= 100
    if 10 <= n <= 19:
        w.append(_TEENS[n - 10])
    else:
        if n >= 20:
            w.append(_TENS[n // 10])
            n %= 10
        if n:
            w.append(_U[g][n])
    return w


def cardinal(n: int, g: str = "m") -> str:
    """Количественное числительное: cardinal(21, "f") → «двадцать одна»."""
    n = int(n)
    if n == 0:
        return "ноль"
    if n < 0:
        return "минус " + cardinal(-n, g)
    w = []
    for size, forms, sg in _SCALES:
        if n >= size:
            k = n // size
            if not (k == 1 and size == 1000):               # «тысяча двести», а не «одна тысяча двести»
                w += _under_1000(k, sg) if k < 1000 else [cardinal(k, sg)]
            w.append(plural(k, forms))
            n %= size
    w += _under_1000(n, g)
    return " ".join(w)


# родительный падеж — после «с», «до», «от», «около», «более»…
_GEN = {"ноль": "нуля", "один": "одного", "одна": "одной", "одно": "одного", "два": "двух", "две": "двух",
        "три": "трёх", "четыре": "четырёх", "пять": "пяти", "шесть": "шести", "семь": "семи",
        "восемь": "восьми", "девять": "девяти", "сорок": "сорока", "девяносто": "девяноста", "сто": "ста",
        "двести": "двухсот", "триста": "трёхсот", "четыреста": "четырёхсот", "тысяча": "тысячи",
        "тысячи": "тысяч", "миллион": "миллиона", "миллиона": "миллионов", "миллиард": "миллиарда",
        "миллиарда": "миллиардов"}
for _w in _TEENS + ["десять", "двадцать", "тридцать"]:
    _GEN[_w] = _w[:-1] + "и"
for _w in ("пятьдесят", "шестьдесят", "семьдесят", "восемьдесят"):
    _GEN[_w] = _w[:-6].replace("ь", "") + "идесяти"           # пятьдесят → пятидесяти
for _w in ("пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"):
    _GEN[_w] = _w[:-4].replace("ь", "") + "исот"              # пятьсот → пятисот
_GEN["восемьдесят"], _GEN["восемьсот"] = "восьмидесяти", "восьмисот"


def genitive(words: str) -> str:
    return " ".join(_GEN.get(w, w) for w in words.split())


# порядковые: основа + тип склонения
_ORD_U = ["нулев", "перв", "втор", "трет", "четвёрт", "пят", "шест", "седьм", "восьм", "девят"]
_ORD_TEENS = ["десят", "одиннадцат", "двенадцат", "тринадцат", "четырнадцат", "пятнадцат",
              "шестнадцат", "семнадцат", "восемнадцат", "девятнадцат"]
_ORD_TENS = ["", "", "двадцат", "тридцат", "сороков", "пятидесят", "шестидесят", "семидесят",
             "восьмидесят", "девяност"]
_ORD_HUNDREDS = ["", "сот", "двухсот", "трёхсот", "четырёхсот", "пятисот", "шестисот", "семисот",
                 "восьмисот", "девятисот"]
_ORD_KILO = {1: "", 2: "двух", 3: "трёх", 4: "четырёх", 5: "пяти", 6: "шести", 7: "семи", 8: "восьми",
             9: "девяти", 10: "десяти"}
_STRESSED = {"втор", "шест", "седьм", "восьм", "сороков", "нулев"}
_END = {  # окончания прилагательного: (род, падеж)
    ("m", "nom"): "ый", ("m", "gen"): "ого", ("m", "dat"): "ому", ("m", "acc"): "ый", ("m", "ins"): "ым",
    ("m", "pre"): "ом", ("n", "nom"): "ое", ("n", "gen"): "ого", ("n", "dat"): "ому", ("n", "acc"): "ое",
    ("n", "ins"): "ым", ("n", "pre"): "ом", ("f", "nom"): "ая", ("f", "gen"): "ой", ("f", "dat"): "ой",
    ("f", "acc"): "ую", ("f", "ins"): "ой", ("f", "pre"): "ой", ("p", "nom"): "ые", ("p", "gen"): "ых",
    ("p", "dat"): "ым", ("p", "acc"): "ые", ("p", "ins"): "ыми", ("p", "pre"): "ых"}
_END3 = {  # «третий»
    ("m", "nom"): "ий", ("m", "gen"): "ьего", ("m", "dat"): "ьему", ("m", "acc"): "ий", ("m", "ins"): "ьим",
    ("m", "pre"): "ьем", ("n", "nom"): "ье", ("n", "gen"): "ьего", ("n", "dat"): "ьему", ("n", "acc"): "ье",
    ("n", "ins"): "ьим", ("n", "pre"): "ьем", ("f", "nom"): "ья", ("f", "gen"): "ьей", ("f", "dat"): "ьей",
    ("f", "acc"): "ью", ("f", "ins"): "ьей", ("f", "pre"): "ьей", ("p", "nom"): "ьи", ("p", "gen"): "ьих",
    ("p", "dat"): "ьим", ("p", "acc"): "ьи", ("p", "ins"): "ьими", ("p", "pre"): "ьих"}


def _ord_word(stem: str, g: str, case: str) -> str:
    if stem == "трет":
        return stem + _END3[(g, case)]
    end = _END[(g, case)]
    if stem in _STRESSED and end == "ый":
        end = "ой"
    return stem + end


def ordinal(n: int, g: str = "m", case: str = "nom") -> str:
    """Порядковое: ordinal(2026, "m", "pre") → «две тысячи двадцать шестом»."""
    n = int(n)
    if n < 0:
        return "минус " + ordinal(-n, g, case)
    if n == 0:
        return _ord_word("нулев", g, case)
    head, rest = n - n % 1000, n % 1000
    if rest == 0:                                           # 1000, 2000, 2000000
        k = n // 1000
        if k in _ORD_KILO:
            return _ord_word(_ORD_KILO[k] + "тысячн", g, case)
        if n % 10 ** 6 == 0 and n // 10 ** 6 == 1:
            return _ord_word("миллионн", g, case)
        return cardinal(n)
    words = [cardinal(head)] if head else []
    h, r = rest // 100, rest % 100
    if r == 0:
        return " ".join(words + [_ord_word(_ORD_HUNDREDS[h], g, case)])
    if h:
        words.append(_HUNDREDS[h])
    if r < 10:
        words.append(_ord_word(_ORD_U[r], g, case))
    elif r < 20:
        words.append(_ord_word(_ORD_TEENS[r - 10], g, case))
    elif r % 10 == 0:
        words.append(_ord_word(_ORD_TENS[r // 10], g, case))
    else:
        words += [_TENS[r // 10], _ord_word(_ORD_U[r % 10], g, case)]
    return " ".join(words)


def decimal(int_part: int, frac: str, g: str = "f") -> str:
    """3,5 → «три с половиной»; 0,75 → «ноль целых семьдесят пять сотых»."""
    frac = frac[:3].rstrip("0")
    if not frac:
        return cardinal(int_part, g)
    if frac == "5":
        return (cardinal(int_part, g) if int_part else "ноль целых пять десятых") + \
            (" с половиной" if int_part else "")
    whole = cardinal(int_part, "f") + " " + plural(int_part, ("целая", "целых", "целых"))
    den = {1: ("десятая", "десятых", "десятых"), 2: ("сотая", "сотых", "сотых"),
           3: ("тысячная", "тысячных", "тысячных")}[len(frac)]
    k = int(frac)
    return f"{whole} {cardinal(k, 'f')} {plural(k, den)}"


# ------------------------------------------------------------------ род по следующему слову
_FEM_SOFT = {"запись", "записей", "ночь", "дверь", "мебель", "модель", "цель", "очередь", "часть", "вещь",
             "площадь", "прибыль", "боль", "кровь", "соль", "сеть", "роль", "связь", "жизнь", "смерть",
             "мысль", "печь", "пыль", "речь", "тетрадь", "ступень", "степень", "постель", "неделя"}


def _gender_of(word: str, n: int) -> str:
    w = (word or "").lower().strip("«»\"'()")
    if not re.match(r"[а-яё]", w):
        return "m"
    last = abs(n) % 10
    if 11 <= abs(n) % 100 <= 14 or last == 0 or last >= 5:
        return "m"                                   # «пять записей» — род неважен
    if last == 1:
        if w in _FEM_SOFT or re.search(r"(?:ость|есть|[жшчщ]ь)$", w):
            return "f"
        if re.search(r"[ая]$", w) and w not in ("папа", "дядя", "мужчина"):
            return "f"
        if re.search(r"[оеё]$", w):
            return "n"
        return "m"
    # 2–4: «две записи», «две минуты», но «два врача», «два сообщения»
    if re.search(r"[ыи]$", w) and w not in ("дни", "часы"):
        return "f"
    return "m"


# ------------------------------------------------------------------ единицы и валюты
# сокращение → (формы 1/2/5, род)
UNITS = {
    "₽": (("рубль", "рубля", "рублей"), "m"), "руб": (("рубль", "рубля", "рублей"), "m"),
    "р": (("рубль", "рубля", "рублей"), "m"), "коп": (("копейка", "копейки", "копеек"), "f"),
    "$": (("доллар", "доллара", "долларов"), "m"), "usd": (("доллар", "доллара", "долларов"), "m"),
    "€": (("евро", "евро", "евро"), "m"), "eur": (("евро", "евро", "евро"), "m"),
    "%": (("процент", "процента", "процентов"), "m"),
    "шт": (("штука", "штуки", "штук"), "f"), "мин": (("минута", "минуты", "минут"), "f"),
    "сек": (("секунда", "секунды", "секунд"), "f"), "ч": (("час", "часа", "часов"), "m"),
    "км": (("километр", "километра", "километров"), "m"), "м": (("метр", "метра", "метров"), "m"),
    "см": (("сантиметр", "сантиметра", "сантиметров"), "m"), "мм": (("миллиметр", "миллиметра", "миллиметров"), "m"),
    "кг": (("килограмм", "килограмма", "килограммов"), "m"), "мг": (("миллиграмм", "миллиграмма", "миллиграммов"), "m"),
    "мл": (("миллилитр", "миллилитра", "миллилитров"), "m"),
    "гб": (("гигабайт", "гигабайта", "гигабайт"), "m"), "gb": (("гигабайт", "гигабайта", "гигабайт"), "m"),
    "мб": (("мегабайт", "мегабайта", "мегабайт"), "m"), "mb": (("мегабайт", "мегабайта", "мегабайт"), "m"),
    "тб": (("терабайт", "терабайта", "терабайт"), "m"), "tb": (("терабайт", "терабайта", "терабайт"), "m"),
    "кб": (("килобайт", "килобайта", "килобайт"), "m"),
    "гц": (("герц", "герца", "герц"), "m"), "квт": (("киловатт", "киловатта", "киловатт"), "m"),
    "вт": (("ватт", "ватта", "ватт"), "m"), "°c": (("градус", "градуса", "градусов"), "m"),
    "°": (("градус", "градуса", "градусов"), "m"), "мес": (("месяц", "месяца", "месяцев"), "m"),
    "мбит/с": (("мегабит в секунду", "мегабита в секунду", "мегабит в секунду"), "m"),
    "м/с": (("метр в секунду", "метра в секунду", "метров в секунду"), "m"),
    "км/ч": (("километр в час", "километра в час", "километров в час"), "m"),
}
SCALE = {"тыс": (("тысяча", "тысячи", "тысяч"), "f"), "млн": (("миллион", "миллиона", "миллионов"), "m"),
         "млрд": (("миллиард", "миллиарда", "миллиардов"), "m"), "трлн": (("триллион", "триллиона", "триллионов"), "m")}

_SP = r"[   ]"
NUM = rf"\d{{1,3}}(?:{_SP}\d{{3}})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_UNIT_KEYS = sorted(UNITS, key=len, reverse=True)
_UNIT_RE = "|".join(re.escape(u) for u in _UNIT_KEYS)
_PREP_GEN = r"(?:с|со|до|от|около|более|менее|больше|меньше|свыше|после|из|без|для|кроме|порядка|из-за)"

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]


def _num_parts(s: str) -> tuple[int, str]:
    s = re.sub(_SP, "", s)
    m = re.fullmatch(r"(\d+)(?:[.,](\d+))?", s)
    return int(m.group(1)), (m.group(2) or "")


def _say_amount(num: str, scale: str | None, unit: str | None, gen: bool = False) -> str:
    n, frac = _num_parts(num)
    out = []
    sc = SCALE.get((scale or "").lower().rstrip("."))
    un = UNITS.get((unit or "").lower().rstrip(".")) if unit else None
    if un and unit and unit.lower().rstrip(".") in ("р", "руб", "₽") and len(frac) == 2 and not sc:
        kop = int(frac)                                      # 1 234,50 ₽ → рубли и копейки
        s = f"{cardinal(n)} {plural(n, un[0])}"
        if kop:
            s += f" {cardinal(kop, 'f')} {plural(kop, ('копейка', 'копейки', 'копеек'))}"
        return s
    if sc:
        g = sc[1]
        if frac.rstrip("0"):
            out.append(decimal(n, frac, g) + " " + sc[0][1])
        else:
            out.append(cardinal(n, g) + " " + plural(n, sc[0]))
        if un:
            out.append(un[0][2])                             # «тысяч рублей» — всегда мн. ч.
        return " ".join(out)
    g = un[1] if un else "m"
    if frac.rstrip("0"):
        s = decimal(n, frac, g)
        return s + (" " + un[0][1] if un else "")
    s = cardinal(n, g)
    if gen:
        s = genitive(s)
    return s + (" " + plural(n, un[0]) if un else "")


# ------------------------------------------------------------------ латиница и сокращения
WORDS = {
    "jarvis": "Джарвис", "claude": "Клод", "anthropic": "Антропик", "yandex": "Яндекс", "google": "Гугл",
    "telegram": "Телеграм", "whatsapp": "Ватсап", "youtube": "Ютуб", "windows": "Виндоус",
    "microsoft": "Майкрософт", "wi-fi": "вай-фай", "wifi": "вай-фай", "ok": "окей", "okay": "окей",
    "iphone": "айфон", "android": "андроид", "apple": "эппл", "synology": "Синолоджи", "email": "имейл", "e-mail": "имейл", "deepseek": "Дипсик", "chatgpt": "чат джи пи ти", "piper": "Пайпер",
    "silero": "Силеро", "speechkit": "спичкит", "online": "онлайн", "offline": "офлайн", "excel": "эксель",
    "word": "ворд", "zoom": "зум", "gmail": "джимейл", "yougile": "Югайл", "github": "гитхаб",
    "flutter": "флаттер", "python": "пайтон", "xiaomi": "Сяоми", "samsung": "Самсунг", "rostelecom": "Ростелеком",
    "spacecore": "спейскор", "termius": "термиус", "rudesktop": "рудесктоп", "hiddify": "хиддифай",
    "chrome": "хром", "smart": "смарт", "home": "хоум", "assistant": "ассистент", "app": "эпп", "bot": "бот",
    "login": "логин", "online-запись": "онлайн-запись", "wildberries": "вайлдберриз", "ozon": "озон",
    "avito": "авито", "iphone's": "айфоны", "mac": "мак", "macbook": "макбук", "ipad": "айпад",
    "tv": "ти ви", "pdf": "пэ дэ эф", "sms": "эс эм эс", "usb": "ю эс би", "vpn": "ви пи эн", "smarttv": "смарт ти ви", "patchwall": "патчвол", "myray": "майрэй", "irys": "айрис",
    "it": "ай ти", "id": "ай ди", "pro": "про",
    "plus": "плюс", "max": "макс", "mini": "мини", "news": "ньюс", "and": "энд", "the": "зе",
}
ABBR = {  # готовые сокращения (точки уже учтены)
    "т.е.": "то есть", "т. е.": "то есть", "т.к.": "так как", "т. к.": "так как", "т.д.": "так далее",
    "т. д.": "так далее", "т.п.": "тому подобное", "т. п.": "тому подобное", "т.ч.": "том числе",
    "т. ч.": "том числе", "др.": "другие", "пр.": "прочее", "ул.": "улица", "пр-т": "проспект",
    "просп.": "проспект", "д.": "дом", "кв.": "квартира", "им.": "имени", "см.": "смотрите", "напр.": "например",
    "г-н": "господин", "г-жа": "госпожа", "тел.": "телефон", "руб.": "рублей", "коп.": "копеек",
    "тыс.": "тысяч", "млн": "миллионов", "млрд": "миллиардов", "мин.": "минут", "сек.": "секунд",
    "ч.": "часов", "шт.": "штук", "стр.": "страница", "обл.": "область", "р-н": "район",
}
RU_LETTERS = {"а": "а", "б": "бэ", "в": "вэ", "г": "гэ", "д": "дэ", "е": "е", "ё": "ё", "ж": "жэ", "з": "зэ",
              "и": "и", "й": "и краткое", "к": "ка", "л": "эль", "м": "эм", "н": "эн", "о": "о", "п": "пэ",
              "р": "эр", "с": "эс", "т": "тэ", "у": "у", "ф": "эф", "х": "ха", "ц": "цэ", "ч": "чэ", "ш": "ша",
              "щ": "ща", "ъ": "твёрдый знак", "ы": "ы", "ь": "мягкий знак", "э": "э", "ю": "ю", "я": "я"}
EN_LETTERS = {"a": "эй", "b": "би", "c": "си", "d": "ди", "e": "и", "f": "эф", "g": "джи", "h": "эйч",
              "i": "ай", "j": "джей", "k": "кей", "l": "эл", "m": "эм", "n": "эн", "o": "оу", "p": "пи",
              "q": "кью", "r": "ар", "s": "эс", "t": "ти", "u": "ю", "v": "ви", "w": "дабл ю", "x": "икс",
              "y": "уай", "z": "зед"}
CAPS_WORDS = {"ДА", "НЕТ", "ВСЁ", "ВСЕ", "ОНА", "ОНИ", "ЭТО", "ТАК", "ВОТ", "ЕЩЁ", "УЖЕ", "НЕ", "НО", "И", "А",
              "В", "С", "К", "О", "У", "Я", "МЫ", "ВЫ", "ТЫ", "ОН", "КАК", "ГДЕ", "КТО", "ЧТО", "ВАС", "НАС", "ВАМ",
              "ВУЗ", "ЗАГС", "ГОСТ", "СНИЛС", "НАТО", "ООН", "ВАЖНО"}
_VOW = set("аеёиоуыэюя")

_TRANSLIT = [("tion", "шн"), ("sch", "ск"), ("sh", "ш"), ("ch", "ч"), ("th", "т"), ("ph", "ф"), ("oo", "у"),
             ("ee", "и"), ("ea", "и"), ("ck", "к"), ("qu", "кв"), ("kh", "х"), ("zh", "ж"), ("ts", "ц"),
             ("ya", "я"), ("yu", "ю"), ("yo", "ё"), ("ou", "ау"), ("ow", "оу"), ("ay", "ей"), ("ey", "ей"),
             ("oy", "ой"), ("igh", "ай"), ("x", "кс"), ("j", "дж"), ("w", "в"), ("q", "к"), ("a", "а"),
             ("b", "б"), ("d", "д"), ("e", "е"), ("f", "ф"), ("g", "г"), ("h", "х"), ("i", "и"), ("k", "к"),
             ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"), ("p", "п"), ("r", "р"), ("s", "с"), ("t", "т"),
             ("u", "у"), ("v", "в"), ("y", "и"), ("z", "з")]


def translit(word: str) -> str:
    w = word.lower()
    if len(w) > 3 and w.endswith("e") and w[-2] not in "aeiouy":
        w = w[:-1]                                           # немая «e»: «home» → «хом»
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k")
    out, i = "", 0
    while i < len(w):
        for a, b in _TRANSLIT:
            if w.startswith(a, i):
                out += b
                i += len(a)
                break
        else:
            out += w[i] if w[i] in "-'" else ""
            i += 1
    return out.replace("'", "")


def _spell(word: str, table: dict) -> str:
    return " ".join(table.get(ch, ch) for ch in word.lower())


# ------------------------------------------------------------------ главное
def _wrap(f):
    return lambda m: (m.group("pre") or "") + f(m)


def normalize(text: str) -> str:
    t = text or ""
    # разметка и значки
    t = re.sub(r"\*\*|__|`+|^#+\s*|^\s*[-•*]\s+", " ", t, flags=re.M)
    t = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️‍]", " ", t)
    t = t.replace("ё", "ё").replace("‑", "-")
    # 1С
    t = re.sub(r"(?<!\w)1[СсCc](?!\w)", "один эс", t)
    # телефоны: +7 (343) 123-45-67
    def phone(m):
        groups = re.findall(r"\d+", m.group(0))
        lead = "плюс семь" if m.group(0).lstrip().startswith("+") else "восемь"
        rest = groups[1:]
        said = [(" ".join("ноль" for _ in range(len(g) - len(g.lstrip("0")))) + " " +
                 (cardinal(int(g)) if g.lstrip("0") else "")).strip() for g in rest]
        return lead + ", " + ", ".join(said)
    t = re.sub(r"(?:\+7|(?<!\d)8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)", phone, t)

    # даты 11.11.2026 и 11.11
    def date_full(m):
        d, mo = int(m.group("d")), int(m.group("mo"))
        y = m.group("y")
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m.group(0)[len(m.group("pre") or ""):]
        case = "gen" if m.group("pre") and re.search(_PREP_GEN + r"\s*$", m.group("pre"), re.I) else "nom"
        s = f"{ordinal(d, 'n', case)} {MONTHS[mo - 1]}"
        if y:
            yy = int(y) + (2000 if len(y) == 2 else 0)
            s += f" {ordinal(yy, 'm', 'gen')} года"
        return s
    t = re.sub(r"(?P<pre>(?<!\w)\w+\s+)?(?<![\d.,])(?P<d>\d{1,2})\.(?P<mo>\d{1,2})(?:\.(?P<y>\d{4}|\d{2}))?(?![\d]|\.\d)",
               lambda m: (m.group("pre") or "") + date_full(m), t)

    # время 14:30
    def clock(m):
        h, mi = int(m.group(2)), int(m.group(3))
        if h > 24 or mi > 59:
            return m.group(0)
        pre = m.group(1) or ""
        gen = bool(re.search(r"(?:^|\s)" + _PREP_GEN + r"\s+$", pre, re.I))
        hs = genitive(cardinal(h)) if gen else cardinal(h)
        if mi == 0:
            ms = "" if gen else (" " + plural(h, ("час", "часа", "часов")) if pre.strip() else " ноль ноль")
        elif mi < 10:
            ms = " ноль " + (genitive(cardinal(mi)) if gen else cardinal(mi))
        else:
            ms = " " + (genitive(cardinal(mi, "f")) if gen else cardinal(mi, "f"))
        return pre + hs + ms
    t = re.sub(r"((?:^|(?<=\s)|(?<=[(«\"]))(?:\w+\s+)?)??(?<!\d)(\d{1,2}):(\d{2})(?!\d)", clock, t)

    # годы: 2026 г. / 2026 год / в 2026 году
    def year(m):
        y = int(m.group(1))
        word = (m.group(2) or "").lower()
        case = {"год": "nom", "года": "gen", "году": "pre", "годом": "ins", "г.": "gen", "г": "gen",
                "гг.": "gen"}.get(word, "gen")
        noun = {"nom": "год", "gen": "года", "pre": "году", "ins": "годом"}[case]
        tail = m.string[m.end():]
        dot = "." if word.endswith(".") and (not tail.strip() or re.match(r"\s+[А-ЯЁA-Z]", tail)) else ""
        return f"{ordinal(y, 'm', case)} {noun}{dot}"
    t = re.sub(r"(?<!\d)(\d{4})\s*(год|года|году|годом|гг\.|г\.|г)(?![а-яё])", year, t, flags=re.I)

    # 11 ноября
    def day_month(m):
        pre = m.group("pre") or ""
        case = "gen"
        if re.search(r"(?:^|\s)(?:сегодня|завтра|вчера|послезавтра|на|по)\s+$", pre, re.I) or not pre.strip():
            case = "nom"
        return pre + ordinal(int(m.group(2)), "n", case) + " " + m.group(3)
    t = re.sub(r"(?P<pre>(?:^|(?<=\s))(?:\w+\s+)?)??(?<!\d)(\d{1,2})\s+(" + "|".join(MONTHS) + r")",
               day_month, t, flags=re.I)

    # 5-й, 2-го, в 90-х
    def ord_suffix(m):
        n, suf = int(m.group(1)), m.group(2).lower()
        g, case = {"й": ("m", "nom"), "ый": ("m", "nom"), "ой": ("m", "nom"), "ий": ("m", "nom"),
                   "го": ("m", "gen"), "ого": ("m", "gen"), "му": ("m", "dat"), "ому": ("m", "dat"),
                   "м": ("m", "pre"), "ом": ("m", "pre"), "ым": ("m", "ins"), "я": ("f", "nom"),
                   "ая": ("f", "nom"), "ю": ("f", "acc"), "ую": ("f", "acc"), "е": ("n", "nom"),
                   "ое": ("n", "nom"), "х": ("p", "pre"), "ых": ("p", "pre"), "ми": ("p", "ins"),
                   "ые": ("p", "nom")}.get(suf, ("m", "nom"))
        return ordinal(n, g, case)
    t = re.sub(r"(?<!\d)(\d+)-(й|ый|ой|ий|го|ого|му|ому|м|ом|ым|я|ая|ю|ую|е|ое|х|ых|ми|ые)(?![а-яё])",
               ord_suffix, t, flags=re.I)

    t = re.sub(r"(?<!\d)24/7(?!\d)", "двадцать четыре на семь", t)
    # № 5
    t = re.sub(r"№\s*", "номер ", t)
    # $100, €50
    t = re.sub(r"([$€])\s?(" + NUM + r")", r"\2 \1", t)
    # диапазоны 10–15 → «десять — пятнадцать»
    t = re.sub(r"(\d)\s?[–—-]\s?(\d)", r"\1 — \2", t)

    # суммы и единицы: 12 500 ₽, 12,5 тыс. руб., 15%, 2 кг
    amount = re.compile(r"(?P<pre>(?:^|(?<=[\s(«\"]))(?:" + _PREP_GEN + r"\s+)?)?"
                        r"(?<![\w.,])(?P<minus>[-−]\s?)?(?P<num>" + NUM + r")"
                        r"(?:\s?(?P<scale>тыс|млн|млрд|трлн)\.?)?"
                        r"(?:\s?(?P<unit>" + _UNIT_RE + r"))?(?P<dot>\.)?(?![\w/])", re.I)

    def amt(m):
        pre, num, scale, unit = m.group("pre") or "", m.group("num"), m.group("scale"), m.group("unit")
        gen = bool(pre.strip()) and not unit and not scale
        tail = t[m.end():]
        if not unit and not scale:
            n, frac = _num_parts(num)
            if frac.rstrip("0"):
                s = decimal(n, frac, "f")
            else:
                nxt = re.match(r"\s*([а-яёА-ЯЁ]+)", tail)
                prv = re.search(r"([а-яёА-ЯЁ]+)[\s:—–-]*$", t[:m.start("num")])
                word = nxt.group(1) if nxt else (prv.group(1) if prv else "")
                s = cardinal(n, _gender_of(word, n))
                if gen and not (nxt and re.search(r"(?:ами|ями|ой|ом|ем)$", nxt.group(1))):
                    s = genitive(s)
        else:
            s = _say_amount(num, scale, unit, gen)
        minus = "минус " if m.group("minus") else ""
        dot = ""
        if m.group("dot"):          # «руб.» — точка сокращения; конец предложения — оставляем точку
            abbr = (unit or "").lower() in ("руб", "р", "коп", "мин", "сек", "шт", "ч", "мес")
            if not abbr or not tail.strip() or re.match(r"\s+[А-ЯЁA-Z]", tail):
                dot = "."
        return pre + minus + s + dot
    t = amount.sub(amt, t)
    t = re.sub(r"(?<!\d)(\d+)(?!\d)", lambda m: cardinal(int(m.group(1))), t)   # что осталось

    # сокращения
    for k in sorted(ABBR, key=len, reverse=True):
        t = re.sub(r"(?<![\w.])" + re.escape(k) + (r"(?!\w)" if k[-1] == "." else r"(?![\w])"), ABBR[k], t,
                   flags=re.I)

    # латиница
    def latin(m):
        w = m.group(0)
        low = w.lower()
        if low in WORDS:
            return WORDS[low]
        if w.isupper() and len(w) <= 5 or not re.search(r"[aeiouy]", low):
            return _spell(w, EN_LETTERS)
        return translit(w)
    t = re.sub(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", latin, t)

    # аббревиатуры кириллицей: ООО, МРТ, КТ, СМС
    def caps(m):
        w = m.group(0)
        if w in CAPS_WORDS or w.replace("Ё", "Е") in CAPS_WORDS:
            return w.lower()
        if len(w) <= 3 or not (set(w.lower()) & _VOW):
            return _spell(w, RU_LETTERS)
        return w.lower() if len(w) > 5 else _spell(w, RU_LETTERS) if len(set(w.lower()) & _VOW) < 2 else w.lower()
    t = re.sub(r"(?<![а-яёА-ЯЁ])[А-ЯЁ]{2,}(?![а-яёА-ЯЁ])", caps, t)

    # знаки
    rep = {"&": " и ", "+": " плюс ", "=": " равно ", "≈": " примерно ", "~": " около ", "×": " на ",
           "→": " ", "←": " ", "•": " ", "|": ", ", "/": " ", "\\": " ", "_": " ", "#": " ", "^": " ",
           "<": " ", ">": " ", "@": " собака ", "°": " градусов", "%": " процентов", "$": " долларов",
           "€": " евро", "₽": " рублей", "\"": " "}
    t = "".join(rep.get(ch, ch) for ch in t)
    t = re.sub(r"[ \t  ]{2,}", " ", t)
    t = re.sub(r"\s+([,.!?:;…])", r"\1", t)
    return t.strip()


if __name__ == "__main__":
    import sys
    for line in sys.argv[1:] or [sys.stdin.read()]:
        print(normalize(line))
