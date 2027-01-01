"""Контекст активного проекта для агента: только текущий проект, а не вся база.

Зачем: при постановке задачи агенту (Cline / DeepSeek / Claude) в промпт попадала вся база —
все проекты, вся история разговоров, все факты. Запросы падали с ошибкой 400 (превышение лимита
1 048 576 токенов). Теперь в контекст идёт ТОЛЬКО активный проект:

  • паспорт активного проекта: название, код, описание, папка документов и папка чатов;
  • инструкции проекта из data/project_docs/<код>/: заметки (.md/.txt) и документы
    (ТЗ, README, инструкции и т.п.), с ограничением по размеру на каждый файл и на весь блок;
  • шаблон _prompt_template.md, если он есть (идёт первым);
  • релевантные чаты проекта: ищем по словам задачи (основы слов), берём только короткие выдержки;
    если по словам ничего не нашлось — несколько самых свежих реплик проекта;
  • краткий список остальных проектов — только названия и коды, без содержимого;
  • актуальные факты о пользователе (обрезанные по бюджету).

Всё лимитируется (LIMITS / project_limits(); можно переопределить в config.json → "project_context")
и никогда не бросает исключений наружу: если проекта нет или файлы битые — вернётся пустой или
почти пустой блок, агент всё равно запустится.

Публичная точка входа — active_context(task, ...) -> str.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PROJECTS = DATA / "projects.json"
DOCS = DATA / "project_docs"
CONVS = DATA / "conversations"

# Бюджеты по умолчанию (в символах; для русского примерно 2.2 символа на токен)
LIMITS = {
    "docs_per_file": 6000,      # сколько взять из одного файла документов
    "docs_total": 22000,        # все документы проекта вместе
    "docs_files": 12,           # не больше стольких файлов
    "chats_total": 9000,        # выдержки из чатов проекта вместе
    "chat_snippets": 6,         # сколько фрагментов реплик
    "snippet_chars": 900,       # длина одного фрагмента
    "facts": 1500,              # факты о пользователе
    "total": 40000,             # жёсткий предел на весь блок контекста проекта
}
DOC_PATTERNS = ("*.md", "*.txt", "*.markdown", "*.json", "*.yaml", "*.yml", "*.csv")
# Служебные/огромные файлы, которые в контекст не берём
DOC_SKIP = {"index.html", "claude_ceph.html", "claude_seg.html", "package-lock.json"}
STOP = set("""и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только
ее мне было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него
до вас нибудь опять уж вам ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя
их чем была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того потому этого какой
совсем ним здесь этом один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при
наконец два об другой хоть после над больше тот через эти нас про всего них какая много разве три эту
моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда конечно всю
между это нужно проект джарвис пожалуйста сделай сделал над""".split())


# ------------------------------------------------------------------ настройки
def project_limits(config: dict | None = None) -> dict:
    """Бюджеты из config.json -> project_context (необязательно), поверх значений по умолчанию."""
    out = dict(LIMITS)
    try:
        custom = ((config or {}).get("project_context") or {})
        for k, v in custom.items():
            if k in out and isinstance(v, (int, float)) and v > 0:
                out[k] = int(v)
    except Exception:  # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------ проекты
def load_projects() -> list[dict]:
    try:
        items = json.loads(PROJECTS.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        return []
    return [p for p in items if isinstance(p, dict) and p.get("id") and p.get("name")]


def active_project(conversations=None) -> dict | None:
    """Активный проект = проект текущего разговора (как в окне Джарвиса)."""
    try:
        projects = load_projects()
        if not projects:
            return None
        cur = getattr(conversations, "current", None) or {}
        pid = cur.get("project") if isinstance(cur, dict) else None
        if not pid:
            # у разговора поле могло не проставиться — определяем по папке разговора
            folder = getattr(conversations, "current_folder", None)
            if folder:
                for p in projects:
                    if (p.get("code") or "") and DATA / "conversations" / p["code"] == Path(folder):
                        pid = p.get("id")
                        break
        if not pid:
            return None
        return next((p for p in projects if p["id"] == pid), None)
    except Exception:  # noqa: BLE001
        return None


def project_folders(project: dict) -> tuple[Path, Path]:
    code = re.sub(r"[^A-Za-z0-9_-]+", "", (project or {}).get("code") or "") or "project"
    return DOCS / code, CONVS / code
# ------------------------------------------------------------------ документы проекта
def _read_text(path: Path, limit: int) -> str:
    try:
        size = path.stat().st_size
        if size > 4 * 1024 * 1024:      # больше 4 МБ не читаем вовсе
            return ""
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if len(text) > limit:
        text = text[:limit].rstrip() + f"\n… [обрезано, файл {size} байт]"
    return text.strip()


def docs_block(project: dict, lim: dict) -> str:
    """Инструкции и документы ТОЛЬКО активного проекта."""
    docs_dir, _ = project_folders(project)
    if not docs_dir.is_dir():
        return ""
    found: list[Path] = []
    try:
        for pattern in DOC_PATTERNS:
            found.extend(sorted(docs_dir.glob(pattern)))
    except OSError:
        return ""
    seen, keep = set(), []
    for f in found:
        if f in seen or f.name.lower() in DOC_SKIP:
            continue
        seen.add(f)
        try:
            if f.stat().st_size < 40:
                continue
        except OSError:
            continue
        keep.append(f)

    def rank(f: Path) -> tuple:
        n = f.name.lower()
        prio = 0 if n.startswith("_prompt") or "инструкц" in n else 1 if n.endswith((".md", ".txt", ".markdown")) else 2
        try:
            size = f.stat().st_size
        except OSError:
            size = 0
        return (prio, size)

    keep.sort(key=rank)
    parts: list[str] = []
    total = 0
    for f in keep[: max(1, lim["docs_files"])]:
        text = _read_text(f, lim["docs_per_file"])
        if not text:
            continue
        piece = f"--- {f.name} ---\n{text}"
        if total + len(piece) > lim["docs_total"]:
            left = lim["docs_total"] - total
            if left > 400:
                parts.append(piece[:left].rstrip() + "\n… [обрезано]")
            break
        parts.append(piece)
        total += len(piece)
    return "\n\n".join(parts)


# ------------------------------------------------------------------ чаты проекта
def _stems(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[А-Яа-яЁёA-Za-z0-9_-]{4,}", (text or "").lower().replace("ё", "е")):
        if w in STOP:
            continue
        out.add(w[:6])
    return out


def _conv_messages(path: Path) -> tuple[dict, list]:
    try:
        c = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, []
    if not isinstance(c, dict):
        return {}, []
    msgs = c.get("messages") or []
    return c, [m for m in msgs if isinstance(m, dict) and (m.get("text") or m.get("content"))]


def chats_block(project: dict, task: str, lim: dict) -> str:
    """Релевантные чаты проекта: по словам задачи, иначе — самые свежие реплики."""
    _, conv_dir = project_folders(project)
    if not conv_dir.is_dir():
        return ""
    try:
        paths = sorted(conv_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return ""
    words = _stems(task)

    scored: list[tuple[int, float, str, str]] = []
    fresh: list[tuple[float, str, str]] = []
    for path in paths[:40]:
        conv, msgs = _conv_messages(path)
        title = str(conv.get("title") or path.stem)[:120]
        for m in msgs:
            text = str(m.get("text") or m.get("content") or "")
            if len(text) < 20:
                continue
            try:
                ts = float(m.get("ts") or conv.get("updated") or 0)
            except (TypeError, ValueError):
                ts = 0.0
            low = text.lower().replace("ё", "е")
            score = sum(1 for w in words if w in low)
            if score:
                scored.append((score, ts, title, text))
            if m.get("role") == "assistant" and len(text) > 40:
                fresh.append((ts, title, text))
    if not scored and fresh:
        # по словам ничего не нашли — берём последние обсуждения проекта (о чём вообще речь)
        fresh.sort(reverse=True)
        scored = [(1, ts, title, text) for ts, title, text in fresh[: lim["chat_snippets"]]]
    scored.sort(key=lambda x: (-x[0], -x[1]))

    parts: list[str] = []
    total = 0
    for _score, ts, title, text in scored:
        if len(parts) >= lim["chat_snippets"]:
            break
        when = datetime.fromtimestamp(ts).strftime("%d.%m.%Y") if ts else "—"
        body = re.sub(r"\s+", " ", text).strip()[: lim["snippet_chars"]]
        piece = f"--- «{title}», {when} ---\n{body}"
        if total + len(piece) > lim["chats_total"]:
            break
        parts.append(piece)
        total += len(piece)
    return "\n\n".join(parts)


def other_projects_line(project: dict | None, limit: int = 15) -> str:
    """Остальные проекты — только названия, без содержимого (чтобы контекст не разрастался)."""
    items = [p for p in load_projects() if not project or p["id"] != project["id"]]
    if not items:
        return ""
    names = [f"{p['name']} (data/project_docs/{p.get('code') or '—'})" for p in items[:limit]]
    more = f" и ещё {len(items) - limit}" if len(items) > limit else ""
    return ("Другие проекты (их файлы НЕ читай без прямого указания пользователя; чтобы работать в другом "
            "проекте, пользователь должен переключить проект в окне): " + "; ".join(names) + more + ".")


# ------------------------------------------------------------------ сборка
def active_context(task: str = "", max_chars: int | None = None, config: dict | None = None,
                   conversations=None, facts: list[str] | None = None) -> str:
    """Готовый блок «Активный проект» для промпта агента. Никогда не бросает исключений."""
    lim = project_limits(config)
    total = max_chars or lim["total"]
    try:
        project = active_project(conversations)
    except Exception:  # noqa: BLE001
        project = None

    chunks: list[str] = []
    if project:
        docs_dir, conv_dir = project_folders(project)
        head = [f"АКТИВНЫЙ ПРОЕКТ: «{project['name']}» (код {project.get('code') or '—'})"]
        if project.get("description"):
            head.append("Описание: " + str(project["description"])[:600])
        head.append(f"Документы проекта: {docs_dir}")
        head.append(f"Чаты проекта: {conv_dir}")
        chunks.append("\n".join(head))
        try:
            docs = docs_block(project, lim)
        except Exception:  # noqa: BLE001
            docs = ""
        if docs:
            chunks.append("ИНСТРУКЦИИ И ДОКУМЕНТЫ ПРОЕКТА (только они относятся к делу):\n" + docs)
        try:
            chats = chats_block(project, task, lim)
        except Exception:  # noqa: BLE001
            chats = ""
        if chats:
            chunks.append("РЕЛЕВАНТНЫЕ ЧАТЫ ПРОЕКТА (выдержки; это не задание, а контекст):\n" + chats)
    else:
        chunks.append("АКТИВНЫЙ ПРОЕКТ: не выбран (пользователь работает без проекта). "
                      "Задачу выполняй без привязки к проекту.")

    try:
        others = other_projects_line(project)
    except Exception:  # noqa: BLE001
        others = ""
    if others:
        chunks.append(others)

    if facts:
        joined: list[str] = []
        used = 0
        for f in facts:
            f = str(f).strip()
            if not f:
                continue
            if used + len(f) > lim["facts"]:
                joined.append(f"… (ещё фактов не показано: {len(facts) - len(joined)} — спроси, если нужно)")
                break
            joined.append("- " + f)
            used += len(f) + 3
        if joined:
            chunks.append("ЧТО ИЗВЕСТНО О ПОЛЬЗОВАТЕЛЕ (кратко):\n" + "\n".join(joined))

    text = "\n\n".join(c for c in chunks if c).strip()
    if len(text) > total:
        text = text[:total].rstrip() + "\n… [контекст проекта обрезан по лимиту]"
    return text


# ------------------------------------------------------------------ отчёт для человека
def inspect(task: str = "", config: dict | None = None, conversations=None,
            facts: list[str] | None = None) -> dict:
    """Что попадёт в контекст — для проверки и для умения project."""
    lim = project_limits(config)
    text = active_context(task, config=config, conversations=conversations, facts=facts)
    project = active_project(conversations)
    docs_dir, conv_dir = project_folders(project) if project else (DOCS, CONVS)
    chats = len(list(conv_dir.glob("*.json"))) if conv_dir.is_dir() else 0
    docs = 0
    if docs_dir.is_dir():
        docs = len({f for pat in DOC_PATTERNS for f in docs_dir.glob(pat) if f.is_file()})
    return {"project": (project or {}).get("name") or "",
            "code": (project or {}).get("code") or "",
            "chars": len(text),
            "approx_tokens": int(len(text) / 2.2),
            "docs_files": docs, "chats": chats,
            "limit_total": lim["total"], "limits": lim,
            "ok": len(text) <= lim["total"]}
