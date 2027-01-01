"""Посредник между Джарвисом (домашний компьютер) и приложением на телефоне.

Джарвис сам подключается сюда по WebSocket (/jarvis) с секретом JARVIS_SECRET — дома ничего открывать не нужно.
Телефон обращается по HTTPS (/api/...) со своим ключом устройства. Ключ выдаётся один раз при привязке:
Джарвис показывает QR-код с одноразовым кодом, приложение меняет его на постоянный ключ.

Настройки — переменные окружения (файл .env рядом):
  JARVIS_SECRET   — общий секрет с Джарвисом (обязательно)
  DATA_DIR        — где хранить устройства (по умолчанию ./data)
  FIREBASE_JSON   — путь к ключу сервисного аккаунта Firebase для push-уведомлений (необязательно)
Запуск: uvicorn relay:app --host 127.0.0.1 --port 8787   (HTTPS снаружи даёт Caddy)
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import deque
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

VERSION = "1.5"
SECRET = os.environ.get("JARVIS_SECRET", "")
DATA = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent / "data"))
DATA.mkdir(parents=True, exist_ok=True)
DEVICES_FILE = DATA / "devices.json"
FIREBASE_JSON = os.environ.get("FIREBASE_JSON", str(DATA / "firebase.json"))
CALL_TIMEOUT = 240            # секунд ждём ответ Джарвиса (запись в 1С, отчёты бывают долгими)
PAIR_TTL = 600                # одноразовый код привязки живёт 10 минут
MAX_BODY = 512 * 1024      # было 64 КБ — длинный текст/кусок звука с телефона отклонялся


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ устройства
class Devices:
    def __init__(self):
        try:
            self.items: list[dict] = json.loads(DEVICES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []

    def save(self):
        tmp = DEVICES_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(DEVICES_FILE)

    def by_token(self, token: str) -> dict | None:
        if not token:
            return None
        h = _h(token)
        for d in self.items:
            if hmac.compare_digest(d["hash"], h):
                return d
        return None

    def add(self, name: str) -> tuple[dict, str]:
        token = secrets.token_urlsafe(32)
        d = {"id": secrets.token_hex(4), "name": name[:60] or "Телефон", "hash": _h(token),
             "created": time.time(), "last_seen": time.time(), "fcm": ""}
        self.items.append(d)
        self.save()
        return d, token

    def public(self) -> list[dict]:
        return [{k: d.get(k) for k in ("id", "name", "created", "last_seen")} | {"push": bool(d.get("fcm"))}
                for d in self.items]

    def remove(self, did: str) -> bool:
        n = len(self.items)
        self.items = [d for d in self.items if d["id"] != did]
        if len(self.items) != n:
            self.save()
            return True
        return False


DEVICES = Devices()
PAIRS: dict[str, float] = {}                     # код привязки → когда истекает
NOTES: deque = deque(maxlen=200)                 # последние уведомления (для приложения без push)
FAILS: dict[str, list[float]] = {}               # защита от подбора кода привязки


# ------------------------------------------------------------------ связь с Джарвисом
class Link:
    def __init__(self):
        self.ws: WebSocket | None = None
        self.waiting: dict[str, asyncio.Future] = {}
        self.connected_at = 0.0
        self.info: dict = {}

    @property
    def online(self) -> bool:
        return self.ws is not None

    async def call(self, method: str, params: dict, device: dict) -> dict:
        if not self.ws:
            raise ConnectionError("offline")
        rid = secrets.token_hex(8)
        fut = asyncio.get_running_loop().create_future()
        self.waiting[rid] = fut
        try:
            await self.ws.send_text(json.dumps({"id": rid, "method": method, "params": params,
                                                "device": device.get("name", "")}, ensure_ascii=False))
            return await asyncio.wait_for(fut, CALL_TIMEOUT)
        finally:
            self.waiting.pop(rid, None)


LINK = Link()


async def jarvis_ws(ws: WebSocket):
    auth = ws.headers.get("authorization", "")
    if not SECRET or not hmac.compare_digest(auth, f"Bearer {SECRET}"):
        await ws.close(code=4401)
        return
    await ws.accept()
    old = LINK.ws
    LINK.ws, LINK.connected_at = ws, time.time()
    if old is not None:
        try:
            await old.close(code=4000)                # Джарвис переподключился — старое соединение больше не нужно
        except Exception:  # noqa: BLE001
            pass
    print(f"[relay] Джарвис подключился {ws.client.host if ws.client else ''}", flush=True)
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if "op" in msg:                           # запрос от самого Джарвиса
                reply = await jarvis_op(msg)
                await ws.send_text(json.dumps({"id": msg.get("id"), **reply}, ensure_ascii=False))
                continue
            fut = LINK.waiting.get(msg.get("id", ""))
            if fut and not fut.done():
                fut.set_result(msg)
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        if LINK.ws is ws:
            LINK.ws = None
            for f in LINK.waiting.values():
                if not f.done():
                    f.set_exception(ConnectionError("offline"))
            print("[relay] Джарвис отключился", flush=True)


async def jarvis_op(msg: dict) -> dict:
    op = msg.get("op")
    if op == "hello":
        LINK.info = {k: msg.get(k) for k in ("name", "version")}
        return {"ok": True, "relay": VERSION}
    if op == "pair_create":
        now = time.time()
        for c in [c for c, t in PAIRS.items() if t < now]:
            PAIRS.pop(c, None)
        code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))
        PAIRS[code] = now + PAIR_TTL
        return {"ok": True, "code": code, "ttl": PAIR_TTL}
    if op == "devices":
        return {"ok": True, "items": DEVICES.public()}
    if op == "revoke":
        return {"ok": DEVICES.remove(str(msg.get("device_id", "")))}
    if op == "notify":
        n = {"id": int(time.time() * 1000), "title": str(msg.get("title") or "Джарвис")[:120],
             "body": str(msg.get("body") or "")[:1500], "kind": str(msg.get("kind") or "say")[:30],
             "ts": time.time()}
        if n["kind"] != "reply":                    # ответ в чате и так виден в чате — в список уведомлений не кладём
            NOTES.append(n)
        asyncio.create_task(push_all(n))
        return {"ok": True}
    return {"ok": False, "error": "unknown op"}


# ------------------------------------------------------------------ push через Firebase (если настроен)
_fcm = {"token": "", "exp": 0.0, "project": "", "sa": None}


def _fcm_sa() -> dict | None:
    if _fcm["sa"] is None:
        try:
            _fcm["sa"] = json.loads(Path(FIREBASE_JSON).read_text(encoding="utf-8"))
            _fcm["project"] = _fcm["sa"]["project_id"]
        except (OSError, ValueError, KeyError):
            _fcm["sa"] = {}
    return _fcm["sa"] or None


async def _fcm_token(client) -> str:
    if _fcm["token"] and time.time() < _fcm["exp"] - 60:
        return _fcm["token"]
    import jwt                                        # PyJWT[crypto]
    sa = _fcm_sa()
    now = int(time.time())
    assertion = jwt.encode({"iss": sa["client_email"], "scope": "https://www.googleapis.com/auth/firebase.messaging",
                            "aud": sa["token_uri"], "iat": now, "exp": now + 3600}, sa["private_key"], algorithm="RS256")
    r = await client.post(sa["token_uri"], data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                 "assertion": assertion})
    r.raise_for_status()
    d = r.json()
    _fcm.update(token=d["access_token"], exp=time.time() + int(d.get("expires_in", 3600)))
    return _fcm["token"]


def _channel(kind: str) -> str:
    """Канал уведомления на телефоне: «к сведению» — тихо, остальное (ответы, напоминания, срочное) — со звуком."""
    return "jarvis_quiet" if kind in ("info", "quiet") else "jarvis_push"


async def push_all(n: dict):
    targets = [d for d in DEVICES.items if d.get("fcm")]
    if not targets or not _fcm_sa():
        return
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            tok = await _fcm_token(c)
            url = f"https://fcm.googleapis.com/v1/projects/{_fcm['project']}/messages:send"
            for d in targets:
                body = {"message": {"token": d["fcm"],
                                    "notification": {"title": n["title"], "body": n["body"][:500]},
                                    "data": {"kind": n["kind"], "id": str(n["id"])},
                                    "android": {"priority": "high", "notification": {"channel_id": _channel(n["kind"])}}}}
                r = await c.post(url, json=body, headers={"Authorization": f"Bearer {tok}"})
                if r.status_code == 404 or "UNREGISTERED" in r.text:
                    d["fcm"] = ""                     # приложение удалили — больше не шлём
                    DEVICES.save()
                elif r.status_code >= 400:
                    print(f"[relay] push {r.status_code}: {r.text[:200]}", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[relay] push не отправлен: {e}", flush=True)


# ------------------------------------------------------------------ API для телефона
def _device(req: Request) -> dict | None:
    auth = req.headers.get("authorization", "")
    return DEVICES.by_token(auth[7:] if auth.startswith("Bearer ") else "")


async def _body(req: Request) -> dict:
    raw = await req.body()
    if len(raw) > MAX_BODY:
        raise ValueError("too big")
    return json.loads(raw or b"{}")


async def api_pair(req: Request):
    ip = req.client.host if req.client else "?"
    now = time.time()
    FAILS[ip] = [t for t in FAILS.get(ip, []) if now - t < 600]
    if len(FAILS[ip]) >= 8:
        return JSONResponse({"error": "Слишком много попыток, подождите 10 минут"}, status_code=429)
    try:
        b = await _body(req)
    except ValueError:
        return JSONResponse({"error": "bad request"}, status_code=400)
    code = str(b.get("code", "")).strip().upper()
    if not code or PAIRS.get(code, 0) < now:
        FAILS[ip].append(now)
        return JSONResponse({"error": "Код недействителен — покажите новый QR-код в окне Джарвиса"}, status_code=403)
    PAIRS.pop(code, None)
    d, token = DEVICES.add(str(b.get("name") or "Телефон"))
    asyncio.create_task(_tell_jarvis_paired(d))
    return JSONResponse({"token": token, "device_id": d["id"]})


async def _tell_jarvis_paired(d: dict):
    if LINK.ws:
        try:
            await LINK.ws.send_text(json.dumps({"event": "paired", "name": d["name"]}, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass


async def api_status(req: Request):
    d = _device(req)
    if not d:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    d["last_seen"] = time.time()
    return JSONResponse({"jarvis_online": LINK.online, "since": LINK.connected_at, "relay": VERSION,
                         "device": d["name"], "push": bool(d.get("fcm")) and bool(_fcm_sa())})


async def api_call(req: Request):
    d = _device(req)
    if not d:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    d["last_seen"] = time.time()
    try:
        b = await _body(req)
    except ValueError:
        return JSONResponse({"error": "bad request"}, status_code=400)
    method = str(b.get("method", ""))
    if not method or len(method) > 40:
        return JSONResponse({"error": "bad method"}, status_code=400)
    try:
        r = await LINK.call(method, b.get("params") or {}, d)
    except ConnectionError:
        return JSONResponse({"error": "Джарвис сейчас не в сети: домашний компьютер выключен или нет интернета"},
                            status_code=503)
    except asyncio.TimeoutError:
        return JSONResponse({"error": "Джарвис не ответил вовремя"}, status_code=504)
    if "error" in r:
        return JSONResponse({"error": r["error"]}, status_code=502)
    return JSONResponse({"result": r.get("result")})


async def api_push_token(req: Request):
    d = _device(req)
    if not d:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    b = await _body(req)
    d["fcm"] = str(b.get("token") or "")[:400]
    DEVICES.save()
    return JSONResponse({"ok": True, "push": bool(_fcm_sa())})


async def api_notifications(req: Request):
    d = _device(req)
    if not d:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    after = int(req.query_params.get("after", "0") or 0)
    return JSONResponse({"items": [n for n in NOTES if n["id"] > after]})


async def api_unpair(req: Request):
    d = _device(req)
    if not d:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    DEVICES.remove(d["id"])
    return JSONResponse({"ok": True})


# ------------------------------------------------------------------ Gemini Live (05.12.2026)
# Телефон (ключ устройства) или Джарвис (JARVIS_SECRET) открывают WebSocket /live. Посредник сам говорит с Gemini Live
# (ключ GEMINI_API_KEY — только здесь, на сервере), звук гоняет в обе стороны, а когда Gemini просит что-то сделать
# (функция jarvis) — передаёт просьбу Джарвису на компьютер, как обычный вопрос из приложения.
# Клиент → сюда: двоичные кадры — PCM 16 кГц 16 бит моно; текст — JSON {"type": "text", "text": …} / {"type": "stop"}.
#   {"type": "image", "data": base64 JPEG} — кадр с камеры телефона (22.12.2026; о поддержке говорит "video" в ready).
# Сюда → клиенту: двоичные — PCM 24 кГц 16 бит моно; текст — JSON ready / you / him / interrupted / turn /
# tool / tool_done / error / bye.
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_PROXY = os.environ.get("GEMINI_PROXY", "").strip()   # http://user:pass@немецкий-сервер:порт — свой прокси
GEMINI_WS = ("wss://generativelanguage.googleapis.com/ws/"
             "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
LIVE_MAX_SEC = 30 * 60
LIVE_MAX_FRAME = 600_000          # символов base64 — около 450 КБ на кадр
LIVE_NOW: dict[str, int] = {}


def _tunnel(host: str, port: int = 443):
    """Соединение с Google через свой прокси (CONNECT) — для страны, которую Google не пускает."""
    import socket
    from urllib.parse import unquote, urlparse
    u = urlparse(GEMINI_PROXY)
    s = socket.create_connection((u.hostname, u.port or 8445), timeout=15)
    auth = base64.b64encode(f"{unquote(u.username or '')}:{unquote(u.password or '')}".encode()).decode()
    s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\nProxy-Authorization: Basic {auth}\r\n\r\n".encode())
    head = b""
    while b"\r\n\r\n" not in head:
        chunk = s.recv(1024)
        if not chunk:
            break
        head += chunk
    first = head.split(b"\r\n", 1)[0].decode("latin-1")
    if " 200" not in first:
        s.close()
        raise ConnectionError(f"прокси Gemini не пустил: {first}")
    s.settimeout(None)
    return s


async def _gemini_open():
    """Подключение к Gemini Live: напрямую или через свой прокси (GEMINI_PROXY)."""
    kw = dict(max_size=None, open_timeout=15, ping_interval=20, ping_timeout=20)
    url = f"{GEMINI_WS}?key={GEMINI_KEY}"
    if GEMINI_PROXY:
        sock = await asyncio.to_thread(_tunnel, "generativelanguage.googleapis.com")
        kw.update(sock=sock, server_hostname="generativelanguage.googleapis.com")
    try:
        import websockets
        if int(str(websockets.__version__).split(".")[0]) >= 15:
            kw["proxy"] = None                                   # системный прокси не берём — только свой
    except Exception:  # noqa: BLE001
        pass
    return _ws_connect()(url, **kw)


def _ws_connect():
    try:
        from websockets.asyncio.client import connect          # websockets ≥ 13
    except ImportError:                                         # pragma: no cover
        from websockets import connect                          # старые версии
    return connect


async def _live_setup(client: str) -> dict:
    """Настройки разговора берём у Джарвиса: характер, память, голос, модель. Нет Джарвиса — простые."""
    base = {"model": os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live"), "voice": "Charon",
            "system": "Ты — Джарвис, вежливый голосовой помощник. Говори по-русски, коротко и живо, обращайся «сэр».",
            "tool": True}
    if LINK.online:
        try:
            r = await asyncio.wait_for(LINK.call("live_setup", {"client": client}, {"name": "live"}), 10)
            if isinstance(r.get("result"), dict):
                base.update({k: v for k, v in r["result"].items() if v not in (None, "")})
        except Exception as e:  # noqa: BLE001
            print(f"[live] настройки от Джарвиса не пришли: {e}", flush=True)
    return base


def _setup_msg(cfg: dict) -> dict:
    model = str(cfg["model"])
    setup = {
        "model": model if model.startswith("models/") else f"models/{model}",
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": str(cfg.get("voice") or "Charon")}}},
        },
        "systemInstruction": {"parts": [{"text": str(cfg.get("system") or "")}]},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},
    }
    if cfg.get("tool") and LINK.online:
        setup["tools"] = [{"functionDeclarations": [{
            "name": "jarvis",
            "description": ("Передать поручение или вопрос Джарвису — он работает на компьютере пользователя: клиника и "
                            "1С (записи, приёмы, выручка, пациенты), календарь, напоминания, задачи, музыка, телевизор, "
                            "умный дом, Телеграм и сообщения, звонки и действия на телефоне, файлы, почта, браузер, "
                            "агенты, память о пользователе, поиск в интернете. Для любых данных пользователя и любых "
                            "действий — только через эту функцию, не выдумывай."),
            "parameters": {"type": "OBJECT", "properties": {"command": {
                "type": "STRING",
                "description": "Полная самостоятельная формулировка по-русски, как если бы пользователь сказал её Джарвису"}},
                "required": ["command"]},
        }]}]
    return {"setup": setup}


async def live_ws(ws: WebSocket):
    auth = ws.headers.get("authorization", "")
    if STUDY_TOKEN and hmac.compare_digest(auth, f"Bearer study:{STUDY_TOKEN}"):
        return await study_live_ws(ws)
    token = auth[7:] if auth.startswith("Bearer ") else ws.query_params.get("token", "")
    is_jarvis = bool(SECRET) and hmac.compare_digest(auth, f"Bearer {SECRET}")
    dev = None if is_jarvis else DEVICES.by_token(token)
    if not (is_jarvis or dev):
        await ws.close(code=4401)
        return
    await ws.accept()
    who = "pc" if is_jarvis else "phone"
    if not GEMINI_KEY:
        await ws.send_text(json.dumps({"type": "error", "text": "На сервере не задан ключ Gemini (GEMINI_API_KEY)"}))
        await ws.close()
        return
    if LIVE_NOW.get(who, 0) >= 2:
        await ws.send_text(json.dumps({"type": "error", "text": "Уже идёт живой разговор"}))
        await ws.close()
        return
    LIVE_NOW[who] = LIVE_NOW.get(who, 0) + 1
    cfg = await _live_setup(who)
    started = time.time()
    log = {"you": "", "him": ""}
    try:
        async with await _gemini_open() as g:
            await g.send(json.dumps(_setup_msg(cfg), ensure_ascii=False))
            first = json.loads(await asyncio.wait_for(g.recv(), 15))
            if "setupComplete" not in first:
                raise RuntimeError(str(first)[:300])
            await ws.send_text(json.dumps({"type": "ready", "model": cfg["model"], "voice": cfg.get("voice"),
                                           "video": True}))
            print(f"[live] {who}: разговор начат ({cfg['model']})", flush=True)

            async def from_client():
                while True:
                    m = await ws.receive()
                    if m.get("type") == "websocket.disconnect":
                        return
                    if m.get("bytes"):
                        await g.send(json.dumps({"realtimeInput": {"audio": {
                            "mimeType": "audio/pcm;rate=16000", "data": base64.b64encode(m["bytes"]).decode()}}}))
                    elif m.get("text"):
                        try:
                            c = json.loads(m["text"])
                        except ValueError:
                            continue
                        if c.get("type") == "stop":
                            return
                        if c.get("type") == "text" and c.get("text"):
                            await g.send(json.dumps({"realtimeInput": {"text": str(c["text"])[:2000]}}, ensure_ascii=False))
                            if not str(c["text"]).startswith("["):      # напечатано, а не ответ телефона: расшифровки не будет
                                log["you"] += str(c["text"])[:2000] + " "
                        if c.get("type") == "image" and 0 < len(str(c.get("data") or "")) <= LIVE_MAX_FRAME:
                            await g.send(json.dumps({"realtimeInput": {"video": {
                                "mimeType": "image/jpeg", "data": str(c["data"])}}}))
                        if c.get("type") == "mic_off":
                            await g.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
                    if time.time() - started > LIVE_MAX_SEC:
                        await ws.send_text(json.dumps({"type": "error", "text": "Разговор длится полчаса — завершаю"}))
                        return

            async def run_tool(fc: dict):
                cid, name = fc.get("id"), fc.get("name")
                cmd = str((fc.get("args") or {}).get("command") or "").strip()
                await ws.send_text(json.dumps({"type": "tool", "command": cmd}, ensure_ascii=False))
                out: dict = {}
                try:
                    r = await LINK.call("ask", {"text": cmd, "phone": who == "phone", "live": True},
                                        dev or {"name": "Живой разговор"})
                    if "error" in r:
                        raise RuntimeError(r["error"])
                    out = r.get("result") or {}
                    resp = {"result": (out.get("reply") or "Готово.")[:6000]}
                except Exception as e:  # noqa: BLE001
                    resp = {"error": f"Джарвис не смог: {e}"[:500]}
                await ws.send_text(json.dumps({"type": "tool_done", "command": cmd, "reply": out.get("reply", ""),
                                               "screen": out.get("screen", ""), "phone": out.get("phone") or [],
                                               "agent": out.get("agent", ""), "error": resp.get("error", "")},
                                              ensure_ascii=False))
                await g.send(json.dumps({"toolResponse": {"functionResponses": [
                    {"id": cid, "name": name, "response": resp}]}}, ensure_ascii=False))

            async def save_turn():
                you, him = log["you"].strip(), log["him"].strip()
                log.update(you="", him="")
                if (you or him) and LINK.online:
                    try:
                        await LINK.call("live_log", {"you": you, "him": him, "client": who}, dev or {"name": "live"})
                    except Exception:  # noqa: BLE001
                        pass

            async def from_gemini():
                async for raw in g:
                    msg = json.loads(raw)
                    sc = msg.get("serverContent")
                    if sc:
                        for part in (sc.get("modelTurn") or {}).get("parts") or []:
                            data = (part.get("inlineData") or {}).get("data")
                            if data:
                                await ws.send_bytes(base64.b64decode(data))
                        t = (sc.get("inputTranscription") or {}).get("text")
                        if t:
                            log["you"] += t
                            await ws.send_text(json.dumps({"type": "you", "text": t}, ensure_ascii=False))
                        t = (sc.get("outputTranscription") or {}).get("text")
                        if t:
                            log["him"] += t
                            await ws.send_text(json.dumps({"type": "him", "text": t}, ensure_ascii=False))
                        if sc.get("interrupted"):
                            await ws.send_text(json.dumps({"type": "interrupted"}))
                        if sc.get("turnComplete"):
                            await ws.send_text(json.dumps({"type": "turn"}))
                            asyncio.create_task(save_turn())
                    tc = msg.get("toolCall")
                    if tc:
                        for fc in tc.get("functionCalls") or []:
                            asyncio.create_task(run_tool(fc))
                    if msg.get("goAway"):
                        await ws.send_text(json.dumps({"type": "error", "text": "Gemini скоро завершит разговор"}))

            tasks = [asyncio.create_task(from_client()), asyncio.create_task(from_gemini())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                    raise t.exception()
            await save_turn()
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        txt = str(e)
        if "location" in txt.lower():
            txt = "Google не пускает этот сервер (страна не поддерживается)"
        elif "1008" in txt or "API key" in txt:
            txt = f"Gemini не принял ключ или модель: {txt[:200]}"
        print(f"[live] {who}: {txt[:300]}", flush=True)
        try:
            await ws.send_text(json.dumps({"type": "error", "text": txt[:300]}, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass
    finally:
        LIVE_NOW[who] = max(0, LIVE_NOW.get(who, 1) - 1)
        print(f"[live] {who}: разговор окончен ({int(time.time() - started)} с)", flush=True)
        try:
            await ws.send_text(json.dumps({"type": "bye"}))
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ Gemini Live для «Джарвис · Учёба» (детский планшет)
# Подключается сервер Учёбы с домашнего компьютера: ключ study:<hmac(JARVIS_SECRET, "study-live")>, сам секрет он не
# передаёт. Здесь НЕТ функции jarvis и вообще никаких обращений к Джарвису (клиника, 1С, сообщения) — только то, что
# объявил сервер Учёбы: его инструменты сюда приходят в первом сообщении {"type": "setup", ...}, а вызовы уходят обратно
# ему ({"type": "tool_call"}) и возвращаются ответом ({"type": "tool_result"}).
# Дополнительно: кадры камеры ({"type": "image", "data": base64 jpeg}), продолжение сессии после разрыва (handle),
# расход токенов ({"type": "usage"}), эмоциональный диалог и проактивность (если модель их не примет — без них).
STUDY_TOKEN = hmac.new(SECRET.encode(), b"study-live", hashlib.sha256).hexdigest() if SECRET else ""
STUDY_MAX_SEC = 4 * 3600
STUDY_NOW = {"n": 0}


def _study_setup(c: dict, extras: bool) -> dict:
    model = str(c.get("model") or os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live"))
    gen = {"responseModalities": ["AUDIO"],
           "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": str(c.get("voice") or "Puck")[:30]}}}}
    setup = {
        "model": model if model.startswith("models/") else f"models/{model}",
        "generationConfig": gen,
        "systemInstruction": {"parts": [{"text": str(c.get("system") or "")[:30000]}]},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "contextWindowCompression": {"slidingWindow": {}},
        "sessionResumption": {"handle": str(c["resume"])} if c.get("resume") else {},
    }
    # сколько тишины ждать, прежде чем ответить (дети говорят с паузами), 06.12.2026
    try:
        sil = int(c.get("silence_ms") or 0)
    except (TypeError, ValueError):
        sil = 0
    if 200 <= sil <= 5000:
        setup["realtimeInputConfig"] = {"automaticActivityDetection": {
            "silenceDurationMs": sil, "endOfSpeechSensitivity": "END_SENSITIVITY_LOW"}}
    decl = [d for d in (c.get("tools") or []) if isinstance(d, dict) and d.get("name") and d.get("name") != "jarvis"][:12]
    if decl:
        setup["tools"] = [{"functionDeclarations": decl}]
    if extras:
        if c.get("affective"):
            gen["enableAffectiveDialog"] = True
        if c.get("proactive"):
            setup["proactivity"] = {"proactiveAudio": True}
    return {"setup": setup}


async def study_live_ws(ws: WebSocket):
    await ws.accept()
    if not GEMINI_KEY:
        await ws.send_text(json.dumps({"type": "error", "text": "На сервере не задан ключ Gemini (GEMINI_API_KEY)"}))
        await ws.close()
        return
    if STUDY_NOW["n"] >= 3:
        await ws.send_text(json.dumps({"type": "error", "text": "Уже идут три детских разговора"}))
        await ws.close()
        return
    STUDY_NOW["n"] += 1
    started = time.time()
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), 15))
        if first.get("type") != "setup":
            raise RuntimeError("нет настроек разговора")
        want_extras = bool(first.get("affective") or first.get("proactive"))
        g_cm = g = None
        for extras in ((True, False) if want_extras else (False,)):
            g_cm = await _gemini_open()
            g = await g_cm.__aenter__()
            await g.send(json.dumps(_study_setup(first, extras), ensure_ascii=False))
            ans = json.loads(await asyncio.wait_for(g.recv(), 15))
            if "setupComplete" in ans:
                break
            await g_cm.__aexit__(None, None, None)
            g_cm = g = None
            if not extras or not want_extras:
                raise RuntimeError(str(ans)[:300])
        if g is None:
            raise RuntimeError("Gemini не принял настройки")
        try:
            await ws.send_text(json.dumps({"type": "ready", "model": first.get("model") or "", "extras": extras}))
            print(f"[live] учёба: разговор начат (эмоции/проактивность: {'да' if extras else 'нет'})", flush=True)

            async def from_client():
                while True:
                    m = await ws.receive()
                    if m.get("type") == "websocket.disconnect":
                        return
                    if m.get("bytes"):
                        await g.send(json.dumps({"realtimeInput": {"audio": {
                            "mimeType": "audio/pcm;rate=16000", "data": base64.b64encode(m["bytes"]).decode()}}}))
                    elif m.get("text"):
                        try:
                            c = json.loads(m["text"])
                        except ValueError:
                            continue
                        t = c.get("type")
                        if t == "stop":
                            return
                        if t == "text" and c.get("text"):
                            await g.send(json.dumps({"realtimeInput": {"text": str(c["text"])[:4000]}}, ensure_ascii=False))
                        elif t == "image" and c.get("data"):
                            await g.send(json.dumps({"realtimeInput": {"video": {
                                "mimeType": "image/jpeg", "data": str(c["data"])}}}))
                        elif t == "mic_off":
                            await g.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
                        elif t == "tool_result" and c.get("id"):
                            await g.send(json.dumps({"toolResponse": {"functionResponses": [{
                                "id": c["id"], "name": c.get("name") or "",
                                "response": c.get("response") if isinstance(c.get("response"), dict) else {"result": str(c.get("response"))}}]}},
                                ensure_ascii=False))
                    if time.time() - started > STUDY_MAX_SEC:
                        await ws.send_text(json.dumps({"type": "error", "text": "Разговор идёт четыре часа — завершаю"}))
                        return

            async def from_gemini():
                async for raw in g:
                    msg = json.loads(raw)
                    sc = msg.get("serverContent")
                    if sc:
                        for part in (sc.get("modelTurn") or {}).get("parts") or []:
                            data = (part.get("inlineData") or {}).get("data")
                            if data:
                                await ws.send_bytes(base64.b64decode(data))
                        for key, typ in (("inputTranscription", "you"), ("outputTranscription", "him")):
                            t = (sc.get(key) or {}).get("text")
                            if t:
                                await ws.send_text(json.dumps({"type": typ, "text": t}, ensure_ascii=False))
                        if sc.get("interrupted"):
                            await ws.send_text(json.dumps({"type": "interrupted"}))
                        if sc.get("turnComplete"):
                            await ws.send_text(json.dumps({"type": "turn"}))
                    for fc in (msg.get("toolCall") or {}).get("functionCalls") or []:
                        await ws.send_text(json.dumps({"type": "tool_call", "id": fc.get("id"), "name": fc.get("name"),
                                                       "args": fc.get("args") or {}}, ensure_ascii=False))
                    if msg.get("toolCallCancellation"):
                        await ws.send_text(json.dumps({"type": "tool_cancel", "ids": msg["toolCallCancellation"].get("ids") or []}))
                    sr = msg.get("sessionResumptionUpdate")
                    if sr and sr.get("resumable") and sr.get("newHandle"):
                        await ws.send_text(json.dumps({"type": "resume", "handle": sr["newHandle"]}))
                    um = msg.get("usageMetadata")
                    if um:
                        await ws.send_text(json.dumps({"type": "usage", "usage": um}))
                    if msg.get("goAway"):
                        await ws.send_text(json.dumps({"type": "goaway", "left": (msg["goAway"] or {}).get("timeLeft", "")}))

            tasks = [asyncio.create_task(from_client()), asyncio.create_task(from_gemini())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                    raise t.exception()
        finally:
            await g_cm.__aexit__(None, None, None)
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        txt = str(e)
        if "location" in txt.lower():
            txt = "Google не пускает этот сервер (страна не поддерживается)"
        elif "1008" in txt or "API key" in txt:
            txt = f"Gemini не принял ключ или модель: {txt[:200]}"
        print(f"[live] учёба: {txt[:300]}", flush=True)
        try:
            await ws.send_text(json.dumps({"type": "error", "text": txt[:300]}, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass
    finally:
        STUDY_NOW["n"] = max(0, STUDY_NOW["n"] - 1)
        print(f"[live] учёба: разговор окончен ({int(time.time() - started)} с)", flush=True)
        try:
            await ws.send_text(json.dumps({"type": "bye"}))
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


async def live_check(_req: Request):
    """Проверка: пускает ли Google этот сервер и принят ли ключ (для «Обновить посредника.bat»)."""
    if not GEMINI_KEY:
        return JSONResponse({"ok": False, "why": "нет ключа GEMINI_API_KEY"})
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10, **({"proxy": GEMINI_PROXY} if GEMINI_PROXY else {})) as c:
            r = await c.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": GEMINI_KEY})
        if r.status_code == 200:
            return JSONResponse({"ok": True})
        why = "страна сервера не поддерживается" if "location" in r.text.lower() else f"ответ {r.status_code}"
        return JSONResponse({"ok": False, "why": why})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "why": f"нет связи: {type(e).__name__}"})


async def health(_req: Request):
    return Response("ok")


async def push_check(_req: Request):
    """Проверка push (для «Обновить посредника.bat»): есть ли ключ Firebase, пускает ли Google, сколько телефонов с push."""
    if not _fcm_sa():
        return JSONResponse({"ok": False, "why": "нет ключа Firebase (data/firebase.json)"})
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            await _fcm_token(c)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "why": f"Google не принял ключ: {str(e)[:150]}"})
    return JSONResponse({"ok": True, "phones": sum(1 for d in DEVICES.items if d.get("fcm"))})


app = Starlette(routes=[
    Route("/health", health),
    Route("/api/pair", api_pair, methods=["POST"]),
    Route("/api/status", api_status),
    Route("/api/call", api_call, methods=["POST"]),
    Route("/api/push_token", api_push_token, methods=["POST"]),
    Route("/api/notifications", api_notifications),
    Route("/api/unpair", api_unpair, methods=["POST"]),
    WebSocketRoute("/jarvis", jarvis_ws),
    WebSocketRoute("/live", live_ws),
    Route("/live/check", live_check),
    Route("/push/check", push_check),
])

if not SECRET:
    print("[relay] ВНИМАНИЕ: не задан JARVIS_SECRET — Джарвис не сможет подключиться", flush=True)
