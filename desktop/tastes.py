"""Вкусы и поправки пользователя для обычных команд (31.12.2026): «никогда не включай ремиксы» — сказал один раз, и всё.

Чем отличается от data/memory.json: там факты («любит рок»), их ИИ читает среди сотни других, а быстрые команды не видят
вовсе. Здесь короткие правила «как делать», и они действуют везде:
- мозг, поручения по расписанию и телефон — отдельным блоком перед фактами (brain._stamp), живой разговор — в live_setup,
  агент — в его фактах (agent._facts);
- быстрые команды — если правило касается команды, она уходит мозгу (Divert), остальные по-прежнему мгновенные;
- музыка — «стоп»-слова отсеивают треки кодом (yamusic), в том числе в «Моей волне», где мозг не участвует.

Запоминает умение plugins/taste.py по тегу мозга. Если мозг забыл поставить тег, а фраза явно про «всегда / никогда»,
правило выделяет запасной разбор (learn_later). Данные — data/tastes.json.
Откат: data/self_backups/20261231-tastes/.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import safe_io

FILE = Path(__file__).resolve().parent / "data" / "tastes.json"
LIMIT = 60
TOPICS = ("музыка", "видео", "дом", "погода", "ответы", "другое")
_LOCK = threading.RLock()
_TL = threading.local()

# К какой теме относится быстрая команда (имя умения)
SKILL_TOPIC = {"music": "музыка", "youtube": "видео", "smart_home": "дом", "tv": "дом", "scene": "дом", "weather": "погода"}
SECRET_RE = re.compile(r"(?i)парол|фраз\w* восстановлен|seed|recovery|мнемон|ключ\w* (?:api|доступа|восстановлен)|"
                       r"пин-?код|\bpin\b|cvv|номер\w* карт|токен|token|api[ _-]?key|sk-[a-z0-9]")
# Явно постоянная просьба: если мозг её не запомнил, разбираем сами
STRONG_RE = re.compile(r"\b(?:никогда|всегда|каждый раз|впредь|отныне|на будущее|по умолчанию|с этого момента|"
                       r"больше (?:так |мне |меня |никогда |это )*не|сколько раз (?:тебе )?(?:говорить|повторять)|"
                       r"(?:я )?(?:тебе )?(?:уже |же )+(?:говорил|сказал|просил)\w*)\b")
# Может быть и вкусом, и разовой просьбой — решает мозг, мы только подсказываем
WEAK_RE = re.compile(r"\b(?:не (?:включай|ставь|запускай|открывай|говори|называй|пиши|показывай|предлагай|спрашивай|читай|"
                     r"повторяй|используй|добавляй|обращайся|делай)|не (?:люблю|нравит\w+)|ненавижу|"
                     r"терпеть не могу|предпочитаю|раздража\w+|надоел\w*|запомни)\b")
_STOP = set("всегда никогда больше только если когда чтобы этот этого этом мной меня тебя тебе мне для при или как что "
            "включай включать включи включить выключай выключать выключи выключить ставь ставить поставь поставить "
            "делай делать сделай нужно надо можно нельзя пожалуйста джарвис правило вечером утром днем ночью сэр песню песни "
            "музыка музыку видео".split())


class Divert(Exception):
    """Быстрая команда попала под правило пользователя — её должен выполнить мозг."""


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-zа-я]+", " ", (text or "").lower().replace("ё", "е"))).strip()


def _stems(text: str) -> set[str]:
    return {w[:5] for w in norm(text).split() if len(w) >= 4 and w not in _STOP}


def _common(a: set[str], b: set[str]) -> int:
    """Сколько основ из a есть в b («свет» и «света» — одно и то же)."""
    return sum(1 for x in a if any(x.startswith(y) or y.startswith(x) for y in b))


# ------------------------------------------------------------------ хранение
def _load() -> list[dict]:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and x.get("text")] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    FILE.parent.mkdir(exist_ok=True)
    safe_io.write_json(FILE, items, indent=1)


def rules() -> list[dict]:
    with _LOCK:
        return _load()


def texts() -> list[str]:
    return [x["text"] for x in rules()]


def _words(v) -> list[str]:
    v = v if isinstance(v, list) else re.split(r"[,;]", str(v or ""))
    return list(dict.fromkeys(w for w in (norm(str(x))[:40] for x in v) if len(w) >= 3))[:12]


def add(text: str, topic: str = "", ban=None, words=None, src: str = "", origin: str = "") -> tuple[dict | None, str]:
    """Запомнить правило → (правило, ''), либо (None, причина отказа). Похожее старое правило заменяется новым."""
    text = re.sub(r"\s+", " ", re.sub(r"[\[\]<>|]+", " ", str(text or ""))).strip(" .")[:200]
    if len(text) < 4:
        return None, "Не понял, что запомнить."
    if SECRET_RE.search(text):
        return None, "Пароли и ключи я не запоминаю."
    topic = norm(topic)
    topic = topic if topic in TOPICS else "другое"
    x = {"text": text, "topic": topic, "ban": _words(ban) if topic == "музыка" else [], "words": _words(words),
         "src": src[:20], "from": re.sub(r"\s+", " ", origin or "")[:200], "ts": time.time()}
    with _LOCK:
        items = _load()
        me = _stems(text)
        same = next((i for i in items if norm(i["text"]) == norm(text) or (
            i.get("topic") == topic and me and (o := _stems(i["text"])) and
            min(_common(me, o), _common(o, me)) / max(len(me), len(o)) >= 0.75)), None)
        if same is None and len(items) >= LIMIT:
            return None, f"Правил уже {LIMIT}, сначала удалите лишние."
        x["id"] = same["id"] if same else max([int(i.get("id") or 0) for i in items] + [0]) + 1
        if same and topic == "музыка" and not x["ban"]:
            x["ban"] = same.get("ban") or []
        _save([x if i is same else i for i in items] if same else items + [x])
    return x, ""


def drop(rid: int) -> bool:
    with _LOCK:
        items = _load()
        left = [i for i in items if int(i.get("id") or 0) != int(rid)]
        if len(left) == len(items):
            return False
        _save(left)
    return True


def edit(rid: int, text: str) -> str:
    """Исправить текст правила. '' — готово, иначе причина отказа."""
    text = re.sub(r"\s+", " ", re.sub(r"[\[\]<>|]+", " ", text or "")).strip()[:200]
    if len(text) < 4:
        return "пусто"
    if SECRET_RE.search(text):
        return "похоже на пароль или ключ"
    with _LOCK:
        items = _load()
        x = next((i for i in items if int(i.get("id") or 0) == int(rid)), None)
        if not x:
            return "такого правила нет"
        if norm(x["text"]) != norm(text):              # стоп-слова относились к старому тексту: дальше решает мозг
            x.update(text=text, ban=[], words=[], ts=time.time())
        _save(items)
    return ""


def forget(query: str) -> list[str]:
    """Удалить правила, где есть все слова запроса. Возвращает удалённые тексты."""
    q = norm(query)
    with _LOCK:
        items = _load()
        if q in ("all", "все"):
            gone = items
        else:
            s = {w[:5] for w in q.split() if len(w) >= 3 and w not in ("про", "правило", "это")}
            gone = [i for i in items if s and _common(s, {w[:5] for w in norm(
                i["text"] + " " + " ".join((i.get("ban") or []) + (i.get("words") or []))).split() if len(w) >= 3}) == len(s)]
        if gone:
            _save([i for i in items if i not in gone])
    return [i["text"] for i in gone]


# ------------------------------------------------------------------ для мозга
def block() -> str:
    """Строка перед репликой пользователя. Пусто — правил нет."""
    t = texts()
    if not t:
        return ""
    return ("[Постоянные правила пользователя, он сам их назвал. Соблюдай в каждом ответе и действии, даже если сейчас он их "
            "не повторил; прямая просьба сейчас важнее правила; подтверждения («да») правила не отменяют: " + "; ".join(t) + "]\n")


def is_rule(text: str) -> bool:
    return len(text or "") <= 400 and bool(STRONG_RE.search(norm(text)))


def hint(text: str) -> str:
    """Подсказка мозгу к этой реплике: похоже на правило, либо быстрая команда отложена из-за правила."""
    out = ""
    why, _TL.why = getattr(_TL, "why", ""), ""
    if why:
        out += (f"\n(К этой команде относится правило пользователя: «{why}». Выполни команду с его учётом. Если по правилу "
                "нужно что-то сказать о результате действия — поставь после его тега [[next]]: придёт результат, тогда и ответь "
                "по нему с учётом правила. Не обещай того, чего ещё не сделал.)")
    if len(text or "") <= 400 and (is_rule(text) or WEAK_RE.search(norm(text))):
        out += ("\n(Возможно, это постоянный вкус или поправка. Если пользователь хочет так и впредь — поставь тег [[taste: …]] и, "
                "если он просит что-то сделать сейчас, сделай это тоже. Если просьба разовая или на время («до утра», «сейчас», "
                "«эту не надо») — тег не ставь.)")
    return out


# ------------------------------------------------------------------ быстрые команды
def check_fast(text: str, name: str, arg: str) -> None:
    """Перед быстрой командой: если её касается правило — Divert. Стоп, пауза, громкость и прочее не задерживаем."""
    topic = SKILL_TOPIC.get(name)
    for x in rules():
        t = x.get("topic")
        if t == "ответы":
            continue
        if t == "музыка":
            starts = name == "music" and (arg or "").split(" ")[0].lower() in ("play", "youtube", "ytmusic", "favorite")
            hit = starts and not x.get("ban")          # стоп-слова отсеет сам плеер, мозг не нужен
        elif t in (topic, "другое"):
            mine = _stems(" ".join(x["words"])) if x.get("words") else _stems(x["text"])
            hit = _common(mine, _stems(text)) > 0
        else:
            hit = False
        if hit:
            _TL.why = x["text"]
            raise Divert(x["text"])


# ------------------------------------------------------------------ музыка
def filter_tracks(tracks: list[dict], asked: str = "") -> list[dict]:
    """Убрать треки со стоп-словами. Если пользователь сам назвал это слово (asked) — оно не запрещено."""
    a = " " + norm(asked)
    ban = [w for x in rules() for w in x.get("ban") or [] if " " + w not in a]
    if not ban:
        return list(tracks)
    import song_pick

    def hit(t: dict) -> bool:
        title = norm(song_pick._OWN_MIX_RE.sub(" ", t.get("title") or ""))      # «Original Mix» — это сам оригинал
        for w in ban:
            # «ремикс», «mix», «кавер» ищем только в названии: группа Little Mix ни при чём
            where = f" {title} " if song_pick.is_variant(w) else f" {norm(t.get('artist') or '')} {title} "
            if (f" {w} " if len(w) <= 4 else f" {w}") in where:                  # короткие слова — только целиком
                return True
        return False
    return [t for t in tracks if not hit(t)]


# ------------------------------------------------------------------ запасной разбор: мозг не поставил тег
LEARN = """Пользователь сказал фразу голосовому помощнику «Джарвис». Реши, есть ли в ней ПОСТОЯННОЕ правило: как помощнику
делать всегда или чего не делать никогда. Разовая просьба, вопрос, жалоба на один случай, просьба на время («до утра»,
«сегодня») — это не правило. Не придумывай того, чего нет во фразе. Ответ — только JSON:
{"rule": "коротко, в форме «не включать ремиксы»; пустая строка, если правила нет",
 "topic": "музыка|видео|дом|погода|ответы|другое",
 "ban": ["только для музыки: слова, которых не должно быть в названии трека или имени исполнителя, по-русски и по-английски"]}"""


def learn(text: str, brain=None) -> str:
    """Выделить правило из фразы. Возвращает запомненный текст или ''."""
    import llm
    user = "Уже известные правила: " + ("; ".join(texts()) or "нет") + f"\n\nФраза: {text[:400]}"
    try:
        r = llm.ask_json(LEARN, user, engine="deepseek", brain=brain)
    except Exception as e:  # noqa: BLE001
        print(f"[вкусы] DeepSeek: {e} — пробую выбранный ИИ")
        r = llm.ask_json(LEARN, user, brain=brain)
    rule = str((r or {}).get("rule") or "").strip() if isinstance(r, dict) else ""
    if not rule or norm(rule) in (norm(t) for t in texts()):
        return ""
    x, _ = add(rule, str(r.get("topic") or ""), r.get("ban"), None, "разбор", text)
    return x["text"] if x else ""


def learn_later(text: str, done: list, brain, tell) -> None:
    """После ответа мозга: явное «всегда / никогда», а тега не было — разобрать в фоне и сообщить через tell(текст)."""
    if not is_rule(text) or any(d.get("action") in ("taste", "remember", "forget", "agent", "routines") for d in done or []):
        return

    def go():
        try:
            got = learn(text, brain)
            if got:
                print(f"[вкусы] запомнил сам: {got}")
                tell(f"Запомнил на будущее: {got}.")
        except Exception as e:  # noqa: BLE001
            print(f"[вкусы] разбор не удался: {e}")
    threading.Thread(target=go, daemon=True, name="taste-learn").start()
