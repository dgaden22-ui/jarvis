"""Какую запись включать: оригинал, а не ремикс/кавер (31.12). Только разбор текста — без сети и без звука.

Используют yamusic.py (выбор трека в Яндекс Музыке) и yt_play.py (выбор ролика на YouTube).
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

# другая версия песни: включаем, только если о ней попросили
_VARIANT = (r"ремикс\w*|ремих\w*|remix\w*|rmx|mix|микс|кавер\w*|cover\w*|караоке|karaoke|минус\w*|инструментал\w*|"
            r"instrumental|slowed|sped|speed up|nightcore|reverb|mashup|мэшап\w*|bootleg|phonk|фонк|"
            r"bass boost\w*|8d|ai|ии|suno|нейросет\w*|пародия|parody|перепел\w*|перепев\w*")
VARIANT_RE = re.compile(rf"(?<!\w)(?:{_VARIANT})(?!\w)", re.I)
LIVE_RE = re.compile(r"(?<!\w)(?:live|концерт\w*|вживую|акустик\w*|acoustic)(?!\w)", re.I)
# на YouTube ещё бывают разборы, уроки и нарезки
_NOISE_RE = re.compile(r"(?<!\w)(?:аккорд\w*|разбор\w*|урок\w*|на гитаре|на пианино|tutorial|реакция|reaction|shorts|"
                       r"куплет\w*|припев\w*|отрыв\w*|фрагмент\w*|cover\w*|играю|спел\w*|тизер|teaser|trailer|трейлер)(?!\w)", re.I)
# «без ремиксов», «не ремикс», «-remix» — это не просьба о ремиксе
_NEG_RE = re.compile(rf"(?:(?<!\w)(?:без|не|кроме|никаких|только не|no|not)\s+(?:\w+\s+)?|(?<!\w)-)(?:{_VARIANT})(?!\w)", re.I)
_ORIG_RE = re.compile(r"(?<!\w)(?:в )?(?:оригинал\w*|original)(?!\w)(?: (?:верси\w+|исполнени\w+|запис\w+))?", re.I)
_LEAD_RE = re.compile(r"^эт(?:а|у|от|и)\s+(?:(?:песн\w+|трек\w*|композици\w+)\s+)?", re.I)   # не трогаем «Песню о друге»
_OWN_MIX_RE = re.compile(r"(?<!\w)(?:original|radio|extended|album) mix(?!\w)", re.I)             # это сам оригинал
_FILLER = {"песня", "песню", "песни", "трек", "группа", "группы", "группу", "исполнитель", "исполнителя", "певец",
           "певца", "певица", "певицы", "эта", "эту", "от", "и", "the", "a", "feat", "ft"}
_SOUNDTRACK_RE = re.compile(r"(?<!\w)(?:из|саундтрек\w*|фильм\w*|сериал\w*|мульт\w*|игр[ыа]|ost)(?!\w)", re.I)


def clean(query: str) -> tuple[str, bool]:
    """Запрос для поиска без лишних слов и просили ли именно ремикс, кавер и т.п."""
    q = _NEG_RE.sub(" ", query or "")
    q = _ORIG_RE.sub(" ", q)
    q = re.sub(r"\s+", " ", q).strip(" ,.-—")
    q = _LEAD_RE.sub("", q).strip() or q
    return (q or (query or "").strip()), bool(VARIANT_RE.search(q))


def words(s: str) -> list[str]:
    return re.findall(r"\w+", (s or "").lower().replace("ё", "е"))


_LAT = str.maketrans({"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
                      "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
                      "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e",
                      "ю": "yu", "я": "ya"})


def _same(a: str, b: str) -> bool:
    """Одно слово с точностью до падежа и мелкой ошибки распознавания («муцураева» = «Муцураев»)."""
    if a == b:
        return True
    if min(len(a), len(b)) < 4:
        return False
    if a.isascii() != b.isascii():           # «Муцураев» = Mucuraev, «Иерусалим» = Jeruzalem
        a, b = a.translate(_LAT), b.translate(_LAT)
        return min(len(a), len(b)) >= 5 and SequenceMatcher(None, a, b).ratio() >= 0.65
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def rest(what: list[str], where: list[str]) -> list[str]:
    """Слова из what, которых нет в where."""
    return [w for w in what if not any(_same(w, x) for x in where)]


def is_variant(title: str) -> bool:
    return bool(VARIANT_RE.search(_OWN_MIX_RE.sub(" ", title or "")))


def base(title: str) -> list[str]:
    """Слова названия без скобок: «Погасли свечи (Remix)» → погасли, свечи."""
    short = re.sub(r"[(\[].*?[)\]]", " ", title or "")
    return words(VARIANT_RE.sub(" ", short)) or words(title)


def wrong_artist(query: str, track: dict, artists: list[str]) -> bool:
    """Название то, а поёт другой: в запросе назван известный исполнитель, но у трека его нет (чужой кавер).
    artists — исполнители, которых поиск нашёл по этому же запросу (без них не судим: лишнее слово — ещё не имя)."""
    if _SOUNDTRACK_RE.search(query):
        return False
    q = [w for w in words(query) if w not in _FILLER]
    title = base(track.get("title", ""))
    if rest(title, q):                       # название в запросе не названо — это просьба другого рода
        return False
    left = rest(q, title)
    who = words(track.get("artist", ""))
    if not left or len(rest(left, who)) < len(left):
        return False
    cyr = bool(re.search(r"[а-я]", " ".join(left)))
    if who and cyr != bool(re.search(r"[а-я]", " ".join(who))):
        return False                         # «квин» и Queen — по буквам не сравнить, верим поиску
    return any(words(a) and not rest(left, words(a)) for a in artists)


_ANY_SONG = {"лучшее", "лучшие", "хит", "хиты", "новое", "новые", "новинки", "популярное", "популярные", "старые", "все",
             "музыка", "музыку", "подборка", "сборник", "альбом", "концерт", "что", "нибудь", "радио", "его", "ее", "из", "в", "на"}


def named_song(query: str, artist: str) -> bool:
    """В запросе кроме исполнителя названа песня («иерусалим тимура муцураева»), а поиск ответил самим исполнителем."""
    q = [w for w in words(query) if w not in _FILLER and w not in _ANY_SONG]
    left = rest(q, words(artist))
    return bool(left) and len(left) < len(q)     # имя не узнали («металлика» — Metallica) — верим поиску


def by_words(query: str, tracks: list[dict]) -> list[dict]:
    """Треки, где есть все слова запроса (название + исполнитель)."""
    q = [w for w in words(query) if w not in _FILLER]
    return [t for t in tracks if not rest(q, words(t.get("title", "")) + words(t.get("artist", "")))]


def pick_track(query: str, tracks: list[dict], artists: list[str], variant_ok: bool) -> tuple[dict | None, str]:
    """Лучший трек по порядку поиска: сначала студийный оригинал, потом концертный. (None, почему) — оригинала нет.
    Порядок поиска не меняем; пропускаем только ремиксы, каверы и чужих исполнителей."""
    if not tracks:
        return None, ""
    if variant_ok:
        return next((t for t in tracks if is_variant(t["title"])), tracks[0]), ""
    good = [t for t in tracks if not is_variant(t["title"]) and not wrong_artist(query, t, artists)]
    first = tracks[0]
    if good and good[0] is first and not LIVE_RE.search(first["title"]):
        return first, ""
    # первое место занял ремикс или кавер: замена годится, только если это та же песня
    need = base(first["title"])
    same = [t for t in good if not rest(need, base(t["title"])) and not rest(base(t["title"]), need)]
    # и тот же исполнитель: он назван в запросе или стоит у ремикса
    who = rest([w for w in words(query) if w not in _FILLER], need) + words(first.get("artist", ""))
    same = [t for t in same if not who or len(rest(who, words(t.get("artist", "")))) < len(who)]
    if same:
        return next((t for t in same if not LIVE_RE.search(t["title"])), same[0]), ""
    return None, "только ремикс" if is_variant(first["title"]) else "только в чужом исполнении"


def pick_video(query: str, items: list[dict], variant_ok: bool = False) -> dict | None:
    """Ролик с песней: [{"id", "title", "channel", "sec"}] в порядке выдачи. None — уверенного совпадения нет."""
    q = [w for w in words(query) if w not in _FILLER]
    best, top = None, 0.0
    for n, it in enumerate(items):
        title = it.get("title", "")
        if not q or not it.get("id") or _NOISE_RE.search(f"{title} {it.get('channel', '')}"):
            continue
        if is_variant(title) and not variant_ok:
            continue
        sec = it.get("sec") or 0
        if sec and sec < 60:                 # короткие ролики и отрывки
            continue
        found = 1 - len(rest(q, words(title) + words(it.get("channel", "")))) / len(q)
        if found < 0.7:
            continue
        # лишние слова в названии — чаще разговор о песне, а не она сама
        score = found * 10 - n * 0.2 - 0.2 * len(rest(base(title), q))
        if re.search(r"гитар|guitar", it.get("channel", ""), re.I):      # бывает и оригинал, но чаще перепевают
            score -= 1
        if variant_ok and is_variant(title):
            score += 3
        if LIVE_RE.search(title) and not LIVE_RE.search(query):
            score -= 2
        if 0 < sec < 120:                    # похоже на отрывок
            score -= 3
        if sec > 900:                        # сборник на час, а просили песню
            score -= 3
        if best is None or score > top:
            best, top = it, score
    return best
