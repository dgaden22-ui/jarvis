"""Проекты и импорт истории из Claude — внутренняя часть умения plugins/projects.py.

Панель проектов в окне Джарвиса: создание, переименование, удаление, выбор проекта.
Импорт чатов из экспорта данных Claude (conversations.json из архива экспорта).

Хранилище:
  data/projects.json                      — список проектов;
  data/conversations/<код проекта>/*.json — разговоры проекта (без проекта — прямо в data/conversations/);
  data/claude_import.json                 — журнал импортов.
"""
import safe_io
import json
import re
import threading
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
PROJECTS = DATA / "projects.json"
IMPORT_LOG = DATA / "claude_import.json"


def _stamp(value):
    """Дата из экспорта Claude (ISO-строка или число) -> секунды эпохи."""
    if value is None:
        return time.time()
    if isinstance(value, (int, float)):
        v = float(value)
        return v / 1000.0 if v > 1e11 else v
    s = str(value).strip()
    if not s:
        return time.time()
    s = s.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except ValueError:
            continue
    return time.time()


def _text_of(msg):
    """Текст сообщения: content бывает строкой или списком блоков (text, thinking, tool_use)."""
    c = msg.get("content", msg.get("text", ""))
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for b in c:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict) and b.get("type", "text") == "text" and b.get("text"):
                parts.append(b["text"])
        return "\n\n".join(parts)
    if isinstance(c, dict):
        return str(c.get("text", "") or "")
    return ""


def _flat_messages(conv):
    """Сообщения диалога по порядку (chat_messages или ветка с children)."""
    out = []

    def walk(msgs):
        for m in msgs or []:
            if not isinstance(m, dict):
                continue
            role = m.get("role") or m.get("sender") or ("assistant" if m.get("type") == "assistant" else "user")
            role = "assistant" if role in ("assistant", "bot") else "user"
            text = _text_of(m).strip()
            if text:
                out.append({"role": role, "text": text,
                            "ts": _stamp(m.get("created_at") or m.get("updated_at") or m.get("time"))})
            if m.get("children") and not conv.get("chat_messages"):
                walk(m["children"])

    walk(conv.get("chat_messages") or conv.get("messages") or [])
    out.sort(key=lambda m: m["ts"])
    return out


class Projects:
    """Проекты как в Claude: у каждого имя и своя папка разговоров."""

    def __init__(self, conversations):
        self.conv = conversations
        self.convdir = conversations.dir
        self.lock = threading.RLock()
        self.items = []
        self._load()

    def _load(self):
        try:
            d = json.loads(PROJECTS.read_text(encoding="utf-8"))
            self.items = [p for p in d.get("items", []) if p.get("id") and p.get("name")]
        except (OSError, ValueError):
            self.items = []

    def _save(self):
        with self.lock:
            tmp = PROJECTS.with_suffix(".tmp")
            tmp.write_text(json.dumps({"items": self.items}, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(PROJECTS)

    def dir_for(self, pid):
        p = self.get(pid)
        if not p:
            return self.convdir
        folder = re.sub(r"[^A-Za-z0-9_-]+", "", p.get("code") or "") or "project"
        return self.convdir / folder

    def get(self, pid):
        if not pid:
            return None
        return next((p for p in self.items if p["id"] == pid), None)

    def list(self):
        out = []
        for p in self.items:
            d = self.dir_for(p["id"])
            files = list(d.glob("*.json")) if d.is_dir() else []
            msgs = 0
            for f in files:
                c = self.conv.load(f.stem, d)
                if c:
                    msgs += len(c.get("messages") or [])
            item = dict(p)
            item["count"] = len(files)
            item["messages"] = msgs
            out.append(item)
        return out

    def _code(self, name):
        base = re.sub(r"[^A-Za-z0-9_-]+", "-",
                      name.encode("ascii", "ignore").decode("ascii")).strip("-").lower()
        base = base or ("p" + uuid.uuid4().hex[:6])
        code, n = base, 2
        while any(p.get("code") == code for p in self.items):
            code = "%s-%d" % (base, n)
            n += 1
        return code

    def create(self, name, description="", claude_uuid=None):
        name = (name or "").strip()[:80]
        if not name:
            raise ValueError("Название проекта пустое")
        with self.lock:
            p = {"id": uuid.uuid4().hex[:12], "name": name,
                 "description": (description or "").strip()[:300],
                 "code": self._code(name), "created": time.time()}
            if claude_uuid:
                p["claude_uuid"] = claude_uuid
            self.items.append(p)
            self.items.sort(key=lambda x: x["name"].lower())
            self._save()
            self.dir_for(p["id"]).mkdir(parents=True, exist_ok=True)
        return p

    def rename(self, pid, name=None, description=None):
        p = self.get(pid)
        if not p:
            raise ValueError("Проект не найден")
        with self.lock:
            if name is not None and name.strip():
                p["name"] = name.strip()[:80]
            if description is not None:
                p["description"] = description.strip()[:300]
            self.items.sort(key=lambda x: x["name"].lower())
            self._save()
        return p

    def delete(self, pid):
        """Удалить проект вместе с его разговорами (папка уходит в Корзину)."""
        p = self.get(pid)
        if not p:
            return False
        d = self.dir_for(pid)
        with self.lock:
            self.items = [x for x in self.items if x["id"] != pid]
            self._save()
        if d != self.convdir and d.is_dir():
            try:
                from win_utils import recycle
                if recycle(d):
                    return True
            except Exception:
                pass
            try:
                for f in d.glob("*.json"):
                    f.unlink()
                d.rmdir()
            except OSError:
                pass
        return True


# ----------------------------------------------------------------- импорт Claude
def _open_export(path):
    """Файл экспорта: conversations.json или zip-архив, где он лежит."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith("conversations.json")]
            if not names:
                names = [n for n in z.namelist()
                         if n.lower().endswith(".json") and "conversation" in n.lower()]
            if not names:
                raise ValueError("В архиве нет conversations.json — это не экспорт данных Claude")
            names.sort(key=len)
            return z.read(names[0])
    return path.read_bytes()


def _load_json(path):
    raw = _open_export(path)
    for enc in ("utf-8-sig", "utf-8", "utf-16"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeDecodeError, ValueError):
            continue
    raise ValueError("Не удалось прочитать JSON: файл повреждён или это не conversations.json")


def parse_export(path):
    """Разобрать экспорт: диалоги и (если есть) проекты. Формат Claude:
    [{"uuid", "name", "created_at", "updated_at", "chat_messages": [{"sender", "text", ...}]}, ...]
    Понимает и {"conversations": [...]}, и отдельные объекты project/project_uuid."""
    data = _load_json(Path(path))
    projects = []
    if isinstance(data, dict):
        for key in ("projects", "project"):
            if isinstance(data.get(key), list):
                projects = [p for p in data[key] if isinstance(p, dict)]
        for key in ("conversations", "chats", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    convs = []
    for c in data:
        if not isinstance(c, dict):
            continue
        msgs = _flat_messages(c)
        title = (c.get("name") or c.get("title") or "").strip()
        if not title and msgs:
            title = msgs[0]["text"][:60]
        pj = c.get("project") if isinstance(c.get("project"), dict) else {}
        convs.append({
            "uuid": str(c.get("uuid") or c.get("id") or uuid.uuid4().hex),
            "title": title[:120],
            "created": _stamp(c.get("created_at") or (msgs[0]["ts"] if msgs else None)),
            "updated": _stamp(c.get("updated_at") or (msgs[-1]["ts"] if msgs else None)),
            "messages": msgs,
            "project_uuid": pj.get("uuid") or c.get("project_uuid"),
            "project_name": pj.get("name") or c.get("project_name"),
            "project_desc": pj.get("description"),
        })
    known = set(c["project_uuid"] for c in convs if c.get("project_uuid"))
    for p in projects:                      # проекты, в которых пока нет чатов
        if p.get("uuid") and p["uuid"] not in known and p.get("name"):
            convs.append({"uuid": "", "title": "", "created": _stamp(p.get("created_at")),
                          "updated": _stamp(p.get("updated_at")), "messages": [],
                          "project_uuid": p["uuid"], "project_name": p["name"],
                          "project_desc": p.get("description")})
    convs.sort(key=lambda c: c["created"])
    return {"conversations": convs}


def preview(path, limit=8):
    """Что будет импортировано — показываем в окне до импорта."""
    convs = parse_export(path)["conversations"]
    with_msgs = [c for c in convs if c["messages"]]
    total = sum(len(c["messages"]) for c in with_msgs)
    names = {}
    for c in convs:
        if c.get("project_name"):
            names[c["project_name"]] = names.get(c["project_name"], 0) + 1
    first = []
    for c in with_msgs[:limit]:
        first.append({"title": c["title"],
                      "when": datetime.fromtimestamp(c["created"]).strftime("%d.%m.%Y"),
                      "count": len(c["messages"]), "project": c.get("project_name") or ""})
    return {"file": Path(path).name, "conversations": len(with_msgs), "messages": total,
            "projects": [{"name": k, "count": v} for k, v in sorted(names.items())],
            "first": first}


def _imported_uuids(projects):
    """Какие диалоги Claude уже импортированы (чтобы не дублировать при повторном импорте)."""
    done = set()
    folders = [projects.convdir] + [d for d in projects.convdir.glob("*") if d.is_dir()]
    for folder in folders:
        for f in folder.glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and d.get("claude_uuid"):
                done.add(d["claude_uuid"])
    return done


def _save_conversation(projects, pid, c, exists):
    """Записать один диалог Claude как разговор Джарвиса. Возвращает (создан, сколько сообщений)."""
    if not c["messages"] or (c["uuid"] and c["uuid"] in exists):
        return False, 0
    msgs = [{"role": m["role"], "text": m["text"], "ts": m["ts"]} for m in c["messages"]]
    msgs[0]["source"] = "claude"
    cid = datetime.fromtimestamp(c["created"]).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    data = {"id": cid, "title": c["title"], "started": c["created"], "updated": c["updated"],
            "session_id": None, "messages": msgs, "source": "claude", "claude_uuid": c["uuid"],
            "project": pid}
    folder = projects.dir_for(pid)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        safe_io.write_text((folder / (cid + ".json")), json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        return False, 0
    return True, len(msgs)


def import_export(path, projects):
    """Импорт экспорта Claude: проекты создаём по именам, диалоги кладём в нужный проект."""
    convs = parse_export(path)["conversations"]
    existing = _imported_uuids(projects)
    by_name = dict((p["name"].strip().lower(), p) for p in projects.items)
    by_uuid = dict((p["claude_uuid"], p) for p in projects.items if p.get("claude_uuid"))
    created_projects = []

    def project_for(c):
        puuid, pname = c.get("project_uuid"), (c.get("project_name") or "").strip()
        if not puuid and not pname:
            return None
        p = (by_uuid.get(puuid) if puuid else None) or (by_name.get(pname.lower()) if pname else None)
        if not p and pname:
            p = projects.create(pname, c.get("project_desc") or "", claude_uuid=puuid)
            by_name[pname.lower()] = p
            if puuid:
                by_uuid[puuid] = p
            created_projects.append(p["name"])
        return p

    created_convs = skipped = total = 0
    for c in convs:
        p = project_for(c)
        ok, n = _save_conversation(projects, (p or {}).get("id"), c, existing)
        if ok:
            created_convs += 1
            total += n
            existing.add(c["uuid"])
        elif c["messages"]:
            skipped += 1
    entry = {"when": time.time(), "file": Path(path).name, "conversations": created_convs,
             "messages": total, "skipped": skipped, "projects": created_projects}
    try:
        try:
            log = json.loads(IMPORT_LOG.read_text(encoding="utf-8"))
            if not isinstance(log, list):
                log = []
        except (OSError, ValueError):
            log = []
        log.append(entry)
        safe_io.write_text(IMPORT_LOG, json.dumps(log[-30:], ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return entry
