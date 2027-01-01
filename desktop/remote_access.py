"""Джарвис со второго компьютера через Tailscale (11.12.2026).

Как это устроено
  • Основной ПК: «Доступ со второго компьютера.bat» → `tailscale serve` открывает окно Джарвиса по адресу
    https://<имя>.<сеть>.ts.net только для устройств пользователь в Tailscale. Сам сервер по-прежнему слушает 127.0.0.1.
  • Всё, что пришло через этот адрес, считается «удалённым» и требует пароль (cookie на 90 дней).
    Запросы на localhost / 127.0.0.1 — как раньше, без пароля.
  • Пароль задаётся на основном ПК: «Пароль для второго компьютера.bat» (хранится только хэш, data/remote_access.json).

Голос только там, откуда спросили
  • Ответы в чате и так озвучивает то окно, которое спросило (браузер сам качает /api/tts/stream).
  • Фразы, которые Джарвис говорит сам (напоминания, «агент закончил», команды плееру, вкладки), раньше забирало
    любое окно, опросившее /api/events первым. Теперь каждое окно опрашивает /api/events?c=<id окна>,
    а такие события получает только «активное» окно — то, откуда вы последний раз что-то спросили
    (если оно открыто; через 3 часа без вопросов активным снова считается домашнее окно).
    Статусы и обновления чата получают все окна.
  • Удалённое окно не управляет мини-шаром на основном ПК (/api/ui_state отвечает ему пусто).
  • Для удалённых запросов request.client = адрес в Tailscale, поэтому «только с этого компьютера»-проверки
    (камера-приветствие, MCP-мост браузера) удалённое окно не проходят.

Подключение в server.py (одна строка после LocalGuard):
    import remote_access; app.add_middleware(remote_access.RemoteGate, core=CORE)
Откат: убрать эту строку (и "remote_v1.js" из списка дополнений окна).
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
CFG_FILE = ROOT / "data" / "remote_access.json"        # {"pw": {...хэш...}, "sessions": {sha256(token): {...}}}
LOG_FILE = ROOT / "data" / "remote_logins.log"
COOKIE = "jarvis_remote"
SESSION_DAYS = 90
LOCAL = {"localhost", "127.0.0.1", "::1"}
OPEN_PATHS = {"/remote/login", "/remote/logout", "/favicon.ico"}

_lock = threading.Lock()


# ----------------------------------------------------------------- пароль и сессии
def _load() -> dict:
    try:
        return json.loads(CFG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict):
    CFG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CFG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CFG_FILE)


def _hash(pw: str, salt: bytes, n: int = 200_000) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, n).hex()


def set_password(pw: str):
    """Новый пароль. Все прежние входы со вторых компьютеров сбрасываются."""
    salt = secrets.token_bytes(16)
    with _lock:
        d = _load()
        d["pw"] = {"salt": salt.hex(), "n": 200_000, "hash": _hash(pw, salt)}
        d["sessions"] = {}
        _save(d)


def has_password() -> bool:
    return bool((_load().get("pw") or {}).get("hash"))


def _check_password(pw: str) -> bool:
    p = _load().get("pw") or {}
    if not p.get("hash"):
        return False
    return hmac.compare_digest(_hash(pw, bytes.fromhex(p["salt"]), int(p.get("n", 200_000))), p["hash"])


def _tok_key(tok: str) -> str:
    return hashlib.sha256(tok.encode("utf-8")).hexdigest()


def _new_session(who: str, ua: str) -> str:
    tok = secrets.token_urlsafe(32)
    now = time.time()
    with _lock:
        d = _load()
        ss = {k: v for k, v in (d.get("sessions") or {}).items() if v.get("exp", 0) > now}
        ss[_tok_key(tok)] = {"created": now, "exp": now + SESSION_DAYS * 86400, "who": who[:80], "ua": ua[:160]}
        d["sessions"] = ss
        _save(d)
    return tok


_seen_cache: dict = {}        # tok_key → когда проверяли (не читать файл на каждый запрос)


def _session_ok(tok: str) -> bool:
    if not tok:
        return False
    k = _tok_key(tok)
    now = time.time()
    if _seen_cache.get(k, 0) > now - 60:
        return True
    s = (_load().get("sessions") or {}).get(k)
    if not s or s.get("exp", 0) < now:
        _seen_cache.pop(k, None)
        return False
    _seen_cache[k] = now
    return True


def _drop_session(tok: str):
    if not tok:
        return
    k = _tok_key(tok)
    _seen_cache.pop(k, None)
    with _lock:
        d = _load()
        if k in (d.get("sessions") or {}):
            d["sessions"].pop(k)
            _save(d)


def _log(line: str):
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


# защита от подбора: 5 ошибок за 15 минут → вход закрыт на 10 минут (для всех, т.к. все приходят через Tailscale)
_fails: deque = deque()
_locked_until = [0.0]


def _try_login(pw: str, who: str) -> tuple[bool, str]:
    now = time.time()
    if now < _locked_until[0]:
        return False, f"Слишком много попыток. Попробуйте через {int((_locked_until[0] - now) // 60) + 1} мин."
    if not has_password():
        return False, "Пароль ещё не задан. На основном компьютере запустите «Пароль для второго компьютера.bat»."
    if _check_password(pw):
        _fails.clear()
        _log(f"вход: {who}")
        return True, ""
    _fails.append(now)
    while _fails and _fails[0] < now - 900:
        _fails.popleft()
    _log(f"неверный пароль: {who}")
    if len(_fails) >= 5:
        _locked_until[0] = now + 600
        _fails.clear()
        _log("вход закрыт на 10 минут")
        return False, "Слишком много попыток. Вход закрыт на 10 минут."
    return False, "Неверный пароль."


# ----------------------------------------------------------------- кому отдавать события /api/events
class EventRouter:
    ALIVE = 90           # окно считается открытым, если опрашивало за последние 90 с (свёрнутое окно опрашивает реже)
    ACTIVE_TTL = 3 * 3600
    PERSONAL = {"say", "music", "tab", "meeting", "open_url"}   # звучит / действует только в одном окне

    def __init__(self):
        self.lock = threading.Lock()
        self.clients: dict[str, dict] = {}     # id окна → {"q": deque, "seen": t, "remote": bool}
        self.active = ("", 0.0)                # (id окна, когда спрашивали)
        self.orphan: deque = deque(maxlen=100)  # личные события, когда ни одного окна нет

    def mark_active(self, cid: str, remote: bool):
        if not cid:
            return
        with self.lock:
            self.active = (cid, time.time())
            c = self.clients.setdefault(cid, {"q": deque(maxlen=300), "seen": time.time(), "remote": remote})
            c["remote"] = remote

    def _alive(self, now: float) -> dict:
        return {k: v for k, v in self.clients.items() if v["seen"] > now - self.ALIVE}

    def _target(self, alive: dict, now: float) -> str | None:
        cid, at = self.active
        if cid in alive and (at > now - self.ACTIVE_TTL or not any(not v["remote"] for v in alive.values())):
            return cid
        local = [k for k, v in alive.items() if not v["remote"]]
        pool = local or list(alive)
        if not pool:
            return None
        return max(pool, key=lambda k: alive[k]["seen"])

    def take(self, cid: str, remote: bool, new: list) -> list:
        now = time.time()
        cid = cid or "_old"                       # окно без id (старая страница) — как раньше
        with self.lock:
            me = self.clients.setdefault(cid, {"q": deque(maxlen=300), "seen": now, "remote": remote})
            me["seen"], me["remote"] = now, remote
            for k in [k for k, v in self.clients.items() if v["seen"] < now - 3600]:
                self.clients.pop(k, None)
            alive = self._alive(now)
            if self.orphan:                       # пока окон не было — копилось; отдаём первому, кто пришёл
                t = self._target(alive, now) or cid
                while self.orphan:
                    alive[t]["q"].append(self.orphan.popleft())
            for ev in new:
                if ev.get("type") in self.PERSONAL:
                    t = self._target(alive, now)
                    if t is None:
                        self.orphan.append(ev)
                    else:
                        alive[t]["q"].append(ev)
                else:
                    for v in alive.values():
                        v["q"].append(ev)
            out = list(me["q"])
            me["q"].clear()
        return out


ROUTER = EventRouter()


# ----------------------------------------------------------------- видео и ссылки — на том компьютере, где вы сейчас
import re as _re
import webbrowser as _wb

VIDEO_RE = _re.compile(r"^https?://(?:[a-z0-9-]+\.)*(?:youtube\.com/(?:watch|shorts/|live/|results|embed/|@|channel/|playlist)"
                       r"|youtube\.com/?$|youtu\.be/|vk\.com/(?:video|clip)|vkvideo\.ru/|rutube\.ru/(?:video|shorts|live)"
                       r"|dzen\.ru/(?:video|shorts)|twitch\.tv/|kinopoisk\.ru/|ok\.ru/video)", _re.I)
_core = [None]


def is_video(url: str) -> bool:
    u = (url or "").strip()
    if u and not u.startswith(("http://", "https://")):
        u = "https://" + u
    return bool(VIDEO_RE.match(u))


def remote_active() -> bool:
    """Последний раз спрашивали со второго компьютера, и его окно сейчас открыто."""
    r = ROUTER
    now = time.time()
    with r.lock:
        cid, at = r.active
        c = r.clients.get(cid)
        return bool(c and c["remote"] and c["seen"] > now - r.ALIVE and at > now - r.ACTIVE_TTL)


def open_remote(url: str, only_video: bool = False) -> bool:
    """Открыть ссылку в обычной вкладке на втором компьютере. False — открывайте как обычно (дома)."""
    if not url or _core[0] is None or not remote_active():
        return False
    if only_video and not is_video(url):
        return False
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    _core[0].events.push({"type": "open_url", "url": url})
    return True


_wb_open = _wb.open


def _wb_open_patched(url, new=0, autoraise=True):
    """webbrowser.open: окно не дома — открываем там, где вы."""
    try:
        if open_remote(str(url)):
            return True
    except Exception:  # noqa: BLE001
        pass
    return _wb_open(url, new, autoraise)


_wb.open = _wb_open_patched
_wb.open_new_tab = lambda url: _wb_open_patched(url, 2)


# ----------------------------------------------------------------- страница входа
def _login_page(msg: str = "") -> bytes:
    m = f'<div class="err">{html.escape(msg)}</div>' if msg else ""
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>J.A.R.V.I.S. — вход</title>
<style>
html,body{{height:100%;margin:0;background:#05080d;color:#cfe8ff;font-family:Segoe UI,system-ui,sans-serif}}
body{{display:flex;align-items:center;justify-content:center;background:radial-gradient(circle at 50% 40%,#0b2236 0,#05080d 60%)}}
form{{width:320px;padding:32px 28px;border:1px solid #1d4c6e;border-radius:16px;background:rgba(8,20,32,.85);
box-shadow:0 0 40px rgba(40,160,255,.15);text-align:center}}
.orb{{width:72px;height:72px;margin:0 auto 18px;border-radius:50%;background:radial-gradient(circle,#7fd4ff 0,#1a7fd0 45%,transparent 70%);
box-shadow:0 0 30px #2aa0ff}}
h1{{font-size:18px;letter-spacing:4px;margin:0 0 4px;font-weight:600}} p{{margin:0 0 20px;color:#7fa6c4;font-size:13px}}
input{{width:100%;box-sizing:border-box;padding:12px 14px;border-radius:10px;border:1px solid #1d4c6e;background:#081522;
color:#e6f4ff;font-size:15px;outline:none}} input:focus{{border-color:#3fb1ff}}
button{{margin-top:14px;width:100%;padding:12px;border:0;border-radius:10px;background:#1f8fe0;color:#fff;font-size:15px;cursor:pointer}}
button:hover{{background:#2aa0ff}} .err{{margin-bottom:14px;color:#ff9b9b;font-size:13px}}
</style></head><body><form method="post" action="/remote/login">
<div class="orb"></div><h1>J.A.R.V.I.S.</h1><p>Вход со второго компьютера</p>{m}
<input type="password" name="pw" placeholder="Пароль" autofocus autocomplete="current-password">
<button type="submit">Войти</button></form></body></html>""".encode("utf-8")


# ----------------------------------------------------------------- middleware
def _host_name(host: str) -> str:
    h = (host or "").strip().lower()
    if h.startswith("["):
        return h[1:].split("]", 1)[0]
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def _is_remote(hd: dict) -> bool:
    """Пришло через Tailscale serve (или любой другой прокси), а не с самого компьютера."""
    if _host_name(hd.get("host", "")) not in LOCAL:
        return True
    if hd.get("tailscale-user-login"):
        return True
    xff = (hd.get("x-forwarded-for") or "").split(",")[0].strip()
    return bool(xff) and xff not in LOCAL


def _cookie(hd: dict, name: str) -> str:
    for part in (hd.get("cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v
    return ""


async def _send(send, status: int, body: bytes, ctype: str = "text/html; charset=utf-8", headers: list | None = None):
    h = [(b"content-type", ctype.encode()), (b"cache-control", b"no-store")] + (headers or [])
    await send({"type": "http.response.start", "status": status, "headers": h})
    await send({"type": "http.response.body", "body": body})


async def _read_body(receive, limit: int = 8192) -> bytes:
    body = b""
    while True:
        m = await receive()
        body += m.get("body", b"")
        if len(body) > limit or not m.get("more_body"):
            return body[:limit]


class RemoteGate:
    def __init__(self, app, core=None):
        self.app = app
        self.core = core
        _core[0] = core

    async def __call__(self, scope, receive, send):
        kind = scope.get("type")
        if kind not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        hd = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        path = scope.get("path", "")
        remote = _is_remote(hd)
        scope["jarvis_remote"] = remote

        if remote:
            ip = (hd.get("x-forwarded-for") or "").split(",")[0].strip() or "tailscale"
            who = f"{ip} {hd.get('tailscale-user-login', '')}".strip()
            scope["client"] = (ip if ip != "tailscale" else "100.64.0.0", 0)   # не «этот компьютер»
            tok = _cookie(hd, COOKIE)
            if kind == "http" and path == "/remote/login":
                if scope.get("method") == "POST":
                    pw = (parse_qs((await _read_body(receive)).decode("utf-8", "ignore")).get("pw") or [""])[0]
                    ok, msg = _try_login(pw, who)
                    if not ok:
                        return await _send(send, 200, _login_page(msg))
                    t = _new_session(who, hd.get("user-agent", ""))
                    ck = f"{COOKIE}={t}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; Secure; SameSite=Lax"
                    return await _send(send, 303, b"", headers=[(b"location", b"/"), (b"set-cookie", ck.encode())])
                return await _send(send, 200, _login_page())
            if kind == "http" and path == "/remote/logout":
                _drop_session(tok)
                ck = f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax"
                return await _send(send, 303, b"", headers=[(b"location", b"/remote/login"), (b"set-cookie", ck.encode())])
            if not _session_ok(tok):
                if kind == "websocket":
                    await receive()
                    await send({"type": "websocket.close", "code": 1008})
                    return
                if path == "/" or (scope.get("method") == "GET" and "text/html" in hd.get("accept", "")):
                    return await _send(send, 303, b"", headers=[(b"location", b"/remote/login")])
                return await _send(send, 401, "Нужен вход".encode("utf-8"), "text/plain; charset=utf-8")
            if kind == "http" and path == "/api/ui_state" and scope.get("method") == "POST":
                await _read_body(receive)     # мини-шар на основном ПК показывает только домашнее окно
                return await _send(send, 200, b'{"cmd":""}', "application/json")

        if kind == "http" and path == "/api/chat" and scope.get("method") == "POST":
            ROUTER.mark_active(hd.get("x-jarvis-client", ""), remote)
        if kind == "http" and path == "/api/events" and self.core is not None:
            cid = (parse_qs(scope.get("query_string", b"").decode("latin-1")).get("c") or [""])[0][:40]
            evs = ROUTER.take(cid, remote, self.core.events.pop_all())
            return await _send(send, 200, json.dumps({"events": evs}, ensure_ascii=False).encode("utf-8"),
                               "application/json")
        return await self.app(scope, receive, send)
