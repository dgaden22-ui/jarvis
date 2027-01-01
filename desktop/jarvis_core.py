"""
Общие службы Джарвиса, доступные плагинам через ctx["core"]:
  core.events     — очередь фраз, которые Джарвис скажет сам (напоминания и т.п.);
  core.reminders  — напоминания и таймеры (сохраняются на диск, переживают перезагрузку);
  core.memory     — факты о пользователе, которые Джарвис помнит между разговорами.
"""
from __future__ import annotations

import lang
import json
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


class JsonList:
    """Список, который сам сохраняется в JSON-файл."""

    def __init__(self, name: str):
        DATA.mkdir(exist_ok=True)
        self.path = DATA / name
        self.lock = threading.RLock()
        try:
            self.items: list = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []

    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)


class Events:
    def __init__(self):
        self.q: deque = deque()
        self.lock = threading.Lock()
        self.listeners: list = []      # кому ещё сообщать то, что Джарвис говорит сам (например, Телеграм-бот)
        self.gate = None               # режим сна: gate(text) → True — придержать до утра

    def say(self, text: str, voice: bool = True, urgent: bool = False, soon: bool = False, chat: str = ""):
        """urgent — ваши напоминания и будильники: звучат и во время сна.
        soon — важно сейчас (вопрос агента): прозвучит в ближайшую паузу, а не когда разговор закончится.
        chat — чат, к которому это относится: голосовой ответ пользователя уйдёт в него."""
        if not urgent and self.gate:
            try:
                if self.gate(text):
                    return
            except Exception:  # noqa: BLE001
                pass
        if voice:
            with self.lock:
                self.q.append({"type": "say", "text": text, "urgent": urgent or soon, "chat": chat, "ts": time.time()})
                self._trim()
        for fn in list(self.listeners):
            try:
                threading.Thread(target=fn, args=(text,), daemon=True).start()
            except Exception:  # noqa: BLE001
                pass

    def push(self, ev: dict):
        """Любое событие для окна (например, команды встроенному плееру)."""
        with self.lock:
            self.q.append({**ev, "ts": time.time()})
            self._trim()

    def has_say(self) -> bool:
        with self.lock:
            return any(e.get("type") == "say" for e in self.q)

    MAX_QUEUE = 400            # окно закрыто — очередь не должна расти без конца
    STALE_SAY = 30 * 60        # фразы старше получаса не озвучиваем пачкой (оставляем 3 последние)
    STALE_OTHER = 60           # статусы, команды плееру и вкладкам старше минуты уже не нужны

    def _trim(self):
        while len(self.q) > self.MAX_QUEUE:
            self.q.popleft()

    def pop_all(self) -> list:
        with self.lock:
            out = list(self.q)
            self.q.clear()
        now = time.time()
        old_say = [e for e in out if e.get("type") == "say" and now - e.get("ts", now) > self.STALE_SAY]
        drop = {id(e) for e in old_say[:-3]}
        drop |= {id(e) for e in out if e.get("type") != "say" and now - e.get("ts", now) > self.STALE_OTHER}
        if drop:
            print(f"[события] окно долго не забирало события — пропущено устаревших: {len(drop)}")
        return [e for e in out if id(e) not in drop]


def human_time(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    today = datetime.now().date()
    if d.date() == today:
        return f"в {d:%H:%M}"
    if (d.date() - today).days == 1:
        return f"завтра в {d:%H:%M}"
    return f"{d:%d.%m} в {d:%H:%M}"


# Эти умения требуют живого подтверждения пользователя — по расписанию их не запускаем
UNSAFE_SCHEDULED = {"power", "empty_trash", "telegram", "type_text", "files", "scene", "wake"}


class Reminders(JsonList):
    def __init__(self, events: Events, title: str):
        super().__init__("reminders.json")
        self.events = events
        self.title = title
        self._started = False
        self.on_wake = None          # включить экран и не дать уснуть снова (ставит умение wake)
        self.action_runner = None    # выполнить умение по расписанию (ставит server.py)

    def start(self):
        if not self._started:
            self._started = True
            threading.Thread(target=self._loop, daemon=True).start()

    def add(self, due: float, text: str, **extra) -> dict:
        """extra: wake=True — это будильник компьютера; action="music: play" — что сделать в это время."""
        with self.lock:
            next_id = max([r["id"] for r in self.items], default=0) + 1
            item = {"id": next_id, "due": due, "text": text, **extra}
            self.items.append(item)
            self.items.sort(key=lambda r: r["due"])
            self.save()
        return item

    def cancel(self, which: str) -> int:
        with self.lock:
            before = len(self.items)
            if which in ("all", "все", "всё"):
                self.items = []
            else:
                self.items = [r for r in self.items if str(r["id"]) != which]
            self.save()
            return before - len(self.items)

    def cancel_matching(self, prefix: str) -> int:
        with self.lock:
            before = len(self.items)
            self.items = [r for r in self.items if not r["text"].startswith(prefix)]
            self.save()
            return before - len(self.items)

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:  # noqa: BLE001 — цикл напоминаний не должен останавливаться из-за одной ошибки
                print(f"[напоминания] ошибка цикла: {e!r}")
            time.sleep(2)

    def _tick(self):
        now = time.time()
        fired = []
        with self.lock:
            for r in list(self.items):
                if r["due"] <= now:
                    fired.append(r)
                    self.items.remove(r)
            if fired:
                self.save()
        for r in fired:
            try:
                self._fire(r, now)
            except Exception as e:  # noqa: BLE001
                print(f"[напоминания] не сработало «{str(r.get('text'))[:60]}»: {e!r}")

    def _fire(self, r: dict, now: float):
        late = now - r["due"]
        cap = self.title[:1].upper() + self.title[1:]
        text = r["text"]
        if (r.get("wake") or r.get("action")) and late <= 15 * 60:
            self._fire_special(r, cap)
            return
        if text.startswith("[") and "] " in text:   # служебные (помодоро и т.п.): без «напоминаю»
            if late <= 15 * 60:
                self.events.say(f"{cap}, {text.split('] ', 1)[1]}", urgent=True)
            return
        if late > 15 * 60:   # компьютер был выключен — скажем, что пропустили
            self.events.say(f"{cap}, you missed a reminder while the computer was off: {text}" if lang.EN else
                            f"{cap}, пока компьютер был выключен, пропущено напоминание: {text}", urgent=True)
        else:
            self.events.say(f"{cap}, a reminder: {text}" if lang.EN else f"{cap}, напоминаю: {text}", urgent=True)


    def _fire_special(self, r: dict, cap: str):
        """Будильник компьютера: включить экран, поздороваться и выполнить заданное действие."""
        try:
            if r.get("wake") and self.on_wake:
                self.on_wake()
        except Exception as e:  # noqa: BLE001
            print(f"[будильник] не удалось включить экран: {e}")
        text = r["text"].split("] ", 1)[1] if r["text"].startswith("[") and "] " in r["text"] else r["text"]
        if text:
            self.events.say(f"{cap}, {text}" if not text[:1].isupper() else text, urgent=True)
        action = (r.get("action") or "").strip()
        if action.split(":", 1)[0].strip() in UNSAFE_SCHEDULED:
            print(f"[будильник] действие {action} по расписанию не выполняется (нужно подтверждение)")
            action = ""
        if action and self.action_runner:
            name, _, arg = action.partition(":")
            try:
                out = self.action_runner(name.strip(), arg.strip())
                if isinstance(out, str) and out:
                    self.events.say(out)
            except Exception as e:  # noqa: BLE001
                print(f"[будильник] действие {action} не выполнено: {e}")


class Memory(JsonList):
    def __init__(self, limit: int = 150):
        super().__init__("memory.json")
        self.limit = limit

    def add(self, fact: str):
        fact = fact.strip()
        if not fact:
            return
        with self.lock:
            if fact.lower() not in (f.lower() for f in self.items):
                self.items.append(fact)
                self.items = self.items[-self.limit:]
                self.save()

    def forget(self, query: str) -> int:
        q = query.strip().lower()
        with self.lock:
            before = len(self.items)
            if q in ("all", "всё", "все"):
                self.items = []
            else:
                self.items = [f for f in self.items if q not in f.lower()]
            self.save()
            return before - len(self.items)

    def all(self) -> list[str]:
        with self.lock:
            return list(self.items)


class Conversations:
    """Разговоры: полные записи в data/conversations/*.json и читаемая история
    по дням в «Документы → История Джарвиса»."""

    def __init__(self, assistant_name: str):
        self.dir = DATA / "conversations"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.text_dir = Path.home() / "Documents" / "История Джарвиса"
        self.pointer = DATA / "current_conversation.txt"
        self.name = assistant_name
        self.lock = threading.RLock()
        self.private = False      # «не записывай этот разговор»
        self.current = None
        self._last_written = None  # чей разговор последним писали в текстовую историю
        self.current_folder: Path | None = None   # папка текущего разговора (у проекта — своя)
        try:
            cid = self.pointer.read_text(encoding="utf-8").strip()
            self.current_folder, self.current = self.find(cid)
        except OSError:
            pass
        if not self.current:
            self.new()

    # ----------------------------------------------------------- основное
    def _fresh(self) -> dict:
        now = time.time()
        cid = base = datetime.now().strftime("%Y%m%d-%H%M%S")
        n = 2
        try:
            while cid == (self.current or {}).get("id") or any((d / f"{cid}.json").exists() for d in self.folders()):
                cid = f"{base}-{n}"
                n += 1
        except Exception:  # noqa: BLE001
            cid = base
        return {"id": cid, "title": "", "started": now,
                "updated": now, "session_id": None, "messages": [],
                "project": self._project_id(self.current_folder)}

    @staticmethod
    def _project_id(folder) -> str | None:
        """Код проекта из папки разговоров (у общей папки проекта нет)."""
        try:
            from projects_core import PROJECTS, DATA
            import json as _json
            items = _json.loads(PROJECTS.read_text(encoding="utf-8")).get("items", [])
        except (OSError, ValueError, ImportError):
            return None
        if not folder:
            return None
        for p in items:
            code = p.get("code") or ""
            if code and DATA.joinpath("conversations", code) == Path(folder):
                return p.get("id")
        return None

    def new(self):
        with self.lock:
            self.current = self._fresh()
            self.private = False
            self.pointer.write_text(self.current["id"], encoding="utf-8")

    def _save(self):
        c = self.current
        if not c["messages"]:
            return   # пустые разговоры не храним
        folder = Path(self.current_folder) if self.current_folder else self.dir
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"{c['id']}.tmp"
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(folder / f"{c['id']}.json")

    def mark(self) -> dict:
        """Запомнить, в каком чате задан вопрос: ответ должен попасть в него, даже если чат успели переключить."""
        with self.lock:
            return {"id": self.current["id"], "folder": self.current_folder, "private": self.private}

    def _other(self, origin: dict | None) -> bool:
        """True — вопрос был задан в другом чате, не в том, что открыт сейчас."""
        return bool(origin) and origin.get("id") != self.current["id"]

    def _patch_file(self, origin: dict, change) -> bool:
        """Дописать в чат, который уже не открыт: читаем его файл, меняем, сохраняем через временный файл."""
        folder = Path(origin["folder"]) if origin.get("folder") else self.dir
        path = folder / f"{origin['id']}.json"
        try:
            c = json.loads(path.read_text(encoding="utf-8"))
            change(c)
            tmp = folder / f"{origin['id']}.tmp"
            tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(path)
            return True
        except (OSError, ValueError) as e:
            print(f"[история] не удалось дописать в чат {origin.get('id')}: {e!r}")
            return False

    def add(self, role: str, text: str, origin: dict | None = None, **extra):
        """extra — что ещё хранить с сообщением (files — фото и файлы, acts — выполнены действия): для телефона."""
        extra = {k: v for k, v in extra.items() if v}
        if not text.strip():
            return
        with self.lock:
            if self._other(origin):
                if origin.get("private"):
                    return

                def put(c):
                    c.setdefault("messages", []).append({"role": role, "text": text, "ts": time.time(), **extra})
                    c["updated"] = time.time()
                if self._patch_file(origin, put):
                    print(f"[история] чат переключили во время ответа — ответ записан в исходный чат {origin['id']}")
                    return
        if self.private:
            return
        with self.lock:
            c = self.current
            now = time.time()
            first_today = not c["messages"] or datetime.fromtimestamp(c["updated"]).date() != datetime.now().date()
            item = {"role": role, "text": text, "ts": now, **extra}
            if c.get("project") and not c["messages"]:
                item["project"] = c["project"]   # чтобы проект был виден и у разговора с одной репликой
            c["messages"].append(item)
            c["updated"] = now
            if role == "user" and not c["title"]:
                c["title"] = text[:60]
            self._save()
            self.pointer.write_text(c["id"], encoding="utf-8")
            # Читаемая история по дням
            try:
                self.text_dir.mkdir(parents=True, exist_ok=True)
                day = self.text_dir / f"{datetime.now():%Y-%m-%d}.txt"
                with day.open("a", encoding="utf-8") as f:
                    if first_today:
                        f.write(f"\n=== Разговор, начат в {datetime.fromtimestamp(c['started']):%H:%M} ===\n")
                    elif self._last_written != c["id"]:
                        f.write(f"\n=== Продолжение разговора «{c['title']}» ===\n")
                    self._last_written = c["id"]
                    who = "Вы" if role == "user" else self.name
                    f.write(f"{datetime.now():%H:%M}  {who}: {text}\n")
            except OSError:
                pass

    def set_session(self, session_id, origin: dict | None = None):
        with self.lock:
            if self._other(origin):
                # сессия мозга относится к чату, где задан вопрос, — открытому сейчас чату её не приписываем
                if session_id and not origin.get("private"):
                    self._patch_file(origin, lambda c: c.__setitem__("session_id", session_id))
                return
            if session_id and self.current.get("session_id") != session_id:
                self.current["session_id"] = session_id
                if not self.private:
                    self._save()

    # ----------------------------------------------------------- список и поиск
    def load(self, cid: str, folder: Path | None = None) -> dict | None:
        """Разговор по id; folder — папка проекта (по умолчанию папка всех разговоров)."""
        try:
            return json.loads(((folder or self.dir) / f"{cid}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def folders(self) -> list[Path]:
        """Папки разговоров: общая и папки проектов (data/conversations/<код проекта>)."""
        return [self.dir] + [d for d in self.dir.glob("*") if d.is_dir()]

    def list(self, limit: int = 40, folder: Path | None = None) -> list[dict]:
        """Список разговоров (по умолчанию из всех папок, включая проекты)."""
        out = []
        folders = [folder] if folder else self.folders()
        cache = self.__dict__.setdefault("_list_cache", {})     # файл → (время и размер файла, строка списка)
        seen = set()
        for d in folders:
            for f in d.glob("*.json"):
                try:
                    st = f.stat()
                    key, stamp = str(f), (st.st_mtime_ns, st.st_size)
                except OSError:
                    continue
                seen.add(key)
                hit = cache.get(key)
                if hit and hit[0] == stamp:
                    row = hit[1]
                else:
                    c = self.load(f.stem, d)
                    row = None
                    if c and c["messages"]:
                        row = {"id": c["id"], "title": c["title"] or "Без названия", "started": c["started"],
                               "updated": c["updated"], "count": len(c["messages"]),
                               "project": c.get("project"), "source": c.get("source")}
                    cache[key] = (stamp, row)
                if row:
                    out.append({**row, "current": row["id"] == self.current["id"]})
        if not folder:
            for key in [k for k in cache if k not in seen]:
                cache.pop(key, None)
        out.sort(key=lambda c: c["updated"], reverse=True)
        return out[:limit]

    def find(self, cid: str) -> tuple[Path, dict] | tuple[None, None]:
        """Найти разговор по id в любой папке (проекты появились позже)."""
        for d in self.folders():
            c = self.load(cid, d)
            if c:
                return d, c
        return None, None

    def switch(self, cid: str) -> dict | None:
        folder, c = self.find(cid)
        if c:
            with self.lock:
                self.current = c
                self.current_folder = folder
                self.private = False
                self.pointer.write_text(cid, encoding="utf-8")
        return c

    def delete(self, cid: str) -> bool:
        folder, c = self.find(cid)
        if not c:
            return False
        try:                                              # 23.12: сначала в корзину, потом из списка
            self.trash_dir.mkdir(parents=True, exist_ok=True)
            safe = {"deleted": time.time(), "folder": "" if folder == self.dir else folder.name, "chat": c}
            tmp = self.trash_dir / f"{cid}.tmp"
            tmp.write_text(json.dumps(safe, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.trash_dir / f"{cid}.json")
            (folder / f"{cid}.json").unlink()
        except OSError as e:
            print(f"[история] чат не удалился: {e}")
            return False
        if self.current and self.current["id"] == cid:
            self.new()
        return True

    # ----------------------------------------------------------- корзина: удалённый чат хранится 30 дней
    TRASH_DAYS = 30

    @property
    def trash_dir(self) -> Path:
        return DATA / "trash_chats"

    def trash(self) -> list[dict]:
        out = []
        for f in self.trash_dir.glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                c, when = d["chat"], float(d["deleted"])
                if time.time() - when > self.TRASH_DAYS * 86400:
                    f.unlink()
                    continue
                out.append({"id": f.stem, "title": c.get("title") or "Без названия", "deleted": when,
                            "count": len(c.get("messages") or [])})
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"[корзина] {f.name}: {e!r}")
        return sorted(out, key=lambda x: -x["deleted"])

    def _trashed(self, cid: str) -> Path | None:
        return next((f for f in self.trash_dir.glob("*.json") if f.stem == cid), None)     # только файлы из самой корзины

    def restore(self, cid: str) -> bool:
        f = self._trashed(cid)
        if not f:
            return False
        d = json.loads(f.read_text(encoding="utf-8"))
        c, folder = d["chat"], self.dir / d["folder"] if d.get("folder") else self.dir
        if not folder.is_dir():                           # проект за это время удалили
            folder = self.dir
            c["project"] = None
        dst = folder / f"{f.stem}.json"
        if dst.exists():
            return False
        tmp = folder / f"{f.stem}.tmp"
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(dst)
        f.unlink()
        return True

    def erase(self, cid: str) -> bool:
        f = self._trashed(cid)
        if f:
            f.unlink()
        return bool(f)

    def search(self, query: str, limit: int = 12) -> list[str]:
        words = [w for w in query.lower().replace("ё", "е").split() if len(w) > 2]
        hits = []
        for f in sorted(self.dir.glob("*.json"), reverse=True):
            c = self.load(f.stem)
            if not c:
                continue
            msgs = c["messages"]
            for i, m in enumerate(msgs):
                t = m["text"].lower().replace("ё", "е")
                if words and sum(w in t for w in words) >= max(1, len(words) // 2):
                    # берём вопрос и ответ вместе, чтобы был контекст
                    pair = msgs[max(0, i - 1):i + 2] if m["role"] == "assistant" else msgs[i:i + 2]
                    when = datetime.fromtimestamp(m["ts"]).strftime("%d.%m.%Y %H:%M")
                    txt = " / ".join(("Пользователь: " if x["role"] == "user" else "Ты: ") + x["text"] for x in pair)
                    hits.append(f"[{when}] {txt}")
                    if len(hits) >= limit:
                        return hits
        return hits

    def day(self, date_str: str, max_chars: int = 6000) -> str:
        f = self.text_dir / f"{date_str}.txt"
        if not f.exists():
            return ""
        text = f.read_text(encoding="utf-8")
        return text[-max_chars:]


class Core:
    def __init__(self, config: dict):
        self.events = Events()
        self.reminders = Reminders(self.events, config.get("user_title", "сэр"))
        self.memory = Memory()
        self.conversations = Conversations(config.get("assistant_name", "Джарвис"))
        # встроенный плеер в окне Джарвиса: окно сообщает, что играет (ui_at — когда окно последний раз отвечало)
        self.player = {"on": False, "title": "", "playing": False, "ui_at": 0.0}

    def start(self):
        """Запускается только в работающем сервере (не во втором экземпляре)."""
        self.reminders.start()
