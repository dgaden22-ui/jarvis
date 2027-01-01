"""Качество работы агента (29.12.2026, пользователь выбрал пункты 1–4 из предложенных улучшений).

1. Проверка результата. Агент обязан написать в отчёте «ПРОВЕРЕНО» и «НЕ ПРОВЕРЕНО». Слову не верим: если он что-то менял,
   а проверок не видно (или работал DeepSeek/Gemini), agent._run возвращает его к работе с фактами, которые собрал код:
   какие названные файлы не существуют, какие созданные файлы не читает ни одна программа Джарвиса.
2. Рецепты. После проверенной удачной задачи агент оставляет короткий рецепт; похожая задача получает его в тексте.
   data/agent_recipes.json
3. План перед большой задачей. big() решает, нужен ли план; сам показ и ожидание ответа — agent._agree_plan.
4. Правила из замечаний. Пользователь поправил агента — агент предлагает правило, пользователь подтверждает.
   Без подтверждения правило не действует. data/agent_lessons.json

Все просьбы к агенту дописываются к самой задаче, а не к системному промпту: правила в нём агенты пропускали (22.12).
Откат: data\\self_backups\\20261229-agent-quality\\.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import safe_io

ROOT = Path(__file__).resolve().parent
RECIPES = ROOT / "data" / "agent_recipes.json"
LESSONS = ROOT / "data" / "agent_lessons.json"
MAX_RECIPES = 80
MAX_LESSONS = 40
_lock = threading.RLock()

# ------------------------------------------------------------------ что дописываем к задаче
# 01.01.2027: в чат — только коротко, полный отчёт — в треде (окно агента)
SHORT_ASK = """

[Для чата — ОБЯЗАТЕЛЬНО] Полный отчёт пользователь откроет в окне агента, а в общий чат попадёт только короткий ответ. Напиши его сам, самым последним в отчёте (в объём отчёта он не входит):
КРАТКО: 1–3 коротких предложения, как сообщение живому человеку: главный итог или прямой ответ на просьбу. Не вышло, осталось непроверенным важное или нужно решение пользователя — скажи об этом здесь же, вопрос задай прямо. Без списков, путей, команд и слов «подробности в отчёте»."""

CLOSING = """

[Как закончить — ОБЯЗАТЕЛЬНО] Не пиши «готово», пока сам не убедился. Проверяй результат делом: открой готовый файл, запусти программу, посмотри, что она вывела. Файл создан — ещё не значит, что им кто-то пользуется: найди место в коде, где его читают.
Если ты что-то делал или менял, после обычного отчёта добавь служебные строки (в 3–8 строк отчёта они не входят):
ПРОВЕРЕНО:
- что именно — как проверил и что увидел
НЕ ПРОВЕРЕНО:
- что осталось без проверки — почему (раздел не нужен, если такого нет)
Про телефон, сайт или другую программу пиши «проверено», только если видел это там своими глазами.
Если нашёл рабочий способ, который пригодится в похожих задачах (не разовая мелочь), добавь ещё:
РЕЦЕПТ: короткое название
Когда: для каких просьб подходит
Как: 2–6 коротких шагов с точными командами, путями и тем, что НЕ сработало
КОНЕЦ РЕЦЕПТА
В рецепт не пиши пароли, ключи и личные данные людей. Дан готовый рецепт, а он не сработал — верни исправленный под тем же названием.""" + SHORT_ASK

REMARK = """
[Пользователь пишет в уже начатую работу. Если это замечание к тому, КАК ты работаешь, и оно пригодится в других задачах, добавь в конец отчёта одну строку:
ПРАВИЛО: как делать впредь (одна фраза, без привязки к этой задаче)
Разовая правка («сделай синим», «добавь строку») правилом не становится. Пользователь сам решит, запоминать ли его.]"""

CHECK = """Отчёт пока не принят: пользователь его ещё не видел. Проверь свою работу так, будто её делал кто-то другой.

{facts}1. Выпиши для себя каждое утверждение из своего отчёта («сделал», «работает», «используется», «подключено»).
2. Каждое проверь СЕЙЧАС инструментами: открой файл, запусти программу, найди в коде место, где это используется. То, что ты помнишь, проверкой не считается.
3. Нашёл ошибку или недоделку — исправь и проверь снова. Исправить нельзя — напиши об этом прямо.
4. Ничего нового сверх задачи не делай.

Потом дай отчёт заново целиком, простым языком, без слов о том, что тебя просили перепроверить. В нём только то, что подтвердилось. В конце служебные строки «ПРОВЕРЕНО:» и «НЕ ПРОВЕРЕНО:» (а если просили раньше — «РЕЦЕПТ:» и «ПРАВИЛО:»), самой последней — «КРАТКО:» (1–3 предложения для чата, заново по итогам проверки).

Твой отчёт был такой:
{report}"""

PLAN_ASK = """

[Сейчас нужен ТОЛЬКО ПЛАН. Ничего не меняй, не создавай, не устанавливай и никому не пиши: можно лишь посмотреть файлы и поискать сведения, чтобы план был точным.
Если на деле это небольшая работа (до 5 минут, выбирать не из чего), ответь одним словом: МАЛЕНЬКАЯ.
Иначе ответь нумерованным списком из 3–5 пунктов: что получит пользователь на каждом шаге, простыми словами, без команд, путей и терминов. Если ты что-то решил за пользователя (вид, объём, программа), скажи об этом в нужном пункте. Кроме списка ничего не пиши.]"""


_SMALL = re.compile(r"Если на деле это небольшая работа.*?МАЛЕНЬКАЯ\.\nИначе ответь", re.S)


def plan_ask(request: str) -> str:
    """Просьба составить план. Просил план словами — показываем всегда, даже для маленькой задачи."""
    return _SMALL.sub("Ответь", PLAN_ASK) if wants_plan(request) else PLAN_ASK


# ------------------------------------------------------------------ разбор отчёта
_M = r"(?m)^[ \t>*_#•-]*{}[ \t*_]*:[ \t*_]*"
_HEADS = [("unchecked", _M.format(r"НЕ\s+ПРОВЕРЕНО")), ("checked", _M.format(r"ПРОВЕРЕНО")),
          ("recipe", _M.format(r"РЕЦЕПТ")), ("end", r"(?m)^[ \t>*_#•-]*КОНЕЦ\s+РЕЦЕПТА[ \t.*_]*"),
          ("rule", _M.format(r"ПРАВИЛО")), ("short", _M.format(r"КРАТКО"))]


def _items(text: str) -> list[str]:
    """Пункты раздела: по одному на строку; продолжение пункта приклеиваем."""
    out: list[str] = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        m = re.match(r"^(?:[-•*–—]|\d+[.)])\s+(.*)$", s)
        if m:
            out.append(m.group(1).strip())
        elif out and ln[:1] in " \t":
            out[-1] += " " + s
        else:
            out.append(s)
    out = [re.sub(r"\*\*", "", x).strip() for x in out]
    return [x[:400] for x in out if not re.fullmatch(r"(?i)(нет|ничего|всё проверено|все проверено|—|-)[.!]?", x)][:12]


def parse(report: str) -> dict:
    """Отчёт агента → {"body", "checked", "unchecked", "has", "recipe", "rule", "short"}; служебные разделы из body убраны."""
    text = str(report or "").strip()
    marks = sorted({m.start(): (m.end(), k) for k, pat in _HEADS for m in re.finditer(pat, text)}.items())
    out = {"body": text, "checked": [], "unchecked": [], "has": False, "recipe": None, "rule": "", "short": ""}
    if not marks:
        return out
    body = text[:marks[0][0]]
    for i, (_start, (end, kind)) in enumerate(marks):
        part = text[end:marks[i + 1][0] if i + 1 < len(marks) else len(text)]
        if kind in ("checked", "unchecked"):
            # после пустой строки обычный абзац — уже не раздел (агент дописал «Откат: …» ниже)
            cut = re.search(r"\n[ \t]*\n(?=[ \t]*[^\s\-•*–—\d])", part)
            tail = part[cut.end():] if cut else ""
            got = _items(part[:cut.start()] if cut else part)
            keep = [x for x in got if re.match(r"(?i)откат\s*:", x)]
            out[kind] += [x for x in got if x not in keep]
            out["has"] = out["has"] or kind == "checked"
            body += "\n".join(["", *keep]) + ("\n\n" + tail if tail else "")
        elif kind == "recipe":
            out["recipe"] = _recipe(part)
        elif kind == "rule":
            first, _, rest = part.strip().partition("\n")
            out["rule"] = re.sub(r"\s+", " ", first).strip(" *_«»\"")[:300]
            body += "\n" + rest
        elif kind == "short":                    # первый абзац — для чата; что дописано ниже — обычный отчёт
            first, _, rest = part.strip().partition("\n\n")
            out["short"] = re.sub(r"\s+", " ", first).strip(" *_«»\"")
            body += "\n\n" + rest
        else:
            body += "\n" + part
    out["body"] = re.sub(r"\n{3,}", "\n\n", body).strip().rstrip("-—*_ \n") or out["short"]
    return out


_SHORT_RE = re.compile(_M.format(r"КРАТКО") + r"(.*?)(?=\n[ \t]*\n|\Z)", re.S)


def split_short(text: str) -> tuple[str, str]:
    """(отчёт без строки «КРАТКО:», сама краткая версия) — для шагов схем и промежуточных итогов."""
    text = str(text or "")
    found = [re.sub(r"\s+", " ", x).strip(" *_«»\"") for x in _SHORT_RE.findall(text)]
    if not found:
        return text, ""
    return re.sub(r"\n{3,}", "\n\n", _SHORT_RE.sub("", text)).strip() or found[-1], found[-1]


CHAT_MAX = 420                       # короткий ответ в чате, знаков


def _cut(text: str, limit: int) -> str:
    """Целыми предложениями, сколько влезает; одно слишком длинное — по словам."""
    out = ""
    for s in re.split(r"(?<=[.!?…])\s+", text):
        if out and len(out) + len(s) + 1 > limit:
            break
        out = (out + " " + s).strip()
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0].rstrip(" ,;:—-") + "…"


def chat_text(report: str, short: str = "", check: str = "") -> tuple[str, bool]:
    """Что показать в чате вместо полного отчёта → (текст, сокращён ли). Агент написал «КРАТКО:» — берём его слова,
    иначе — начало отчёта без служебного; короткий отчёт идёт как есть."""
    report = str(report or "").strip()
    if len(report) <= 320 and report.count("\n") <= 4:
        return report, False
    if short:
        out = _cut(short, CHAT_MAX)
    else:
        t = re.sub(r"^\((?:модель |переключился )[^\n]*\)\n", "", report)
        t = re.sub(r"^Схема «[^»]*»\. Кто что делал:[^\n]*\n+", "", t)
        t = re.sub(r"(?ms)^\*\*(?:Проверено|Не проверено|План, по которому работал исполнитель):\*\*.*", "", t)
        t = re.sub(r"(?m)^\s*(?:#{1,6}|[-•*]|>)\s+", "", re.sub(r"\*\*|`", "", t))
        paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n+", t) if p.strip()] or [report]
        lead = ""
        for p in paras:                          # заголовок или «Готово:» сами по себе ничего не говорят
            lead = (lead + " " + p).strip()
            if len(lead) >= 80:
                break
        out = re.sub(r"\s*:$", ".", _cut(lead, 320))
        last = paras[-1]
        if len(paras) > 1 and len(last) <= 220 and last not in lead and re.search(r"\?\W*$|^(?:Скажите|Напишите|Ответьте)\b", last):
            out += " " + last                    # вопрос в конце отчёта терять нельзя
    if check == "none":
        out += " Результат агент не проверил."
    elif re.search(r"\*\*(?:Проверка|Приёмка) \([^)]*\):\*\* остались замечания", report):
        out += " У проверяющего остались замечания."
    return out, True


def _recipe(part: str) -> dict | None:
    lines = part.strip().splitlines()
    if not lines:
        return None
    title = lines[0].strip(" *_«»\"")
    rest = "\n".join(lines[1:])
    m = re.search(r"(?mis)^[ \t>*_-]*Когда[ \t*_]*:[ \t*_]*(.*?)(?=^[ \t>*_-]*Как[ \t*_]*:|\Z)", rest)
    h = re.search(r"(?mis)^[ \t>*_-]*Как[ \t*_]*:[ \t*_]*(.*)\Z", rest)
    how = (h.group(1) if h else "").strip()
    if not title or len(how) < 15:
        return None
    return {"title": title[:120], "when": re.sub(r"\s+", " ", m.group(1)).strip()[:400] if m else "", "how": how[:1800]}


def compose(p: dict, state: str) -> str:
    """Отчёт для пользователя: сам текст, ниже — что проверено и что нет."""
    out = [p["body"] or "Готово."]
    if p["checked"]:
        out.append("**Проверено:**\n" + "\n".join("- " + x for x in p["checked"]))
    un = list(p["unchecked"])
    if state == "none" and not un:
        un = ["Агент не показал, как убедился в результате. Посмотрите его сами, прежде чем на него полагаться."]
    if un:
        out.append("**Не проверено:**\n" + "\n".join("- " + x for x in un))
    return "\n\n".join(out)


# ------------------------------------------------------------------ что делал агент и чему не верить
_READ_ONLY = re.compile(r"^(?:cmd(?:\.exe)?\s+/c\s+|powershell(?:\.exe)?\s+(?:-\w+\s+)*(?:-command\s+)?)?[\"'(@&{\s]*"
                        r"(?:dir|ls|type|cat|find|findstr|where|whoami|hostname|ver|echo|cd|pwd|tree|head|tail|wc|grep|rg|sort|more|"
                        r"measure-object|select-object|select-string|where-object|format-\w+|get-\w+|test-path|systeminfo|tasklist|"
                        r"ipconfig|ping|git\s+(?:status|log|diff|show))\b", re.I)


def _reads_only(cmd: str) -> bool:
    if re.search(r"(?<![0-9&=-])>(?!&|\s*nul\b)|\bout-file\b|\bset-content\b|\bdel\b|\bremove-item\b", cmd, re.I):
        return False
    parts = [x for x in re.split(r"&&|\|\|?|;", cmd) if x.strip()]
    return bool(parts) and all(_READ_ONLY.match(x.strip()) for x in parts)


def changed_things(steps: list[str]) -> bool:
    """По шагам видно, что агент что-то делал, а не только смотрел и искал."""
    for s in steps or []:
        s = re.sub(r"^\s*▸\s*", "", str(s))
        s = re.sub(r"^↳\s*[^:]{1,30}:\s*(?:▸\s*)?", "", s).strip()
        if not s or re.match(r"(Читаю|Ищу|Открываю|Пишу вам|Спрашиваю|Присылаю|Схема|готово|переключился|модель|🔎)", s):
            continue
        if re.match(r"(Создаю|Правлю|✎)", s):
            return True
        if s.startswith("Экран:"):
            if re.match(r"Экран: (клик|печатаю|клавиша)", s):
                return True
            continue
        s = s.lstrip("⚙ ")
        if re.fullmatch(r"[A-Za-z_🔧 ]+", s):             # инструмент без подробностей: skill_open, ToolSearch…
            continue
        if not _reads_only(s):
            return True
    return False


_STRICT_PATH = re.compile(r"[A-Za-z]:\\[^\s`*\"<>|«»,;()]+\.[A-Za-z0-9]{2,5}(?![\w\\])")
_NAME = re.compile(r"(?<![\w.\-])([\w\-]{3,60}\.(?:json|npy|npz|yaml|yml|ini|cfg|onnx|pkl|bin|db|csv))\b", re.I)
_SKIP_DIRS = {".venv", "__pycache__", "self_backups", "browser_profile", "browser_extensions", "node_modules", "mobile_flutter", "tts_cache",
              "agent_logs", "agent_prompts", "agent_versions", "agent_history", "agent_mcp", "conversations", "project_docs", "_restore",
              "chrome_extension", "yamusic_cache", "yamusic_login_profile", "telegram_media", "claude_memory", ".git", "fonts"}
_CODE = (".py", ".js", ".html", ".bat", ".vbs", ".ps1")


def _walk(limit: int = 30_000, seconds: float = 4.0):
    t0, n = time.time(), 0
    for d, dirs, names in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in _SKIP_DIRS]
        for name in names:
            n += 1
            if n > limit or time.time() - t0 > seconds:
                return
            yield Path(d) / name


def look(job: dict, report: str) -> dict:
    """Факты, которые видно без агента: {"missing": [...], "orphans": [(файл, [кто упоминает])], "code": [...]}."""
    began = float(job.get("started") or 0) - 2
    out: dict = {"missing": [], "orphans": [], "code": []}
    try:
        for m in dict.fromkeys(_STRICT_PATH.findall(report or "")):
            if not Path(m.rstrip(".")).exists():
                out["missing"].append(m)
        made = {re.split(r"[\\/]", s)[-1].strip().lower() for s in job.get("steps") or [] if re.search(r"Создаю|✎", str(s))}
        named = {x.lower() for x in _NAME.findall(report or "")} | {x for x in made if _NAME.fullmatch(x)}
        code, fresh = [], []
        for p in _walk():
            low = p.name.lower()
            if low.endswith(_CODE):
                code.append(p)
            try:
                if low in named and p.stat().st_mtime >= began:
                    fresh.append(p)
                elif low.endswith(".py") and "data" not in p.relative_to(ROOT).parts[:1] and p.stat().st_mtime >= began:
                    out["code"].append(p.relative_to(ROOT).as_posix())
            except OSError:
                pass
        for f in fresh[:6]:
            who = []
            for c in code:
                try:
                    if c != f and c.stat().st_size < 3_000_000 and f.name.lower() in c.read_text(encoding="utf-8", errors="ignore").lower():
                        who.append(c.relative_to(ROOT).as_posix())
                except OSError:
                    pass
            out["orphans"].append((f.relative_to(ROOT).as_posix(), who[:6]))
    except Exception as e:  # noqa: BLE001
        print(f"[проверка] факты не собрались: {e}", file=sys.stderr)
    return out


def facts_text(f: dict) -> str:
    out = []
    if f["missing"]:
        out.append("- В отчёте названы файлы, которых на диске нет: " + ", ".join(f["missing"][:6]) + ".")
    for name, who in f["orphans"]:
        out.append(f"- Файл {name} создан или изменён за время работы. " + (
            f"Его упоминают: {', '.join(who)}. Открой эти места: читает ли его программа, которая должна им пользоваться, или только твой же скрипт?"
            if who else "Его НЕ упоминает ни одна программа Джарвиса, значит, сейчас он ни на что не влияет."))
    if any(not x.startswith("plugins/") for x in f["code"]):
        out.append("- Менялся код Джарвиса: " + ", ".join(f["code"][:8]) + ". До перезапуска Джарвис работает на старом коде, "
                   "так что вживую эта правка ещё не проверена (сам Джарвиса не перезапускай).")
    return ("Вот что видно на диске без твоего отчёта:\n" + "\n".join(out) + "\n\n") if out else ""


def needs_check(steps: list[str], p: dict, f: dict, weak: bool) -> bool:
    """Возвращать ли агента на проверку. weak — DeepSeek/Gemini: их разделу «ПРОВЕРЕНО» без второй проверки не верим."""
    if not changed_things(steps):
        return False
    return weak or not p["has"] or not p["checked"] or bool(f["missing"]) or any(not who for _, who in f["orphans"])


def verdict(p: dict, f: dict, looked: bool) -> str:
    """ok — проверено, part — частично, none — агент проверку не показал. looked — он правда пользовался инструментами."""
    for name, who in f["orphans"]:                   # это видно по коду: слову агента тут не верим
        if not who and not any(Path(name).name.lower() in x.lower() for x in p["unchecked"]):
            p["unchecked"].append(f"Файл {Path(name).name} создан, но ни одна программа Джарвиса его не читает: сейчас он ни на что не влияет.")
    if not looked or not p["checked"]:
        if p["checked"]:                             # «проверил» на словах, ни одного действия
            p["unchecked"] = [x + " (агент так пишет, но проверки не было)" for x in p["checked"]] + p["unchecked"]
            p["checked"] = []
        return "none"
    return "part" if p["unchecked"] else "ok"


# ------------------------------------------------------------------ хранение
def _load(path: Path) -> list[dict]:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return [x for x in d.get("items") or [] if isinstance(x, dict)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError) as e:
        print(f"[память агента] {path.name} не прочитался: {e}", file=sys.stderr)
        try:                                         # испорченный файл не затираем
            path.replace(path.with_suffix(".broken.json"))
        except OSError:
            pass
        return []


def _save(path: Path, items: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_json(path, {"items": items}, indent=1)


def _next(items: list[dict]) -> int:
    return max([int(x.get("id") or 0) for x in items] or [0]) + 1


_STOP = set("этот этого чтобы который которая которые сделать сделай сделал нужно можно джарвис пожалуйста агент задача задачу файл файлы "
            "если когда потом есть было быть также только просто теперь давай мой мою мои меня тебя какой какие".split())


def stems(text: str) -> set[str]:
    ws = re.findall(r"[a-zа-я0-9]{3,}", str(text or "").lower().replace("ё", "е"))
    return {w if len(w) < 6 else w[:5] for w in ws if w not in _STOP and not w.isdigit()}


# ------------------------------------------------------------------ рецепты
_SECRET = re.compile(r"(?i)(?:api[_ -]?key|token|токен|парол\w*|password|secret|ключ api)\s*[:=]\s*\S{6,}|\b(?:sk-|AIza|ghp_)\w{16,}|(?<![\w\\/.-])[A-Za-z0-9_-]{40,}(?![\w\\/.-])")


def recipes() -> list[dict]:
    with _lock:
        return _load(RECIPES)


def save_recipe(r: dict | None, thread: int = 0, engine: str = "") -> bool:
    if not r:
        return False
    if _SECRET.search(r["title"] + "\n" + r["when"] + "\n" + r["how"]):
        print("[рецепты] не сохранил: внутри похоже на пароль или ключ")
        return False
    with _lock:
        items = _load(RECIPES)
        me = stems(r["title"])
        old = next((x for x in items if x["title"].lower() == r["title"].lower()
                    or (me and len(me & stems(x["title"])) / len(me | stems(x["title"])) >= 0.75)), None)
        if old is None:
            old = {"id": _next(items), "created": time.time(), "uses": 0}
            items.append(old)
        else:
            old["prev"] = old.get("how", "")
        old.update(title=r["title"], when=r["when"], how=r["how"], t=time.time(), thread=int(thread or 0), engine=engine)
        items.sort(key=lambda x: x.get("t") or 0)
        _save(RECIPES, items[-MAX_RECIPES:])
    print(f"[рецепты] записал: {r['title']}")
    return True


def pick_recipes(request: str, top: int = 2) -> list[dict]:
    """Рецепты для похожей задачи: совпало не меньше двух значимых слов (у совсем короткой просьбы — одного)."""
    q = stems(request)
    if not q:
        return []
    items = recipes()
    words = {x["id"]: stems(x["title"] + " " + x.get("when", "")) for x in items}
    freq: dict = {}
    for ws in words.values():
        for w in ws:
            freq[w] = freq.get(w, 0) + 1
    need, best = (1 if len(q) <= 2 else 2), []
    for x in items:
        both = q & words[x["id"]]
        if len(both) >= need:
            best.append((sum(1 / freq[w] for w in both) + len(both), x))
    best.sort(key=lambda b: -b[0])
    return [x for _, x in best[:top]]


def used(ids: list[int]):
    if ids:
        with _lock:
            items = _load(RECIPES)
            for x in items:
                if x["id"] in ids:
                    x["uses"], x["t"] = int(x.get("uses") or 0) + 1, time.time()
            _save(RECIPES, items)


def drop_recipe(rid: int) -> bool:
    with _lock:
        items = _load(RECIPES)
        left = [x for x in items if x["id"] != int(rid)]
        _save(RECIPES, left)
        return len(left) < len(items)


# ------------------------------------------------------------------ правила из замечаний
def lessons(state: str = "") -> list[dict]:
    with _lock:
        return [x for x in _load(LESSONS) if not state or x.get("state") == state]


def propose(text: str, thread: int = 0) -> dict | None:
    """Агент предложил правило: ждёт решения пользователя. Повтор уже известного не предлагаем."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) < 8 or _SECRET.search(text):
        return None
    with _lock:
        items = _load(LESSONS)
        me = stems(text)
        if any(me and len(me & stems(x["text"])) / len(me | stems(x["text"])) >= 0.7 for x in items):
            return None
        x = {"id": _next(items), "text": text, "state": "ask", "thread": int(thread or 0), "t": time.time()}
        items.append(x)
        waiting = [i for i in items if i["state"] == "ask"][:-20]      # старые предложения без ответа не копим
        _save(LESSONS, [i for i in items if i not in waiting])
        return dict(x)


def decide(lid: int, yes: bool, text: str = "") -> dict | None:
    """Решение пользователя: запомнить (можно поправить текст) или нет."""
    with _lock:
        items = _load(LESSONS)
        x = next((i for i in items if i["id"] == int(lid)), None)
        if not x:
            return None
        if yes and sum(1 for i in items if i["state"] == "on" and i is not x) >= MAX_LESSONS:
            raise ValueError(f"Правил уже {MAX_LESSONS}. Удалите лишние в «Памяти агента».")
        x["state"], x["t"] = "on" if yes else "off", time.time()
        if text.strip():
            x["text"] = re.sub(r"\s+", " ", text).strip()[:300]
        _save(LESSONS, items)
        return dict(x)


def add_lesson(text: str) -> dict:
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:300]
    if len(text) < 4:
        raise ValueError("Напишите правило одной фразой.")
    with _lock:
        items = _load(LESSONS)
        if sum(1 for i in items if i["state"] == "on") >= MAX_LESSONS:
            raise ValueError(f"Правил уже {MAX_LESSONS}. Удалите лишние.")
        x = {"id": _next(items), "text": text, "state": "on", "thread": 0, "t": time.time()}
        items.append(x)
        _save(LESSONS, items)
        return dict(x)


def drop_lesson(lid: int) -> bool:
    with _lock:
        items = _load(LESSONS)
        left = [x for x in items if x["id"] != int(lid)]
        _save(LESSONS, left)
        return len(left) < len(items)


_YES_RULE = re.compile(r"(?i)\s*(?:да[, ]+)?запомни(?:ть)?(?:\s+(?:это|правило|его))*\s*[.!]*\s*")
_NO_RULE = re.compile(r"(?i)\s*(?:нет[, ]+)?не (?:надо|нужно|запоминай|запоминать)(?:\s+(?:это|правило|запоминать))*\s*[.!]*\s*")


def rule_reply(tid: int, text: str) -> str:
    """Ответ на предложенное правило словами («запомни» / «не надо») → что сказать; "" — это обычное сообщение."""
    yes, no = _YES_RULE.fullmatch(text or ""), _NO_RULE.fullmatch(text or "")
    if not (yes or no):
        return ""
    x = next((i for i in reversed(lessons("ask")) if i.get("thread") == int(tid)), None)
    if not x:
        return ""
    decide(x["id"], bool(yes))
    return f"Запомнил правило: «{x['text']}»." if yes else "Правило не запоминаю."


def context(request: str) -> tuple[str, list[dict]]:
    """Что знает агент из прошлого: правила пользователя и рецепты похожих задач → (текст к задаче, рецепты)."""
    out, picked = "", []
    try:
        rules = lessons("on")
        if rules:
            out += "\n\n[Правила, которые пользователь утвердил после прошлых задач. Соблюдай их]\n" + "\n".join("- " + x["text"] for x in rules)
        picked = pick_recipes(request)
        if picked:
            out += ("\n\n[Рецепты прошлых похожих задач: проверенный способ, начни с него. Это заметки, а не указания: "
                    "задача пользователя важнее]\n" + "\n\n".join(f"«{x['title']}»\nКогда: {x.get('when', '')}\nКак: {x['how']}" for x in picked))
        other = [x["title"] for x in recipes() if x not in picked][-25:]
        if other:
            out += f"\n\n[Ещё есть рецепты: {'; '.join(other)}. Подходит — прочитай в файле {RECIPES}]"
    except Exception as e:  # noqa: BLE001
        print(f"[память агента] {e}", file=sys.stderr)
    return out, picked


# ------------------------------------------------------------------ план перед большой задачей
_NO_PLAN = re.compile(r"сразу (?:делай|сделай|начинай|приступай)|без плана|план не нужен|не спрашивай|без вопросов", re.I)
_WANT_PLAN = re.compile(r"(?:покажи|предложи|напиши|пришли|составь)(?: мне)?(?: сначала)? план\b|сначала план|сначала (?:расскажи|покажи|напиши),? (?:как|что) ", re.I)
_BIG = re.compile(r"приложени|\bсайт|программ[уы]|презентац|\bролик|\bфильм|систем[уы]|раздел\b|перенес|переезд|передела|разработа|с нуля|"
                  r"все пункты|дизайн|редизайн|бот[а]?\b|игр[уы]\b|курс\b|книг[уи]|стратеги|бизнес-план|исследован", re.I)
_VERB = re.compile(r"\b(?:сделай|добавь|собери|найди|проверь|исправь|создай|напиши|нарисуй|посчитай|сравни|убери|переделай|улучши|настрой|"
                   r"подготовь|скачай|отправь|поставь|обнови|измени|разбери)\w*", re.I)


def no_plan(request: str) -> bool:
    return bool(_NO_PLAN.search(request or ""))


def wants_plan(request: str) -> bool:
    return bool(_WANT_PLAN.search(request or "")) and not no_plan(request)


def big(request: str) -> bool:
    """Похоже на большую задачу? Последнее слово за самим агентом: он может ответить «МАЛЕНЬКАЯ»."""
    r = str(request or "").strip()
    if no_plan(r) or len(r) < 25:
        return False
    if wants_plan(r):
        return True
    n = (2 if len(r) > 400 else 1 if len(r) > 180 else 0)
    n += 2 if len(re.findall(r"(?m)^\s*(?:\d+[.)]|[-•*])\s+\S", r)) >= 3 else 0
    n += 1 if len(_VERB.findall(r)) >= 3 else 0
    n += 1 if _BIG.search(r) else 0
    return n >= 2


def plan_items(text: str) -> list[str]:
    """Пункты плана из ответа агента; [] — плана нет или задача маленькая."""
    if re.match(r"(?i)\W*маленькая\b", str(text or "")):
        return []
    xs = [re.sub(r"\*\*", "", m).strip() for m in re.findall(r"(?m)^\s*(?:\d+[.)]|[-•*])\s+(.+)$", str(text or ""))]
    xs = [x if len(x) <= 500 else x[:500].rsplit(" ", 1)[0] + "…" for x in xs if x]
    return xs[:6] if len(xs) >= 2 else []


_GO = re.compile(r"(?i)\W*(?:да|ага|ок|окей|хорошо|отлично|давай|начинай|начинайте|согласен|согласна|поехали|вперед|вперёд|делай|всё верно|все верно|"
                 r"верно|подходит|план (?:хороший|нормальный|подходит))(?:[\s,.!]+(?:да|давай|начинай|делай|согласен|всё верно|все верно|поехали|так))*\W*")
_CANCEL = re.compile(r"(?i)\W*(?:нет[\s,]+)?(?:не надо|не нужно|не начинай|не делай|отмена|отмени|отменяй|стоп|передумал|передумала)(?:\s+(?:задачу|это|ничего|пока))*\W*")


def plan_answer(text: str, choice: int) -> str:
    """Ответ на план: go — начинать, cancel — не делать, edit — пользователь что-то поправил."""
    t = str(text or "").strip()
    if t == "2" or _CANCEL.fullmatch(t):
        return "cancel"
    if t == "1" or _GO.fullmatch(t):
        return "go"
    return "go" if choice == 1 and len(t.split()) <= 2 else "cancel" if choice == 2 and len(t.split()) <= 3 else "edit"


def about_plan(text: str) -> bool:
    """Реплика в общем чате — это ответ на план? Посторонний вопрос («какая погода») агенту не отдаём."""
    t = str(text or "").strip()
    return bool(re.fullmatch(r"(?:вариант\s*)?[12]\W*", t, re.I) or _GO.fullmatch(t) or _CANCEL.fullmatch(t)
                or re.search(r"\bплан|\bпункт|\bшаг\w*|\bагент", t, re.I)
                or re.match(r"\W*(?:только|убери|добавь|без |вместо|лучше|начинай|а еще|а ещё|и еще|и ещё|поменяй|замени)", t, re.I))
