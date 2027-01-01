"""Скиллы Джарвиса — как у Claude: папка skills/<имя>/SKILL.md с инструкцией (и, если нужно, шаблонами/скриптами).

Модели видят только список «имя — когда применять», а нужный скилл открывают целиком. Общие для всех:
  • мозг разговора — действие [[skill: use | имя]] (plugins/skill.py);
  • агент DeepSeek — инструмент skill_open (agent_deepseek.py);
  • агенты Claude (подписка и API) — Claude Code сам видит их: перед запуском включённые скиллы копируются в его папку
    скиллов (sync_claude) с приставкой «jarvis-».
Выключенные — в data/skills_state.json ("off": [...]). Удалённые — в data/skills_trash (можно вернуть руками).
"""
from __future__ import annotations

import safe_io
import json
import re
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIR = ROOT / "skills"
STATE = ROOT / "data" / "skills_state.json"
TRASH = ROOT / "data" / "skills_trash"
PREFIX = "jarvis-"


def slug(name: str) -> str:
    tr = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                  ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
                   "f", "h", "c", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya"]))
    s = "".join(tr.get(ch, ch) for ch in (name or "").strip().lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48] or f"skill-{int(time.time())}"


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"off": []}


def _save_state(d: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(STATE, json.dumps(d, ensure_ascii=False), encoding="utf-8")


def parse(text: str) -> dict:
    """Шапка SKILL.md: --- name / description / title --- ; остальное — инструкция."""
    meta, body = {}, text or ""
    m = re.match(r"^﻿?---\s*\n(.*?)\n---\s*\n?(.*)$", body, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.strip().strip('"\'')
        body = m.group(2)
    return {"meta": meta, "body": body.strip()}


def compose(name: str, description: str, body: str, title: str = "") -> str:
    desc = re.sub(r"\s+", " ", description or "").strip()
    head = f"---\nname: {name}\ndescription: {desc}\n" + (f"title: {title.strip()}\n" if title else "") + "---\n\n"
    return head + (body or "").strip() + "\n"


def items(include_off: bool = True) -> list[dict]:
    off = set(_state().get("off") or [])
    out = []
    if not DIR.exists():
        return out
    for f in sorted(DIR.glob("*/SKILL.md")):
        try:
            p = parse(f.read_text(encoding="utf-8"))
        except OSError:
            continue
        name = f.parent.name
        on = name not in off
        if not include_off and not on:
            continue
        out.append({"name": name, "title": p["meta"].get("title") or name, "description": p["meta"].get("description", ""),
                    "on": on, "size": f.stat().st_size, "updated": f.stat().st_mtime,
                    "files": [x.relative_to(f.parent).as_posix() for x in sorted(f.parent.rglob("*"))
                              if x.is_file() and x.name not in ("SKILL.md", ".previous.md") and not x.name.endswith(".previous")]})
    return out


def find(name: str) -> str | None:
    """Имя скилла по точному имени, заголовку или похожим словам."""
    name = (name or "").strip()
    all_ = items()
    for it in all_:
        if name in (it["name"], it["title"]) or slug(name) == it["name"]:
            return it["name"]
    low = name.lower()
    for it in all_:
        if low and (low in it["title"].lower() or low in it["description"].lower()):
            return it["name"]
    return None


def get(name: str) -> dict | None:
    n = find(name)
    if not n:
        return None
    f = DIR / n / "SKILL.md"
    text = f.read_text(encoding="utf-8")
    p = parse(text)
    return {"name": n, "title": p["meta"].get("title") or n, "description": p["meta"].get("description", ""),
            "body": p["body"], "text": text, "dir": str(f.parent),
            "on": n not in set(_state().get("off") or []), "files": files(n)}


def files(name: str) -> list[str]:
    """Дополнительные файлы скилла (шаблоны и т.п.), пути относительно папки скилла."""
    n = find(name)
    if not n:
        return []
    d = DIR / n
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*")
                  if p.is_file() and p.name not in ("SKILL.md", ".previous.md") and not p.name.endswith(".previous"))


def _safe(name: str, rel: str) -> Path:
    n = find(name)
    if not n:
        raise ValueError("нет такого скилла")
    d = (DIR / n).resolve()
    rel = (rel or "").replace("\\", "/").strip("/")
    if not rel.endswith(".md"):
        rel += ".md"
    p = (d / rel).resolve()
    if d not in p.parents or p.name == "SKILL.md":
        raise ValueError("так нельзя: файл вне скилла")
    return p


def file_get(name: str, rel: str) -> str:
    return _safe(name, rel).read_text(encoding="utf-8")


def file_save(name: str, rel: str, text: str) -> str:
    p = _safe(name, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.with_name(p.name + ".previous").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    p.write_text(text.strip() + "\n", encoding="utf-8")
    return p.relative_to((DIR / find(name)).resolve()).as_posix()


def templates(name: str) -> list[dict]:
    """Шаблоны скилла (папка templates): [{id, title, keywords, body}]."""
    n = find(name)
    out = []
    if not n:
        return out
    for f in sorted((DIR / n / "templates").glob("*.md")):
        p = parse(f.read_text(encoding="utf-8"))
        out.append({"id": f.stem, "title": p["meta"].get("title") or f.stem, "keywords": p["meta"].get("keywords", ""),
                    "body": p["body"]})
    return out


def save(name: str, text: str) -> str:
    """Сохранить SKILL.md (целиком, со шапкой). Возвращает имя папки."""
    p = parse(text)
    n = slug(p["meta"].get("name") or name)
    if not p["meta"].get("description"):
        raise ValueError("в скилле нет описания (description) — модель не поймёт, когда его применять")
    d = DIR / n
    d.mkdir(parents=True, exist_ok=True)
    f = d / "SKILL.md"
    if f.exists():                                   # прошлая версия — рядом, на случай «верни как было»
        (d / ".previous.md").write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    if p["meta"].get("name") != n:
        text = compose(n, p["meta"].get("description", ""), p["body"], p["meta"].get("title", ""))
    f.write_text(text, encoding="utf-8")
    return n


def set_on(name: str, on: bool) -> bool:
    n = find(name)
    if not n:
        return False
    st = _state()
    off = set(st.get("off") or [])
    (off.discard if on else off.add)(n)
    st["off"] = sorted(off)
    _save_state(st)
    return True


def delete(name: str) -> bool:
    n = find(name)
    if not n:
        return False
    TRASH.mkdir(parents=True, exist_ok=True)
    shutil.move(str(DIR / n), str(TRASH / f"{n}-{time.strftime('%Y%m%d-%H%M%S')}"))
    set_on(n, True)
    return True


def catalog(limit: int = 40) -> str:
    """Список для промптов: «- имя (заголовок): когда применять»."""
    xs = items(include_off=False)[:limit]
    return "\n".join(f"- {x['name']} ({x['title']}): {x['description']}" for x in xs)


def open_text(name: str) -> str:
    s = get(name)
    if not s:
        return f"Скилла «{name}» нет. Есть: " + ", ".join(x["name"] for x in items(False))
    if not s["on"]:
        return f"Скилл «{s['title']}» выключен пользователем."
    fl = files(s["name"])
    extra = ("\n\nФайлы скилла (папка " + s["dir"] + "): " + ", ".join(fl)) if fl else ""
    return f"СКИЛЛ «{s['title']}» — следуй этой инструкции:\n\n{s['body']}{extra}"


def claude_dirs() -> list[Path]:
    """Где Claude Code ищет скиллы: у подписки — своя папка входа, у API — обычная ~/.claude."""
    home = Path.home()
    return [home / ".jarvis" / "claude-sub" / "skills", home / ".claude" / "skills"]


def sync_claude():
    """Включённые скиллы → папки скиллов Claude Code (с приставкой jarvis-); выключенные и удалённые — убрать."""
    want = {x["name"] for x in items(include_off=False)}
    for target in claude_dirs():
        try:
            if not target.parent.exists():
                continue
            target.mkdir(parents=True, exist_ok=True)
            for d in target.glob(PREFIX + "*"):
                if d.is_dir() and d.name[len(PREFIX):] not in want:
                    shutil.rmtree(d, ignore_errors=True)
            for n in want:
                dst = target / (PREFIX + n)
                if dst.exists():
                    shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(DIR / n, dst, ignore=shutil.ignore_patterns(".previous.md", "*.previous"))
                f = dst / "SKILL.md"                         # имя в шапке — как у папки, иначе Claude Code его не примет
                p = parse(f.read_text(encoding="utf-8"))
                f.write_text(compose(PREFIX + n, p["meta"].get("description", ""), p["body"], p["meta"].get("title", "")),
                             encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"[скиллы] не скопировал в {target}: {e}")
