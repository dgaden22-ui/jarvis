"""Telegram: отправка сообщений (только после «да»), сводка непрочитанного, поиск, чтение переписки.

18.12.2026: один постоянный клиент на процесс (tg_core.py) вместо подключения на каждую команду; сводка, поиск,
задачи из переписки, окно «Телеграм», видео дзюдо и документы — tg_features.py. Прочитанным ничего не помечается.

Подключается один раз файлом «Подключить Телеграм.bat».
Отправка всегда в два шага, и это проверяется здесь, в коде:
  draft   — найти собеседника и подготовить текст (Джарвис зачитывает его вам);
  confirm — отправить, только если вы сказали «да» (не раньше чем через пару секунд после draft
            и не позже чем через 2 минуты).
"""
from __future__ import annotations

import time
from difflib import SequenceMatcher
from pathlib import Path

import tg_core
import tg_features

NAME = "telegram"
DESCRIPTION = (
    "Telegram пользователя. Аргумент: "
    "draft | кому | текст — подготовить сообщение («кому» — имя как в контактах, в именительном падеже: "
    "«напиши Маше» → Маша; «себе» или «в избранное» → избранное); текст пиши готовым к отправке, с пунктуацией. "
    "После draft сообщение будет зачитано и пользователь должен подтвердить. "
    "confirm — отправить подготовленное сообщение; ставь его ТОЛЬКО когда пользователь ответил «да» на зачитанное сообщение, "
    "и никогда в том же ответе, что и draft. cancel — отменить подготовленное. "
    "send | кому | текст — отправить сразу, без подтверждения (пользователь так разрешил; работает только по его "
    "собственной просьбе — из окна или его телефона). "
    "file | кому | название файла или полный путь — подготовить отправку файла: можно назвать часть названия, "
    "Джарвис сам найдёт файл (результаты агента, Рабочий стол, Загрузки, Документы; несколько разных — перечислит варианты); "
    "«мне», «себе» → Избранное. Фото уходят как фото, mp4/mov как видео, остальное (PDF, документы, таблицы) как файл, до 2 ГБ. "
    "Дальше, как и с текстом, отправка только через confirm после «да» пользователя. "
    "Ответ тому, о ком только что шла речь («ответь ей / ему») — draft | последний | текст. "
    "digest — сводка непрочитанного: по строке на чат, каналы пропускает, предлагает договорённости со сроками "
    "(«что в Телеграме?», «что нового в телеграме?»; будет произнесено само). "
    "task_add | номер из зачитанного списка | calendar или yougile или notes — добавить договорённость; ставь ТОЛЬКО "
    "после «да»/«добавь» пользователя на зачитанное предложение. "
    "search | слова | чат (необязательно) — найти в переписке по словам («что писал поставщик про цену» → "
    "search | цена | поставщик); слова пиши в начальной форме, найденное придёт следующим сообщением — перескажи. "
    "unread — у кого есть непрочитанные сообщения (будет произнесено само). "
    "read | кому — последние сообщения в переписке (придут следующим сообщением, перескажи коротко). "
    "call | кому — позвонить: открывает чат с этим человеком в приложении Telegram на компьютере, "
    "чтобы пользователь нажал на трубку (сам звонок Джарвис начать не может — так и скажи)."
)
EXAMPLE = "[[telegram: draft | Маша | Буду через десять минут!]]  или  [[telegram: file | мне | счёт за июнь]]"

ROOT = Path(__file__).resolve().parent.parent
SESSION = ROOT / "data" / "telegram"
PENDING_TTL = 120          # сколько секунд ждём «да»
MIN_CONFIRM_DELAY = 1.5    # confirm в том же ответе, что и draft, не сработает

NOT_SETUP = "Телеграм ещё не подключён. Запустите в папке Джарвиса файл «Подключить Телеграм.bat»."
_pending: dict | None = None


NotSetup = tg_core.NotSetup
LAST_WORDS = ("последний", "последнему", "последней", "ей", "ему", "ей же", "ему же", "ним", "ней", "им", "этому",
              "этой", "тот же чат", "туда же", "last")


def _creds() -> tuple[int, str] | None:
    return tg_core.creds()


def _run(fn):
    """Выполнить async fn(client) на постоянном клиенте Telegram (tg_core.py)."""
    return tg_core.call(fn)


# ------------------------------------------------------------------ поиск собеседника
def _norm(s: str) -> str:
    return " ".join(s.lower().replace("ё", "е").split())


def _score(query: str, name: str) -> float:
    q, n = _norm(query), _norm(name)
    if not n or not q:
        return 0.0
    if q == n:
        return 1.0
    qw, nw = q.split(), n.split()
    stem = lambda w: w[:max(3, len(w) - 2)]   # «маше» → «ма», «машей» → «маш»: ловим падежи
    if all(any(x.startswith(stem(w)) or w.startswith(stem(x)) for x in nw) for w in qw):
        return 0.92 - 0.02 * abs(len(nw) - len(qw))
    return SequenceMatcher(None, q, n).ratio() * 0.85


async def _candidates(client) -> list[tuple[str, object, int]]:
    """(имя, entity, id) из чатов и контактов."""
    from telethon import functions, utils
    seen, out = set(), []
    async for d in client.iter_dialogs(limit=300):
        if d.id not in seen and d.name:
            seen.add(d.id)
            out.append((d.name, d.entity, d.id))
    try:
        res = await client(functions.contacts.GetContactsRequest(hash=0))
        for u in getattr(res, "users", []):
            pid = utils.get_peer_id(u)
            if pid not in seen:
                name = " ".join(x for x in (u.first_name, u.last_name) if x) or (u.username or "")
                seen.add(pid)
                out.append((name, u, pid))
    except Exception:  # noqa: BLE001
        pass
    return out


def _alias(who: str) -> str:
    """config.json → telegram.aliases: «мама» → «Мама Ира», «Маше» → «Маша Петрова» (с падежами). Раньше нечёткого поиска."""
    al = tg_features.cfg().get("aliases") or {}
    for k, v in al.items():
        if k.startswith("_") or not v:
            continue
        if _norm(who) == _norm(k) or _score(who, k) >= 0.9:
            return str(v)
    return ""


async def _resolve(client, who: str, strict: bool = False):
    """Вернуть (имя, entity) или строку с вопросом/ошибкой.
    strict — для отправки без «да»: только точное/уверенное совпадение, иначе переспросить."""
    target = _alias(who)
    if target:
        who = target
    if _norm(who) in ("избранное", "себе", "мне", "сохраненное", "saved messages"):
        return "Избранное", "me"
    if _norm(who) in LAST_WORDS:
        L = tg_features.LAST
        if not L.get("id") or time.time() - L.get("t", 0) > 6 * 3600:
            return "Не понял, кому ответить: назовите имя, как оно записано в Телеграме."
        ent = L.get("entity") or await client.get_entity(L["id"])
        return L["name"], ent
    cands = await _candidates(client)
    scored = sorted(((_score(who, n), n, e, i) for n, e, i in cands), key=lambda x: x[0], reverse=True)
    if not scored or scored[0][0] < 0.6:
        return f"Не нашёл в Телеграме собеседника «{who}». Назовите его так, как он записан в контактах."
    best = scored[0]
    close = [s for s in scored[1:4] if s[0] >= best[0] - 0.04 and s[0] >= 0.6 and s[3] != best[3]]
    if close and (best[0] < 1.0 or any(c[0] >= 1.0 for c in close)):     # два чата с одинаковым именем — тоже спросить
        names = ", ".join([best[1]] + [c[1] for c in close])
        return f"Нашёл несколько похожих: {names}. Кому именно?"
    if strict and best[0] < 0.9:
        return f"Не уверен, кому писать: ближе всего «{best[1]}». Назовите имя точнее, как в Телеграме."
    return best[1], best[2]


# ------------------------------------------------------------------ команды
def _draft(who: str, text: str):
    global _pending
    if not who or not text:
        return "Не понял, кому и что написать."

    async def go(client):
        return await _resolve(client, who)

    res = _run(go)
    if isinstance(res, str):
        return res
    name, entity = res
    _pending = {"name": name, "entity": entity, "text": text, "ts": time.time()}
    return f"Кому: {name}. Текст: «{text}». Отправить?"


FILE_MAX = 2 * 1024 * 1024 * 1024    # лимит Телеграма на файл — 2 ГБ
FILE_ROOTS = (Path.home(),)          # отправляем только файлы из папки пользователя
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")
VIDEO_EXT = (".mp4", ".mov")


def _size_text(n: int) -> str:
    if n >= 1024 * 1024 * 1024:
        return f"{n / 1024 ** 3:.1f} ГБ".replace(".", ",")
    if n >= 1024 * 1024:
        return f"{n / 1024 ** 2:.1f} МБ".replace(".", ",")
    return f"{max(1, round(n / 1024))} КБ"


def _blocked_name(name: str) -> bool:
    low = name.lower()
    return low.endswith((".session", ".env")) or "keys" in low or "token" in low or "password" in low or "пароль" in low


def _search_roots() -> list[Path]:
    """Где искать файл по части названия, по порядку: результаты агента (свежие первыми), Рабочий стол, Загрузки, Документы."""
    home = Path.home()
    docs = home / "Documents"
    roots: list[Path] = []
    for agent_dir in (docs / "Джарвис" / "Агент", home / "Documents" / "Джарвис" / "Агент"):
        if agent_dir.is_dir():
            try:
                runs = sorted((d for d in agent_dir.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
            except OSError:
                runs = []
            roots += [d / "result" for d in runs if (d / "result").is_dir()]
            break
    for extra in (home / "Desktop", home / "Рабочий стол", home / "OneDrive" / "Desktop", home / "Downloads",
                  home / "Загрузки", docs, home / "Documents", home / "Документы"):
        if extra.is_dir():
            roots.append(extra)
    out, seen = [], set()
    for r in roots:
        k = str(r).lower()
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def _walk(root: Path, depth: int, skip_jarvis: Path):
    try:
        entries = list(root.iterdir())
    except OSError:
        return
    for e in entries:
        try:
            if e.is_file():
                yield e
            elif e.is_dir() and depth > 0 and e.resolve() != skip_jarvis and e.name.upper() != "JARVIS" \
                    and not e.name.startswith("."):
                yield from _walk(e, depth - 1, skip_jarvis)
        except OSError:
            continue


def _find_files(query: str) -> list[Path]:
    """Файлы, в названии которых есть все слова запроса (без учёта регистра и ё), без повторов, свежие первыми."""
    words = _norm(query).split()
    if not words:
        return []
    skip = ROOT.resolve()
    found: dict[str, Path] = {}
    for root in _search_roots():
        for f in _walk(root, 3, skip):
            if _blocked_name(f.name):
                continue
            n = _norm(f.name)
            if all(w in n for w in words):
                found.setdefault(str(f).lower(), f)
    def mt(f: Path) -> float:
        try:
            return f.stat().st_mtime
        except OSError:
            return 0.0
    return sorted(found.values(), key=mt, reverse=True)


def _pick_file(query: str):
    """Path выбранного файла, либо строка-ответ (не найден / несколько разных вариантов)."""
    files = _find_files(query)
    if not files:
        return f"Файл не найден: «{query}». Назовите название точнее или полный путь."
    q = _norm(query)
    exact = [f for f in files if _norm(f.name) == q or _norm(f.stem) == q]
    if exact:
        return exact[0]
    reps: list[Path] = []
    for f in files:       # самые свежие, но заметно разные по имени
        if not any(SequenceMatcher(None, _norm(f.stem), _norm(r.stem)).ratio() >= 0.75 for r in reps):
            reps.append(f)
    if len(reps) == 1:
        return reps[0]
    lines = "; ".join(f"{i}) {f.name} — {f}" for i, f in enumerate(reps[:5], 1))
    return f"Нашёл несколько подходящих файлов: {lines}. Какой отправить? Назовите название точнее или полный путь."


def _draft_file(who: str, path: str):
    """Файл в Телеграм — тоже в два шага: draft → «да» → confirm. Принимает полный путь или часть названия."""
    global _pending
    path = (path or "").strip().strip('"').strip("«»").strip()
    if not who or not path:
        return "Не понял, кому и какой файл отправить."
    f = None
    try:
        cand = Path(path).expanduser()
        if cand.exists():
            f = cand.resolve(strict=True)
    except (OSError, ValueError):
        f = None
    if f is None:
        picked = _pick_file(path)
        if isinstance(picked, str):
            return picked
        f = picked.resolve()
    if not f.is_file():
        return f"Это не файл: {path}"
    if _blocked_name(f.name):
        return "Этот файл я не отправляю: в нём могут быть ключи или пароли."
    if not any(str(f).lower().startswith(str(r.resolve()).lower()) for r in FILE_ROOTS):
        return "Отправляю только файлы из ваших папок."
    size = f.stat().st_size
    if size > FILE_MAX:
        return f"Файл {f.name} весит {_size_text(size)}. Телеграм принимает файлы не больше 2 ГБ, отправить не получится."

    async def go(client):
        return await _resolve(client, who)

    res = _run(go)
    if isinstance(res, str):
        return res
    name, entity = res
    ext = f.suffix.lower()
    kind = "photo" if ext in PHOTO_EXT else "video" if ext in VIDEO_EXT else "document"
    _pending = {"name": name, "entity": entity, "text": "", "file": str(f), "kind": kind, "ts": time.time()}
    return f"Отправить файл {f.name} ({_size_text(size)}) — {'в Избранное' if entity == 'me' else name}? Скажите «да»."


def _confirm():
    global _pending
    p = _pending
    if not p:
        return "Нет подготовленного сообщения."
    age = time.time() - p["ts"]
    if age < MIN_CONFIRM_DELAY:
        return None   # Claude поспешил — ждём настоящего «да» от пользователя
    if age > PENDING_TTL:
        _pending = None
        return "Сообщение устарело и не отправлено. Продиктуйте его ещё раз."

    async def go(client):
        if p.get("file"):
            kind = p.get("kind", "document")
            if kind == "photo":
                await client.send_file(p["entity"], p["file"], caption=p.get("text") or None)
            elif kind == "video":
                await client.send_file(p["entity"], p["file"], caption=p.get("text") or None, supports_streaming=True)
            else:
                await client.send_file(p["entity"], p["file"], caption=p.get("text") or None, force_document=True)
        else:
            await client.send_message(p["entity"], p["text"])

    _run(go)
    _pending = None
    return "Файл отправлен." if p.get("file") else "Отправлено."


def _own_request() -> bool:
    """Отправка без «да» — только по просьбе самого пользователя (окно/телефон), не из писем, сайтов, поручений."""
    try:
        import agent
        ok, _src = agent.allowed()
        return ok
    except Exception:  # noqa: BLE001
        return False


def send_now(who: str, text: str) -> str:
    if not who or not text:
        return "Не понял, кому и что написать."
    if not _own_request():
        return _draft(who, text)                     # не от пользователя — только черновик с подтверждением

    async def go(client):
        res = await _resolve(client, who, strict=True)      # без «да» — только уверенное совпадение
        if isinstance(res, str):
            return res
        name, entity = res
        await client.send_message(entity, text)
        return f"Отправил {name}."
    return _run(go)


def send_voice(who: str, path: str) -> str:
    """Голосовое сообщение (ogg/opus с телефона) — как обычное голосовое Telegram."""
    async def go(client):
        res = await _resolve(client, who)
        if isinstance(res, str):
            return res
        name, entity = res
        await client.send_file(entity, path, voice_note=True)
        return f"Голосовое отправлено: {name}."
    try:
        return _run(go)
    except NotSetup:
        return NOT_SETUP


def _unread():
    async def go(client):
        items = []
        async for d in client.iter_dialogs(limit=150):
            if d.unread_count and not getattr(d, "archived", False):
                items.append((d.name, d.unread_count))
        return items

    items = _run(go)
    if not items:
        return "Непрочитанных сообщений нет."
    parts = [f"{n} — {c}" for n, c in items[:6]]
    more = f", и ещё {len(items) - 6} чатов" if len(items) > 6 else ""
    return "Непрочитанные: " + ", ".join(parts) + more + "."


def _read(who: str):
    if not who:
        return "Не понял, чью переписку прочитать."

    async def go(client):
        res = await _resolve(client, who)
        if isinstance(res, str):
            return res
        name, entity = res
        tg_features.remember_last(getattr(entity, "id", None), name, entity)
        msgs = await client.get_messages(entity, limit=10)
        lines = []
        for m in reversed(msgs):
            text = (m.message or "").strip() or "[вложение]"
            author = "Пользователь" if m.out else name
            lines.append(f"{m.date.astimezone():%d.%m %H:%M} {author}: {text[:300]}")
        return name, "\n".join(lines)

    res = _run(go)
    if isinstance(res, str):
        return res
    name, transcript = res
    if not transcript:
        return f"Переписка с {name} пуста."
    return {"followup": f"Последние сообщения в переписке с «{name}»:\n{transcript[-2500:]}"}


def _open_link(url: str) -> bool:
    import os
    try:
        os.startfile(url)   # откроется в Telegram Desktop
        return True
    except OSError:
        return False


def _call(who: str):
    if not who:
        return "Не понял, кому позвонить."
    if _norm(who) in ("избранное", "себе", "мне"):
        return "Себе позвонить не получится."

    async def go(client):
        return await _resolve(client, who)

    res = _run(go)
    if isinstance(res, str):
        return res
    name, entity = res
    if type(entity).__name__ != "User":
        return f"«{name}» — это группа или канал. Звонить можно только в личный чат."

    links = []
    if getattr(entity, "username", None):
        links.append(f"tg://resolve?domain={entity.username}")
    if getattr(entity, "phone", None):
        links.append(f"tg://resolve?phone={entity.phone}")
    links.append(f"tg://openmessage?user_id={entity.id}")
    for url in links:
        if _open_link(url):
            return f"Открыл в Телеграме чат: {name}. Нажмите на трубку вверху справа, чтобы позвонить."
    if _open_link("tg://"):
        return f"Открыл Телеграм. Найдите в поиске: {name}, и нажмите на трубку."
    return ("Не нашёл приложение Telegram на компьютере. Установите Telegram Desktop с сайта desktop.telegram.org, "
            "и тогда я смогу открывать чаты для звонка.")


def _task_add(ref: str, target: str):
    """Договорённость из переписки → календарь / YouGile / заметки. Только после «да» на зачитанный список."""
    d = tg_features._load_tasks()
    if time.time() - float(d.get("shown_at") or 0) < MIN_CONFIRM_DELAY:
        return None      # в том же ответе, что и список, — ждём ответа пользователя
    t = tg_features.task_by_ref(ref)
    if not t or t.get("status") != "new":
        return "Не нашёл такого предложения. Скажите «что в Телеграме» или «какие задачи из переписки»."
    return tg_features.task_apply(t, target or t.get("target") or "notes")


def start(ctx: dict):
    """Сервер зовёт при запуске: окно «Телеграм» (/api/telegram/*) и фоновая проверка видео дзюдо и документов."""
    tg_features.start(ctx)


def run(arg: str, ctx: dict):
    global _pending
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()
    try:
        if cmd == "draft":
            return _draft(parts[1] if len(parts) > 1 else "", "|".join(parts[2:]).strip())
        if cmd in ("file", "send_file", "файл"):
            return _draft_file(parts[1] if len(parts) > 1 else "", "|".join(parts[2:]).strip())
        if cmd == "confirm":
            return _confirm()
        if cmd == "send":
            return send_now(parts[1] if len(parts) > 1 else "", "|".join(parts[2:]).strip())
        if cmd == "cancel":
            had = _pending is not None
            _pending = None
            return "Не отправляю." if had else None
        if cmd == "unread":
            return _unread()
        if cmd in ("digest", "summary", "сводка"):
            return tg_features.digest()
        if cmd in ("search", "find", "поиск"):
            return tg_features.search(parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else "")
        if cmd in ("task_add", "add_task"):
            return _task_add(parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else "")
        if cmd in ("tasks", "задачи"):
            pend = tg_features.pending_tasks()
            if not pend:
                return "Предложений из переписки нет."
            tg_features.mark_shown(pend)
            return "Из переписки: " + "; ".join(f"{i}) {t['text']}" + (f" — {t['when']}" if t.get("when") else "")
                                                for i, t in enumerate(pend[:6], 1)) + ". Куда добавить?"
        if cmd == "read":
            return _read(parts[1] if len(parts) > 1 else "")
        if cmd == "call":
            return _call(parts[1] if len(parts) > 1 else "")
        return "Не понял, что сделать в Телеграме."
    except NotSetup:
        return NOT_SETUP
    except tg_core.Blocked as e:
        return str(e)
    except ImportError:
        return "Не установлен компонент для Телеграма. Перезапустите Джарвиса через start.bat."
    except Exception as e:  # noqa: BLE001
        print(f"[telegram] {type(e).__name__}: {e}")
        name = type(e).__name__
        if "FloodWait" in name:
            return "Телеграм просит немного подождать с отправкой. Попробуйте через минуту."
        if "Network" in name or "Connection" in name or "OSError" in name or "Timeout" in name:
            return "Не удалось связаться с Телеграмом. Проверьте интернет."
        return "Не получилось выполнить действие в Телеграме."
