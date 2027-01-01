"""Треды агента (23.12.2026, просьба пользователь): каждая задача — отдельный тред с памятью, как в Claude.

• Тред: переписка (просьба, сообщения агента, вопросы, итоги), готовые файлы, рабочая папка, номер.
• Память: продолжение идёт с того же места.
    Claude   — тот же сеанс (claude --resume <id>);
    ChatGPT  — тот же сеанс Codex (codex exec resume <id>);
    DeepSeek, Gemini — сохранённая переписка с моделью (data/agent_history/).
  Если сеанс недоступен, сменился движок или работала схема из нескольких агентов — агент получает
  переписку треда текстом и ту же рабочую папку.
• Хранится в data/agent_threads.json. Окно — static/agentwork_v1.js, маршруты — server_parts/team_settings.py.
Откат: data\\self_backups\\20261222-agent-threads\\.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import safe_io

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "agent_threads.json"
HISTORY = ROOT / "data" / "agent_history"
VERSIONS = ROOT / "data" / "agent_versions"     # прежние версии файлов: «Вернуть как было»
MAX_VERSIONS = 15
MAX_VERSION_SIZE = 100 * 1024 * 1024
KEEP = 80                    # сколько тредов храним (старые закрытые удаляются первыми)
MAX_MSGS = 300
CONTEXT_CHARS = 14_000       # сколько переписки отдаём агенту, если продолжить сеанс нельзя

_lock = threading.RLock()
_db: dict | None = None

VIEW_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".pdf", ".html", ".htm", ".mp4", ".webm", ".mov",
            ".mp3", ".wav", ".m4a", ".ogg", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".rtf", ".txt", ".md",
            ".csv", ".json", ".py", ".js", ".css", ".srt", ".xml", ".zip", ".apk", ".stl"}
# эти файлы в тред не попадают никогда: ключи, входы, личные данные самого Джарвиса
_SECRET = re.compile(r"keys\.env|\.session|\.pem$|\.key$|config\.ini$|users\.json|google_\w*\.json|tgbot\.json|token", re.I)


# ------------------------------------------------------------------ хранение
def _load() -> dict:
    global _db
    if _db is None:
        try:
            _db = json.loads(FILE.read_text(encoding="utf-8"))
            if not isinstance(_db.get("threads"), list):
                raise ValueError("нет списка тредов")
        except FileNotFoundError:
            _db = {"next": 1, "threads": []}
        except (OSError, ValueError) as e:
            print(f"[треды] файл не прочитался, начинаю новый: {e}", file=sys.stderr)
            try:
                FILE.replace(FILE.with_suffix(".broken.json"))
            except OSError:
                pass
            _db = {"next": 1, "threads": []}
        for t in _db["threads"]:                       # Джарвис перезапускался посреди работы
            if t.get("state") in ("running", "queued"):
                t["state"] = "interrupted"
                _push(t, "note", "Джарвис перезапустился, и задача прервалась. Её можно продолжить с того же места.")
        _from_journal(_db)
    return _db


def _from_journal(db: dict):
    """Один раз: задачи, сделанные до появления тредов, — в список тредов, чтобы к ним можно было вернуться."""
    if db.get("journal_in"):
        return
    try:
        old = json.loads((ROOT / "data" / "agent_journal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    first = min([t.get("created") or 0 for t in db["threads"]] or [time.time()])
    for e in old if isinstance(old, list) else []:
        text, began = str(e.get("request") or e.get("task") or "").strip(), float(e.get("t") or 0)
        if not text or not began or e.get("source") == "тред" or began >= first:
            continue
        end, ok = float(e.get("finished") or began), bool(e.get("ok"))
        t = {"id": db["next"], "title": title_of(text), "created": began, "updated": end, "source": e.get("source") or "окно",
             "key": "", "state": "done" if ok else "error" if e.get("status") == "error" else "stopped", "msgs": [], "files": [],
             "sessions": {}, "workdir": e.get("workdir") or "", "seq": 0, "unread": False, "archived": False, "quiet": False}
        db["next"] += 1
        _push(t, "user", text)["t"] = began
        ns = [_file(t, p) for p in collect_files({"workdir": t["workdir"], "started": began, "result": e.get("result")})]
        _push(t, "agent", e.get("result") or "Готово.", final=True, ok=ok, stopped=t["state"] == "stopped", engine=e.get("engine") or "",
              seconds=int(e.get("seconds") or 0), files=[n for n in ns if n])["t"] = end
        t["updated"] = end
        db["threads"].append(t)
    db["journal_in"] = True
    _save()


def _save():
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(FILE, json.dumps(_db, ensure_ascii=False, indent=0), encoding="utf-8")
    except OSError as e:
        print(f"[треды] не записались: {e}", file=sys.stderr)


def _find(tid) -> dict | None:
    try:
        tid = int(tid)
    except (TypeError, ValueError):
        return None
    return next((t for t in _load()["threads"] if t["id"] == tid), None)


def _push(t: dict, who: str, text: str, **extra) -> dict:
    t["seq"] = int(t.get("seq") or 0) + 1
    m = {"n": t["seq"], "who": who, "text": str(text or "").strip()[:12_000], "t": time.time(), **extra}
    t.setdefault("msgs", []).append(m)
    del t["msgs"][:-MAX_MSGS]
    t["updated"] = m["t"]
    return m


def title_of(text: str) -> str:
    """Короткое имя треда из просьбы."""
    s = re.sub(r"^\s*(?:джарвис[\s,]+)?(?:агент\w*[\s:,.—-]+)?", "", str(text or ""), flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 60:
        s = s[:60].rsplit(" ", 1)[0].rstrip(" ,.;:—-") + "…"
    return (s[:1].upper() + s[1:]) if s else "Задача"


# ------------------------------------------------------------------ жизнь треда
def create(text: str, source: str = "окно", key: str = "", quiet: bool = False) -> int:
    """Новый тред. key — у повторяющихся поручений: они всегда попадают в один и тот же тред."""
    with _lock:
        db = _load()
        t = next((x for x in db["threads"] if key and x.get("key") == key), None)
        if t is None:
            t = {"id": db["next"], "title": title_of(text), "created": time.time(), "updated": time.time(), "source": source,
                 "key": key, "state": "queued", "msgs": [], "files": [], "sessions": {}, "workdir": "", "seq": 0,
                 "unread": False, "archived": False, "quiet": bool(quiet)}
            db["next"] += 1
            db["threads"].append(t)
            _prune(db)
        t["archived"] = False
        t.pop("deleted", None)
        _push(t, "user", text)
        _save()
        return t["id"]


def _prune(db: dict):
    extra = len(db["threads"]) - KEEP
    if extra <= 0:
        return
    old = sorted((t for t in db["threads"] if t.get("state") not in ("running", "queued")),
                 key=lambda t: (not t.get("deleted"), bool(t.get("pinned")), not t.get("archived"), t.get("updated") or 0))[:extra]
    for t in old:
        _drop(db, t)


def _drop(db: dict, t: dict):
    db["threads"].remove(t)
    shutil.rmtree(VERSIONS / f"t{t['id']}", ignore_errors=True)
    for f in HISTORY.glob(f"t{t['id']}_*.json"):
        try:
            f.unlink()
        except OSError:
            pass


def delete(tid) -> bool:
    """Удалить тред в корзину: 30 дней его можно вернуть. Готовые файлы в папках остаются в любом случае."""
    with _lock:
        t = _find(tid)
        if not t:
            return False
        if t.get("state") in ("running", "queued"):
            raise ValueError("Задача ещё выполняется. Сначала остановите её.")
        t["deleted"] = time.time()
        _save()
        return True


TRASH_DAYS = 30


def trash() -> list[dict]:
    """Корзина: удалённые (30 дней) и раньше убранные из списка треды."""
    with _lock:
        db = _load()
        old = [t for t in db["threads"] if t.get("deleted") and time.time() - t["deleted"] > TRASH_DAYS * 86400]
        for t in old:
            _drop(db, t)
        if old:
            _save()
        ts = [t for t in db["threads"] if (t.get("deleted") or t.get("archived")) and not t.get("quiet")]
        return [{"id": t["id"], "title": t["title"], "deleted": t.get("deleted") or 0, "count": len(t["msgs"])}
                for t in sorted(ts, key=lambda t: -(t.get("deleted") or t.get("updated") or 0))]


def restore_thread(tid) -> bool:
    with _lock:
        t = _find(tid)
        if t:
            t.pop("deleted", None)
            t["archived"] = False
            _save()
        return bool(t)


def erase(tid) -> bool:
    """Удалить насовсем — только то, что уже в корзине."""
    with _lock:
        t = _find(tid)
        if not t or not (t.get("deleted") or t.get("archived")):
            return False
        _drop(_load(), t)
        _save()
        return True


def add(tid, who: str, text: str, **extra):
    with _lock:
        t = _find(tid)
        if t:
            _push(t, who, text, **extra)
            if who in ("agent", "question", "file"):
                t["unread"] = True
            _save()


def add_user(tid, text: str, task: str = "") -> int:
    """Сообщение пользователя в тред → его номер. task — что получил агент, если это не только слова (вложения)."""
    with _lock:
        t = _find(tid)
        m = _push(t, "user", text)
        if task and task.strip() != m["text"]:
            m["task"] = task[:24_000]
        t["archived"] = False
        t.pop("deleted", None)
        _save()
        return m["n"]


def keep_task(tid, task: str):
    """Задача целиком (вложения, прежние реплики) — к последнему сообщению: пригодится для «Исправить и повторить»."""
    with _lock:
        t = _find(tid)
        m = next((m for m in reversed((t or {}).get("msgs") or []) if m["who"] == "user"), None)
        if m and task and task.strip() != m["text"]:
            m["task"] = task[:24_000]
            _save()


def _retask(m: dict, text: str) -> str:
    """Прежняя задача с новым текстом просьбы; вложения остаются, прежнее толкование Джарвиса — нет."""
    task, old = str(m.get("task") or ""), m["text"]
    if not task:
        return text
    if text != old:
        task = re.sub(r"\n*=== КАК ПОНЯЛ ЗАДАЧУ ДЖАРВИС.*?(?=\n\nСделай готовый результат|\Z)", "", task, flags=re.S)
        task = re.sub(r"\n\(Как понял Джарвис: .*?\)(?=\n|\Z)", "", task, flags=re.S)
    if old in task:
        return task.replace(old, text, 1)
    return text + "".join("\n" + x for x in re.findall(r"(?m)^\[Приложен файл: .*\]$", task))


def rewind(tid, n: int, text: str) -> dict:
    """Пользователь исправил своё сообщение n: всё с этого места — прежняя попытка (видна свёрнутой, агент её не помнит).
    → {"n": номер нового сообщения, "first": это была сама просьба, "task": задача для агента}"""
    with _lock:
        t = _find(tid)
        m = next((m for m in (t or {}).get("msgs", []) if m["n"] == int(n)), None)
        if not m or m["who"] != "user" or m.get("old"):
            raise ValueError("это сообщение исправить нельзя")
        first = not any(x["who"] == "user" and x["n"] < m["n"] and not x.get("old") for x in t["msgs"])
        k = max([int(x.get("old") or 0) for x in t["msgs"]] or [0]) + 1
        for x in t["msgs"]:
            if x["n"] >= m["n"] and not x.get("old"):
                x["old"] = k
        task = _retask(m, text)
        if first and t["title"] == title_of(m["text"]):
            t["title"] = title_of(text)
        t["sessions"] = {}                            # память движков — о прежней попытке
        for f in HISTORY.glob(f"t{t['id']}_*.json"):
            try:
                f.unlink()
            except OSError:
                pass
        new = _push(t, "user", text)
        if task != new["text"]:
            new["task"] = task
        t["archived"] = False
        t.pop("deleted", None)
        _save()
        return {"n": new["n"], "first": first, "task": task}


def session(tid, engine: str) -> str:
    """Номер сеанса движка в этом треде; пусто — продолжать нечего."""
    t = get(tid) if tid else None
    sid = str((((t or {}).get("sessions") or {}).get(engine) or {}).get("id") or "")
    if sid and engine in ("deepseek", "gemini") and not history_file(tid, engine).exists():
        return ""
    return sid


def get(tid) -> dict | None:
    with _lock:
        t = _find(tid)
        return json.loads(json.dumps(t, ensure_ascii=False)) if t else None


def update(tid, **kw):
    with _lock:
        t = _find(tid)
        if t:
            t.update(kw)
            _save()


def set_session(tid, engine: str, sid: str):
    """Движок назвал свой сеанс — запоминаем сразу, чтобы продолжить и после остановки."""
    with _lock:
        t = _find(tid)
        if t and sid:
            s = t["sessions"].setdefault(engine, {"upto": 0})
            s["id"] = str(sid)
            _save()


def drop_session(tid, engine: str):
    with _lock:
        t = _find(tid)
        if t and t["sessions"].pop(engine, None) is not None:
            _save()


def started(job: dict):
    with _lock:
        t = _find(job.get("thread"))
        if t:
            t["state"] = "running"
            t["updated"] = time.time()
            t["job"] = job["id"]
            for f in t["files"]:                 # вдруг файл поправили руками — эту версию тоже можно вернуть
                _snapshot(t, f, "до этой правки")
            _save()


def finished(job: dict):
    """Задача закончилась: итог и готовые файлы — в тред."""
    tid = job.get("thread")
    if not tid:
        return
    files = collect_files(job)
    with _lock:
        t = _find(tid)
        if not t:
            return
        ok = bool(job.get("ok", True)) and job.get("status") != "error"
        t["state"] = "stopped" if job.get("stopped") else ("done" if ok else "error")
        if job.get("workdir"):
            t["workdir"] = job["workdir"]
        ns = [_file(t, p) for p in files]
        for f in t["files"]:
            _snapshot(t, f, "агент закончил" if ok else "агент прервался")
        _push(t, "agent", job.get("result") or "Готово.", final=True, ok=ok, stopped=bool(job.get("stopped")),
              engine=job.get("engine", ""), seconds=int((job.get("finished") or time.time()) - (job.get("started") or time.time())),
              check=job.get("check") or "",
              files=[n for n in ns if n])
        s = t["sessions"].get(job.get("engine"))
        if s:
            s["upto"] = t["seq"]                 # всё до этого места движок уже помнит сам
        t["unread"] = True
        _save()


# ------------------------------------------------------------------ память: что передать движку
def transcript(tid, after: int = 0, before: int | None = None) -> str:
    t = get(tid)
    if not t:
        return ""
    who = {"user": "Пользователь", "agent": "Агент", "question": "Агент спросил", "file": "Агент прислал файл", "note": "Заметка"}
    lines = [f"{who.get(m['who'], m['who'])}: {m['text'][:4000]}" for m in t["msgs"]
             if m["n"] > after and (before is None or m["n"] < before) and not m.get("old")]
    text = "\n\n".join(lines)
    if len(text) > CONTEXT_CHARS:                       # начало (сама просьба) и самое свежее
        text = text[:3000] + "\n\n…[середина переписки пропущена]…\n\n" + text[-(CONTEXT_CHARS - 3000):]
    return text


def followup(job: dict, engine: str, text: str, resume: bool = True) -> tuple[str, str]:
    """Продолжение треда → (id сеанса или "", задача для движка)."""
    t = get(job.get("thread"))
    if not t:
        return "", text
    first = int(job.get("_msg_n") or 0)                # сообщение, с которого начинается этот запуск
    s = t["sessions"].get(engine) or {}
    sid = s.get("id", "") if resume else ""
    if sid and engine in ("deepseek", "gemini") and not history_file(t["id"], engine).exists():
        sid = ""
    missed = transcript(t["id"], int(s.get("upto") or 0) if sid else 0, first or None)
    head = ""
    if missed:
        head = ("[Это продолжение прежней работы. "
                + ("Пока тебя не было, в треде произошло вот что" if sid else "Вот вся переписка треда") + ":\n\n" + missed + "\n]\n\n")
    if not sid:
        head += "[Начни с того, что уже сделано: посмотри рабочую папку треда и продолжай оттуда, не с нуля.]\n\n"
    wd = f"\n\n(Рабочая папка треда прежняя: {t['workdir']}, готовое клади в её подпапку result.)" if t.get("workdir") else ""
    return sid, head + "=== НОВОЕ СООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ В ЭТОМ ТРЕДЕ ===\n" + text + wd


def history_file(tid, engine: str) -> Path:
    return HISTORY / f"t{int(tid)}_{engine}.json"


def load_history(tid, engine: str) -> list[dict]:
    try:
        d = json.loads(history_file(tid, engine).read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def save_history(tid, engine: str, messages: list[dict]):
    """Переписка с моделью без системного промпта и картинок; у каждого вызова инструмента есть ответ."""
    out: list[dict] = []
    msgs = [m for m in messages if m.get("role") != "system"]
    for i, m in enumerate(msgs):
        if isinstance(m.get("content"), list):
            txt = " ".join(str(p.get("text") or "") for p in m["content"] if p.get("type") == "text")
            m = {**m, "content": (txt + " [снимок не сохранён]").strip()}
        out.append(m)
        if m.get("tool_calls"):
            have = set()
            for n in msgs[i + 1:]:
                if n.get("role") != "tool":
                    break
                have.add(n.get("tool_call_id"))
            lost = [tc for tc in m["tool_calls"] if tc.get("id") not in have]
            m["_lost"] = [tc.get("id") for tc in lost]
    fixed: list[dict] = []
    waiting: list = []
    for m in out:
        if m.get("role") != "tool" and waiting:
            fixed += [{"role": "tool", "tool_call_id": x, "content": "Принято."} for x in waiting]
            waiting = []
        waiting = m.pop("_lost", []) or waiting
        fixed.append(m)
    fixed += [{"role": "tool", "tool_call_id": x, "content": "Принято."} for x in waiting]
    try:
        HISTORY.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(history_file(tid, engine), json.dumps(fixed, ensure_ascii=False), encoding="utf-8")
        set_session(tid, engine, "history")
    except (OSError, TypeError, ValueError) as e:
        print(f"[треды] память {engine} не записалась: {e}", file=sys.stderr)


# ------------------------------------------------------------------ файлы треда
def _allowed(p: Path) -> bool:
    try:
        r = p.resolve()
    except OSError:
        return False
    if r.suffix.lower() not in VIEW_EXT or _SECRET.search(r.name):
        return False
    try:
        rel = r.relative_to((ROOT / "data").resolve())
        return rel.parts[:1] == ("uploads",)             # из data\ самого Джарвиса — только вложения
    except ValueError:
        return True


def _file(t: dict, p: Path) -> int:
    """Файл → его номер в треде (0 — нельзя показывать)."""
    if not _allowed(p) or not p.is_file():
        return 0
    path = str(p.resolve())
    f = next((x for x in t["files"] if x["path"].lower() == path.lower()), None)
    if f is None:
        f = {"n": max([x["n"] for x in t["files"]] or [0]) + 1, "path": path, "name": p.name}
        t["files"].append(f)
    f["t"], f["size"] = time.time(), p.stat().st_size
    return f["n"]


def add_file(tid, path, note: str = "") -> int:
    with _lock:
        t = _find(tid)
        if not t:
            return 0
        n = _file(t, Path(path))
        if n:
            _snapshot(t, next(x for x in t["files"] if x["n"] == n), "агент прислал")
            _push(t, "file", note or Path(path).name, files=[n])
            t["unread"] = True
            _save()
        return n


def file_path(tid, n) -> Path | None:
    t = get(tid)
    f = next((x for x in (t or {}).get("files", []) if x["n"] == int(n)), None)
    p = Path(f["path"]) if f else None
    return p if p and p.is_file() and _allowed(p) else None


# ------------------------------------------------------------------ версии файлов
def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def _version_file(tid, n, v: dict) -> Path:
    return VERSIONS / f"t{int(tid)}" / f"f{int(n)}" / v["file"]


def _snapshot(t: dict, f: dict, label: str) -> bool:
    """Сохранить нынешнее содержимое файла, если оно отличается от последней версии."""
    p = Path(f["path"])
    try:
        st = p.stat()
        if not _allowed(p) or st.st_size > MAX_VERSION_SIZE:
            return False
        vs = f.setdefault("vers", [])
        mark = [st.st_size, st.st_mtime_ns]
        if vs and f.get("mark") == mark:
            return False
        sha = _sha(p)
        if vs and vs[-1]["sha"] == sha:
            f["mark"] = mark
            return False
        k = (vs[-1]["k"] if vs else 0) + 1
        v = {"k": k, "t": time.time(), "label": label, "sha": sha, "file": f"{k}{p.suffix.lower()}"}
        dst = _version_file(t["id"], f["n"], v)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dst)
        vs.append(v)
        f["mark"] = mark
        for old in vs[:-MAX_VERSIONS]:
            _version_file(t["id"], f["n"], old).unlink(missing_ok=True)
        del vs[:-MAX_VERSIONS]
        return True
    except OSError as e:
        print(f"[треды] версия {p.name} не сохранилась: {e}", file=sys.stderr)
        return False


def version_path(tid, n, k) -> Path | None:
    f = next((x for x in (get(tid) or {}).get("files", []) if x["n"] == int(n)), None)
    v = next((x for x in (f or {}).get("vers", []) if x["k"] == int(k)), None)
    p = _version_file(tid, n, v) if v else None
    return p if p and p.is_file() else None


def restore(tid, n, k: int = 0) -> dict:
    """Вернуть файл к версии k (0 — к предыдущей). Нынешнее содержимое тоже остаётся версией."""
    with _lock:
        t = _find(tid)
        f = next((x for x in (t or {}).get("files", []) if x["n"] == int(n)), None)
        if not f:
            raise ValueError("такого файла в треде нет")
        if t.get("state") == "running":
            raise ValueError("агент ещё работает с файлами этого треда, дождитесь конца или остановите его")
        p = Path(f["path"])
        if not _allowed(p):
            raise ValueError("этот файл менять нельзя")
        if p.exists():
            _snapshot(t, f, "перед возвратом")
        vs = f.get("vers") or []
        v = next((x for x in vs if x["k"] == int(k)), None) if k else (vs[-2] if len(vs) > 1 else None)
        src = _version_file(tid, n, v) if v else None
        if not src or not src.is_file():
            raise ValueError("прежней версии этого файла нет")
        when = time.strftime("%d.%m %H:%M", time.localtime(v["t"]))
        tmp = p.with_name(p.name + ".jarvis-tmp")
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, tmp)
            tmp.replace(p)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            _save()
            raise ValueError("файл открыт в другой программе: закройте его там и попробуйте ещё раз") from None
        f["size"], f["t"] = p.stat().st_size, time.time()
        _snapshot(t, f, f"возвращена версия от {when}")
        _push(t, "note", f"Вы вернули файл «{f['name']}» к версии от {when}.")
        _save()
        return {"k": v["k"], "when": when}


_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/)[^\n\"«»*<>|?`]{2,240}?\.[A-Za-z0-9]{2,5}(?![A-Za-z0-9])")


def collect_files(job: dict) -> list[Path]:
    """Готовые файлы: подпапка result рабочей папки (новое за этот запуск) и пути, названные в отчёте."""
    out: list[Path] = []
    began = float(job.get("started") or 0) - 2
    dirs = [job.get("workdir")] + [d for d in job.get("_workdirs") or []]
    for wd in dict.fromkeys(d for d in dirs if d):
        res = Path(wd) / "result"
        try:
            items = sorted((p for p in res.rglob("*") if p.is_file() and p.stat().st_mtime >= began),
                           key=lambda p: p.stat().st_mtime, reverse=True)[:12]
            out += items
        except OSError:
            pass
    for m in _PATH_RE.findall(str(job.get("result") or "")):
        p = Path(m.strip())
        try:
            if p.is_file():
                out.append(p)
        except OSError:
            pass
    seen, uniq = set(), []
    for p in out:
        k = str(p).lower()
        if k not in seen and _allowed(p):
            seen.add(k)
            uniq.append(p)
    return uniq[:12]


# ------------------------------------------------------------------ показ
def listing(limit: int = 30, archived: bool = False) -> list[dict]:
    with _lock:
        ts = [t for t in _load()["threads"] if bool(t.get("archived")) == archived and not t.get("quiet") and not t.get("deleted")]
        order = {"running": 0, "queued": 1}
        ts.sort(key=lambda t: (order.get(t.get("state"), 2), not t.get("pinned"), -(t.get("updated") or 0)))
        out = []
        for t in ts[:limit]:
            last = next((m for m in reversed(t["msgs"]) if m["who"] != "user" and not m.get("old")), None)
            out.append({"id": t["id"], "title": t["title"], "state": t.get("state"), "updated": t.get("updated"),
                        "unread": bool(t.get("unread")), "pinned": bool(t.get("pinned")), "source": t.get("source", ""), "files": len(t["files"]),
                        "last": re.sub(r"\s+", " ", last["text"])[:140] if last else ""})
        return out


def brief() -> str:
    """Для мозга: недавние треды с номерами, чтобы «переделай» попало в нужный."""
    edge = time.time() - 36 * 3600
    names = {"running": "работает", "queued": "в очереди", "done": "готово", "error": "не вышло", "stopped": "остановлен",
             "interrupted": "прервался"}
    ts = [t for t in listing(6) if (t.get("updated") or 0) > edge]
    return "; ".join(f"{t['id']} «{t['title']}» ({names.get(t['state'], t['state'])})" for t in ts)


def search(hit) -> list[dict]:
    """Поиск внутри переписки: hit(текст) → bool. Возвращает треды с найденным сообщением, новые первыми."""
    with _lock:
        out = []
        for t in _load()["threads"]:
            if t.get("quiet") or t.get("deleted") or t.get("archived"):
                continue
            m = next((m for m in reversed(t["msgs"]) if hit(m["text"])), None)
            if m:
                out.append({"id": t["id"], "title": t["title"], "t": t.get("updated"), "text": m["text"]})
        return sorted(out, key=lambda x: -(x["t"] or 0))
