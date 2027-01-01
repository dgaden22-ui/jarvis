"""Джарвис · Учёба — сервер репетитора для планшета (в домашней сети).

Запуск: «Учёба для планшета.bat» в папке Джарвиса (Python из .venv Джарвиса). Только стандартная библиотека.
- TCP 8790 (config.json → port): страница репетитора для планшета (web/) и API /api/*.
- UDP 8791: планшет сам находит компьютер в сети («JARVIS_STUDY?» → «JARVIS_STUDY <порт> <имя>»).
- Сопряжение: при запуске в окне показывается код из 4 цифр; планшет вводит его один раз и получает ключ.
  Все /api/* кроме ping/pair — только с этим ключом (заголовок X-Token или ?t=).
- К основному Джарвису (1С, клиника, ключи, файлы) отсюда доступа нет: только DeepSeek/Gemini для учёбы.
"""
from __future__ import annotations

import os as _os
import time as _time
try:                                      # отметка запуска — видно, что процесс вообще стартовал
    _os.makedirs(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data"), exist_ok=True)
    with open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "study.log"), "a", encoding="utf-8") as _f:
        _f.write(_time.strftime("%Y-%m-%d %H:%M:%S ") + f"[процесс] {_os.getpid()} запускается\n")
except Exception:  # noqa: BLE001
    pass

import json
import mimetypes
import os
import random
import re
import secrets
import socket
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import tutor  # noqa: E402
    import books  # noqa: E402
    import practice  # noqa: E402
    import pagefind  # noqa: E402
    import voice  # noqa: E402
    import extras  # noqa: E402
    import live  # noqa: E402
    import voskget  # noqa: E402
    import english  # noqa: E402
    import poems  # noqa: E402
    import voiceid  # noqa: E402
except BaseException:  # noqa: BLE001
    (HERE / "data").mkdir(parents=True, exist_ok=True)
    with open(HERE / "data" / "study.log", "a", encoding="utf-8") as _f:
        _f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "[ПАДЕНИЕ при загрузке]\n" + traceback.format_exc() + "\n")
    raise

VERSION = "0.19"
DATA = HERE / "data"
WEB = HERE / "web"
APK = HERE / "apk"
CFG_FILE = HERE / "config.json"

DEFAULT_CFG = {
    "port": 8790,
    "discovery_port": 8791,
    "children": [],
    "models": {"read": "deepseek-flash", "tutor": "deepseek-v4-pro", "read_fallback": "gemini"},
    # $ за 1 млн токенов: in — без кэша, hit — из кэша, out — ответ (deepseek-flash — по дневной «пиковой» цене)
    "prices": {"deepseek-v4-pro": {"in": 0.435, "hit": 0.003625, "out": 0.87},
               "deepseek-flash": {"in": 0.30, "hit": 0.006, "out": 1.20}},
    "usd_rub": 95,
    "limits": {"day_rub": 100},
    "allow_final_answer": False,
    "voice": "silero",          # silero — голос основного Джарвиса с компьютера; android — голос планшета
    "speaker": "",              # голос Silero; пусто — как у основного Джарвиса
    "page_find": True,          # искать и выпрямлять страницу в кадре
    "live": {},                 # живой разговор (Gemini Live) — значения по умолчанию в live.DEFAULTS
}

LOCK = threading.RLock()
PAIR = {"code": f"{random.randint(0, 9999):04d}"}
ADMIN_ORIGINS = ("http://localhost:8765", "http://127.0.0.1:8765")


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    try:
        print(line, flush=True)
    except Exception:  # noqa: BLE001  (запуск без окна)
        pass
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        with open(DATA / "study.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d ") + line + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- настройки и хранилище


def load_cfg() -> dict:
    try:
        cfg = json.loads(CFG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    merged = json.loads(json.dumps(DEFAULT_CFG))
    for k, v in cfg.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def save_cfg(cfg: dict):
    CFG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def jload(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def jsave(p: Path, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def tokens() -> dict:
    return jload(DATA / "devices.json", {})


def session_path(child: str, day: str | None = None) -> Path:
    return DATA / "sessions" / re.sub(r"[^\w-]", "_", child or "x") / f"{day or time.strftime('%Y-%m-%d')}.json"


def load_session(child: str) -> dict:
    return jload(session_path(child), {"messages": [], "level": 0, "shots": 0, "started": time.time()})


def save_session(child: str, s: dict):
    jsave(session_path(child), s)


def child_by_id(cfg: dict, cid: str) -> dict | None:
    return next((c for c in cfg.get("children") or [] if str(c.get("id")) == str(cid)), None)


def latest_apk() -> tuple[int, Path | None]:
    best, path = 0, None
    for p in APK.glob("JarvisStudy-0.*.apk"):
        m = re.search(r"JarvisStudy-0\.(\d+)\.apk$", p.name)
        if m and int(m.group(1)) > best:
            best, path = int(m.group(1)), p
    return best, path


# ---------------------------------------------------------------- логика API


def save_and_crop(cfg: dict, child: str, jpeg: bytes, tag: str = "") -> tuple[bytes, str, str, bool]:
    """Сохранить снимок и (если включено) найти и выпрямить страницу. → (jpeg, день, имя файла, страница найдена)."""
    day = time.strftime("%Y-%m-%d")
    shot_dir = DATA / "shots" / day
    shot_dir.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%H%M%S") + f"_{child or 'x'}{tag}.jpg"
    (shot_dir / name).write_bytes(jpeg)
    found = False
    if cfg.get("page_find", True):
        try:
            page, info = pagefind.find(jpeg)
            if page:
                name = name.replace(".jpg", "_page.jpg")
                (shot_dir / name).write_bytes(page)
                jpeg, found = page, True
            else:
                log("[страница] не нашёл:", info)
        except Exception as e:  # noqa: BLE001
            log("[страница] ошибка:", e)
    return jpeg, day, name, found


def api_shot(cfg: dict, child: str, jpeg: bytes) -> dict:
    if len(jpeg) < 1000:
        return {"error": "пустой снимок"}
    jpeg, day, name, page_info = save_and_crop(cfg, child, jpeg)
    usage = tutor.Usage(DATA / "usage.json", cfg)
    if usage.over_limit():
        return {"error": "Дневной лимит на ИИ исчерпан — продолжим завтра или попроси папу увеличить лимит."}
    t0 = time.time()
    r = tutor.read_shot(jpeg, cfg, usage, child)
    r["file"] = f"{day}/{name}"
    r["page_found"] = bool(page_info)
    try:
        bp = books.find_page(child, r)
    except Exception as e:  # noqa: BLE001
        bp = None
        log("[учебник] поиск страницы:", e)
    if bp:
        r["book"] = {"title": bp["title"], "page_index": bp["page_index"], "text": bp["text"], "score": bp["score"]}
    log(f"[снимок] {child}: {r.get('kind')} стр.{r.get('page') or '-'} заданий {len(r.get('tasks') or [])}"
        f" ({r.get('engine', '?')}, {time.time() - t0:.1f} с)" + (f" ошибка: {r['error']}" if r.get("error") else ""))
    with LOCK:
        s = load_session(child)
        txt = tutor.shot_as_text(r)
        if r.get("book"):
            txt += (f"\n[Точный текст этой страницы из учебника «{r['book']['title']}» (стр. PDF {r['book']['page_index']}) — "
                    "для сверки задания; печатный текст бери отсюда]\n" + r["book"]["text"])
        s["messages"].append({"role": "user", "content": txt, "kind": "shot", "t": time.time(),
                              "file": r["file"]})
        s["shots"] = s.get("shots", 0) + 1
        s["last_shot"] = r
        save_session(child, s)
    live.notify(child, "shot", r)
    return r


def api_chat(cfg: dict, child: str, text: str, action: str) -> dict:
    c = child_by_id(cfg, child)
    if not c:
        return {"error": "Сначала выберите, кто занимается."}
    usage = tutor.Usage(DATA / "usage.json", cfg)
    if usage.over_limit():
        return {"say": "На сегодня мой лимит закончился. Продолжим завтра!", "show": "", "error": "limit"}
    prefix = {"check": "[Ребёнок нажал «Проверь»: проверь его решение на последнем снимке.] ",
              "hint": "[Ребёнок нажал «Подсказка»: дай следующую ступень помощи.] ",
              "explain": "[Ребёнок нажал «Объясни задание»: объясни, что требуется в задании на снимке, не решая его.] ",
              }.get(action, "")
    msg = (prefix + (text or "")).strip()
    if not msg:
        return {"error": "пустое сообщение"}
    with LOCK:
        s = load_session(child)
        hist = [{"role": m["role"], "content": m["content"]} for m in s["messages"]]
        hist.append({"role": "user", "content": msg})
        level = int(s.get("level", 0))
    if action == "hint":
        level = min(4, level)        # модель сама поднимет на одну ступень
    try:
        d = tutor.tutor_reply(hist, c, level, cfg, usage)
    except Exception as e:  # noqa: BLE001
        log("[репетитор] ошибка:", e)
        return {"say": "Что-то со связью. Попробуй ещё раз через минутку.", "show": "", "error": str(e)[:200]}
    with LOCK:
        s = load_session(child)
        s["messages"].append({"role": "user", "content": msg, "kind": action or "text", "t": time.time()})
        s["messages"].append({"role": "assistant", "content": json.dumps({"say": d["say"], "show": d["show"]},
                                                                         ensure_ascii=False),
                              "say": d["say"], "show": d["show"], "visual": d.get("visual") or [], "t": time.time()})
        s["level"] = d.get("level", level)
        awards = []
        if action == "check":
            s["checks"] = s.get("checks", 0) + 1
            if d.get("mistakes"):
                s["fix_pending"] = True
            else:
                a = extras.award(child, "self_fix" if s.get("fix_pending") else "check_clean",
                                 why="сам нашёл и исправил ошибку" if s.get("fix_pending") else "задание без ошибок")
                s["fix_pending"] = False
                if a:
                    awards.append(a)
        if action == "new":
            s["fix_pending"] = False
        if action == "hint":
            s["hints"] = s.get("hints", 0) + 1
        save_session(child, s)
    try:
        practice.add_mistakes(child, d.get("mistakes") or [])
        extras.add_kinds(child, d.get("mistakes") or [])
    except Exception as e:  # noqa: BLE001
        log("[тетрадь ошибок]", e)
    if awards:
        d["awards"] = awards
    live.notify(child, "chat", d)
    log(f"[репетитор] {c.get('name')}: {action or 'текст'} → уровень {d.get('level')}")
    return d


def api_new_task(child: str):
    with LOCK:
        s = load_session(child)
        s["level"] = 0
        s["fix_pending"] = False
        s["messages"].append({"role": "user", "content": "[Переходим к новому заданию. Уровень помощи сброшен.]",
                              "kind": "new", "t": time.time()})
        save_session(child, s)


def api_report(cfg: dict, child: str) -> dict:
    c = child_by_id(cfg, child) or {"name": "?", "grade": "?"}
    s = load_session(child)
    if not s["messages"]:
        return {"report": "Сегодня занятий не было."}
    usage = tutor.Usage(DATA / "usage.json", cfg)
    try:
        rep = tutor.make_report([{"role": m["role"], "content": m.get("say") or m["content"]} for m in s["messages"]],
                                c, cfg, usage)
    except Exception as e:  # noqa: BLE001
        rep = f"Отчёт не получился: {e}"
    minutes = int((time.time() - s.get("started", time.time())) / 60)
    head = (f"{c.get('name')}, {time.strftime('%d.%m')}: снимков {s.get('shots', 0)}, проверок {s.get('checks', 0)}, "
            f"подсказок {s.get('hints', 0)}, с первого снимка прошло {minutes} мин.")
    text = head + "\n" + rep
    jsave(DATA / "reports" / f"{time.strftime('%Y-%m-%d')}_{child}.json", {"text": text, "t": time.time()})
    log("[отчёт]", text.replace("\n", " | ")[:300])
    return {"report": text}


# ---------------------------------------------------------------- HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "JarvisStudy/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # тише в консоли
        pass

    # --- ответы
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self._cors()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, d, code: int = 200):
        self._send(code, json.dumps(d, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 300 * 1024 * 1024:
            raise ValueError("слишком большой запрос")
        return self.rfile.read(n) if n else b""

    def _authed(self, q: dict) -> str | None:
        tok = self.headers.get("X-Token") or (q.get("t") or [""])[0]
        if not tok:
            return None
        dev = tokens().get(tok)
        return dev["name"] if dev else None

    # --- маршруты
    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Token")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _cors(self):
        o = self.headers.get("Origin", "")
        if o in ADMIN_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")

    def _route(self, method: str):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path
        try:
            if path == "/apk":                # ручная установка: открыть в браузере планшета (только домашняя сеть)
                import ipaddress
                if not ipaddress.ip_address(self.client_address[0]).is_private:
                    return self._send(403, b"forbidden", "text/plain")
                ver, p = latest_apk()
                if not p:
                    return self._send(404, "Нет файла приложения".encode(), "text/plain; charset=utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive")
                self.send_header("Content-Disposition", f'attachment; filename="{p.name}"')
                self.send_header("Content-Length", str(p.stat().st_size))
                self.end_headers()
                self.wfile.write(p.read_bytes())
                return None
            if not path.startswith("/api/"):
                return self._static(path)
            if path == "/api/ping":
                return self._json({"ok": True, "name": "Джарвис · Учёба", "version": VERSION,
                                   "host": socket.gethostname()})
            if path == "/api/pair" and method == "POST":
                d = json.loads(self._body() or b"{}")
                if str(d.get("code", "")).strip() != PAIR["code"]:
                    log("[сопряжение] неверный код с", self.client_address[0])
                    time.sleep(1.5)
                    return self._json({"error": "Неверный код. Код показан в окне «Учёба» на компьютере."}, 403)
                tok = secrets.token_urlsafe(24)
                with LOCK:
                    t = tokens()
                    t[tok] = {"name": str(d.get("device") or "планшет")[:60], "ip": self.client_address[0],
                              "t": time.time()}
                    jsave(DATA / "devices.json", t)
                log("[сопряжение] подключено устройство:", d.get("device"), self.client_address[0])
                return self._json({"token": tok})
            if path.startswith("/api/admin/"):
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    return self._json({"error": "настройки — только с этого компьютера"}, 403)
                return admin(self, method, path, q)
            if not self._authed(q):
                return self._json({"error": "нужно сопряжение"}, 401)
            cfg = load_cfg()
            if path == "/api/state":
                usage = tutor.Usage(DATA / "usage.json", cfg)
                return self._json({"voice": "silero" if cfg.get("voice", "silero") == "silero" and voice.ready() else "android",
                                   "children": cfg.get("children") or [], "rub_today": round(usage.today(), 2),
                                   "limit_rub": (cfg.get("limits") or {}).get("day_rub", 0),
                                   "key": tutor.key_source(), "version": VERSION, "live": live.public_state(cfg)})
            if path == "/api/live/ws":
                # приложение передаёт всё одной строкой child: «id» или «id&mode=english&unit=3»
                parts = (q.get("child") or [""])[0].split("&")
                extra = dict(x.split("=", 1) for x in parts[1:] if "=" in x)
                c = child_by_id(cfg, parts[0])
                if not c:
                    return self._json({"error": "нет ребёнка"}, 400)
                live.serve(self, cfg, c, LIVE_API, extra.get("mode") or (q.get("mode") or [""])[0],
                           int(extra.get("unit") or (q.get("unit") or [0])[0] or 0))
                return None
            if path == "/api/child" and method == "POST":
                d = json.loads(self._body() or b"{}")
                name = str(d.get("name") or "").strip()[:40]
                if not name:
                    return self._json({"error": "нужно имя"}, 400)
                with LOCK:
                    cfg = load_cfg()
                    kids = cfg.setdefault("children", [])
                    c = child_by_id(cfg, d.get("id")) if d.get("id") else None
                    if not c:
                        c = {"id": str(int(time.time()))}
                        kids.append(c)
                    c.update(name=name, grade=str(d.get("grade") or "").strip()[:4],
                             books=str(d.get("books") or "").strip()[:300])
                    save_cfg(cfg)
                return self._json({"ok": True, "child": c})
            if path == "/api/session":
                child = (q.get("child") or [""])[0]
                s = load_session(child)
                msgs = [m for m in s["messages"] if m.get("kind") != "new"]
                return self._json({"messages": msgs[-60:], "level": s.get("level", 0)})
            if path == "/api/shot" and method == "POST":
                child = (q.get("child") or [""])[0]
                return self._json(api_shot(cfg, child, self._body()))
            if path == "/api/chat" and method == "POST":
                d = json.loads(self._body() or b"{}")
                return self._json(api_chat(cfg, str(d.get("child", "")), str(d.get("text", "")),
                                           str(d.get("action", ""))))
            if path == "/api/new_task" and method == "POST":
                d = json.loads(self._body() or b"{}")
                api_new_task(str(d.get("child", "")))
                return self._json({"ok": True})
            if path == "/api/report" and method == "POST":
                d = json.loads(self._body() or b"{}")
                return self._json(api_report(cfg, str(d.get("child", ""))))
            if path == "/api/tts":
                text = (q.get("text") or [""])[0][:1500]
                try:
                    rate = float((q.get("rate") or ["1"])[0])
                except ValueError:
                    rate = 1.0
                try:
                    wav = voice.synth(text, rate, cfg.get("speaker") or "")
                except Exception as e:  # noqa: BLE001
                    log("[голос]", e)
                    wav = None
                if not wav:
                    return self._send(204, b"", "text/plain")
                return self._send(200, wav, "audio/wav", {"Cache-Control": "max-age=600"})
            if path.startswith("/api/practice/"):
                return practice_api(self, cfg, method, path, q)
            if path.startswith("/api/english/"):
                return english_api(self, cfg, method, path, q)
            if path.startswith("/api/plan"):
                return plan_api(self, cfg, method, path, q)
            if path.startswith("/api/voice"):                 # узнавание голоса (07.12.2026)
                cid = (q.get("child") or [""])[0]
                c = child_by_id(cfg, cid)
                if not c:
                    return self._json({"error": "нет ребёнка"}, 400)
                if path == "/api/voice/forget" and method == "POST":
                    voiceid.forget(cid)
                    log(f"[голос] {c.get('name')}: запись голоса удалена")
                elif path == "/api/voice/toggle" and method == "POST":
                    on = json.loads(self._body() or b"{}").get("on")
                    full = load_cfg()
                    for k in full.get("children") or []:
                        if str(k.get("id")) == cid:
                            k["voice_only"] = bool(on)
                    save_cfg(full)
                    c["voice_only"] = bool(on)
                return self._json({"enrolled": voiceid.enrolled(cid), "status": voiceid.status(), "ready": voiceid.ready(),
                                   "voice_only": c.get("voice_only", True), "need": voiceid.ENROLL_SEC})
            if path == "/api/belt":
                return self._json(extras.belt((q.get("child") or [""])[0]))
            if path == "/api/live/want":
                return self._json({"want": extras.live_want()})
            if path == "/api/live/frame" and method == "POST":
                body = self._body()
                if len(body) > 500:
                    extras.live_frame(self._authed(q) or "планшет", body, (q.get("child") or [""])[0])
                return self._json({"want": extras.live_want()})
            if path == "/api/app/latest":
                ver, p = latest_apk()
                return self._json({"versionCode": ver, "name": p.name if p else "",
                                   "size": p.stat().st_size if p else 0})
            if path == "/api/book/page":            # картинка страницы учебника (скан) — показать ребёнку
                p = books.page_image((q.get("book") or [""])[0], int((q.get("n") or ["0"])[0] or 0))
                if not p:
                    return self._json({"error": "нет картинки страницы"}, 404)
                return self._send(200, p.read_bytes(), "image/jpeg")
            if path == "/api/app/vosk":
                if not voskget.ready():
                    voskget.fetch(log)
                    return self._json({"error": "Компьютер скачивает распознавание речи", "pct": voskget.STATE["pct"],
                                       "why": voskget.STATE["err"]}, 503)
                return self._file_range(voskget.ZIP, "application/zip")
            if path == "/api/app/apk":
                ver, p = latest_apk()
                if not p:
                    return self._json({"error": "нет файла"}, 404)
                data = p.read_bytes()
                return self._send(200, data, "application/vnd.android.package-archive",
                                  {"Content-Disposition": f'attachment; filename="{p.name}"'})
            return self._json({"error": "нет такого адреса"}, 404)
        except Exception as e:  # noqa: BLE001
            log("[ошибка]", path, type(e).__name__, e)
            traceback.print_exc()
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def _file_range(self, p: Path, ctype: str):
        """Отдать большой файл кусками, с докачкой (Range)."""
        size = p.stat().st_size
        start = 0
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            try:
                start = min(size, int(rng[6:].split("-")[0] or 0))
            except ValueError:
                start = 0
        self.send_response(206 if start else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size - start))
        self.send_header("Accept-Ranges", "bytes")
        if start:
            self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            while True:
                b = f.read(256 * 1024)
                if not b:
                    break
                self.wfile.write(b)
        return None

    def _static(self, path: str):
        if path in ("", "/"):
            path = "/index.html"
        p = (WEB / path.lstrip("/")).resolve()
        if not str(p).startswith(str(WEB.resolve())) or not p.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        return self._send(200, p.read_bytes(), ctype)


# ---------------------------------------------------------------- тренажёры и режимы (practice.py)


def _last_page_text(child: str) -> str:
    s = load_session(child)
    b = (s.get("last_shot") or {}).get("book") or {}
    return b.get("text") or ""


def _session_note(child: str, text: str, kind: str):
    with LOCK:
        s = load_session(child)
        s["messages"].append({"role": "user", "content": text, "kind": kind, "t": time.time()})
        save_session(child, s)


def practice_api(h: "Handler", cfg: dict, method: str, path: str, q: dict):
    jd = {}
    raw = b""
    if method == "POST":
        raw = h._body()
        if h.headers.get("Content-Type", "").startswith("application/json"):
            jd = json.loads(raw or b"{}")
    cid = str(jd.get("child") or (q.get("child") or [""])[0])
    c = child_by_id(cfg, cid)
    if not c:
        return h._json({"error": "Сначала выберите, кто занимается."}, 400)
    usage = tutor.Usage(DATA / "usage.json", cfg)
    ai = path.endswith(("/new", "/check", "/review"))
    if ai and usage.over_limit():
        return h._json({"error": "На сегодня лимит на ИИ закончился — тренажёры счёта, слов и английского работают и без него."})
    try:
        if path == "/api/practice/drill":
            kind = (q.get("kind") or ["mult"])[0]
            if kind in ("mult", "mental"):
                return h._json(practice.drill_math(c, kind))
            if kind == "words":
                return h._json(practice.drill_words(c))
            if kind == "english":
                return h._json(practice.drill_english(c, (q.get("mode") or [""])[0]))
            return h._json({"error": "нет такого тренажёра"}, 400)
        if path == "/api/practice/answer" and method == "POST":
            item = jd.get("item") or {}
            if item.get("kind") == "english" and jd.get("heard"):
                item["heard"] = jd["heard"]
            r = practice.drill_answer(cid, item, str(jd.get("answer") or ""))
            if r.get("ok"):
                a = extras.award(cid, "drill")
                if a:
                    r["awards"] = [a]
            if item.get("kind") == "words":
                practice.words_answer(cid, item.get("full", ""), r["ok"])
            if item.get("kind") == "english":
                practice.english_stat(cid, item.get("answer", ""), r["ok"])
            return h._json(r)
        if path == "/api/practice/blitz_done" and method == "POST":
            r = practice.blitz_done(cid, str(jd.get("kind") or ""), int(jd.get("ok") or 0), int(jd.get("total") or 0),
                                    float(jd.get("seconds") or 0))
            a = extras.award(cid, "blitz", why=f"блиц: {jd.get('ok')} верных") if int(jd.get("ok") or 0) >= 5 else None
            r["awards"] = [a] if a else []
            log(f"[блиц] {c.get('name')}: {jd.get('kind')} {jd.get('ok')}/{jd.get('total')} за {r['min']} мин"
                + (" — рекорд!" if r["record"] else ""))
            return h._json(r)
        if path == "/api/practice/review":
            d = practice.review_tasks(c, cfg, usage)
            if not d.get("empty"):
                _session_note(cid, "[Повторение тетради ошибок. Задания:]\n" + "\n".join(t.get("text", "") for t in d.get("tasks") or []), "review")
            return h._json(d)
        if path == "/api/practice/review_done" and method == "POST":
            for k in jd.get("keys") or []:
                practice.review_done(cid, str(k), bool(jd.get("ok")))
            a = extras.award(cid, "review", why="повторил тему из тетради ошибок") if jd.get("ok") else None
            return h._json({"ok": True, "awards": [a] if a else []})
        if path == "/api/practice/dictation/new" and method == "POST":
            d = practice.new_dictation(c, cfg, usage, str(jd.get("kind") or "text"), str(jd.get("topic") or ""))
            log(f"[диктант] {c.get('name')}: {d.get('title')}, частей {len(d.get('chunks') or [])}")
            return h._json(d)
        if path == "/api/practice/dictation/check" and method == "POST":
            shot = api_shot(cfg, cid, raw)
            if shot.get("error") and not shot.get("kind"):
                return h._json(shot)
            d = practice.check_dictation(c, (q.get("id") or [""])[0], shot, cfg, usage)
            if not d.get("error"):
                _session_note(cid, f"[Диктант проверен: ошибок {len(d.get('errors') or [])}, {d.get('grade_hint', '')}]", "dictation")
                a = extras.award(cid, "dictation", why="написал диктант")
                d["awards"] = [a] if a else []
            return h._json(d)
        if path == "/api/practice/reading/new" and method == "POST":
            d = practice.reading_text(c, cfg, usage, _last_page_text(cid) if jd.get("from_page") else "")
            return h._json(d)
        if path == "/api/practice/reading/result" and method == "POST":
            r = practice.reading_result(cid, str(jd.get("id") or ""), str(jd.get("heard") or ""), float(jd.get("seconds") or 0))
            r["norm"] = practice.reading_norm(c.get("grade"))
            _session_note(cid, f"[Чтение вслух «{r.get('title')}»: {r['wpm']} слов в минуту, прочитано верно {r['accuracy']}%. "
                               f"Вопросы на понимание: {' / '.join(r.get('questions') or [])}]", "reading")
            log(f"[чтение] {c.get('name')}: {r['wpm']} сл/мин, {r['accuracy']}%")
            if r.get("matched", 0) >= 20:
                a = extras.award(cid, "reading", why="почитал вслух")
                r["awards"] = [a] if a else []
            return h._json(r)
        if path == "/api/practice/test/new" and method == "POST":
            d = practice.new_test(c, cfg, usage, str(jd.get("subject") or ""), str(jd.get("topic") or ""),
                                  _last_page_text(cid) if jd.get("from_page") else "")
            _session_note(cid, "[Пробная проверочная «" + d["title"] + "»:]\n" + "\n".join(f"{t['n']}. {t['text']}" for t in d["tasks"]), "test")
            return h._json(d)
        if path == "/api/practice/test/check" and method == "POST":
            shot = api_shot(cfg, cid, raw)
            if shot.get("error") and not shot.get("kind"):
                return h._json(shot)
            d = practice.check_test(c, (q.get("id") or [""])[0], shot, cfg, usage)
            if not d.get("error"):
                _session_note(cid, f"[Проверочная проверена: {d.get('score', '')}, оценка {d.get('mark', '')}]", "test")
                a = extras.award(cid, "test", why="пробная проверочная")
                d["awards"] = [a] if a else []
            return h._json(d)
        if path == "/api/practice/narrate/new" and method == "POST":
            if len(raw) < 1000:
                return h._json({"error": "пустой снимок"})
            jpeg, _, _, _ = save_and_crop(cfg, cid, raw, "_par")
            d = extras.narrate_new(c, jpeg, cfg, usage, _last_page_text(cid))
            if d.get("text"):
                _session_note(cid, f"[Читаю вслух параграф «{d.get('title') or ''}»:]\n{d['text'][:2500]}", "narrate")
            log(f"[параграф] {c.get('name')}: «{d.get('title')}», {len(d.get('sentences') or [])} предложений")
            return h._json(d)
        if path == "/api/practice/narrate/check" and method == "POST":
            d = extras.narrate_check(c, str(jd.get("id") or ""), [str(x or "") for x in jd.get("answers") or []],
                                     str(jd.get("retell") or ""), cfg, usage)
            if not d.get("error"):
                _session_note(cid, f"[Параграф: ответы {d.get('score')}, пересказ — {d.get('retell')}. Пропустил: "
                                   f"{'; '.join(d.get('missed') or []) or '—'}]", "narrate")
                log(f"[параграф] {c.get('name')}: {d.get('score')}, пересказ {d.get('retell')}")
            return h._json(d)
        # ---- учим стих наизусть (07.12.2026)
        if path == "/api/practice/poem/list":
            return h._json({"poems": poems.listing(cid), "stages": poems.STAGES, "pass": poems.PASS})
        if path == "/api/practice/poem/get":
            pid = (q.get("id") or [""])[0]
            p = poems.get(cid, pid)
            if p:
                poems.touch(cid, pid)
            return h._json(p or {"error": "нет такого стиха"})
        if path == "/api/practice/poem/add" and method == "POST":
            d = poems.add(cid, str(jd.get("title") or ""), str(jd.get("text") or ""), str(jd.get("author") or ""))
            if not d.get("error"):
                log(f"[стих] {c.get('name')}: добавлен «{d['title']}», строк {len(d['lines'])}")
            return h._json(d)
        if path == "/api/practice/poem/new" and method == "POST":         # снимок страницы со стихом
            if len(raw) < 1000:
                return h._json({"error": "пустой снимок"})
            jpeg, _, _, _ = save_and_crop(cfg, cid, raw, "_poem")
            d = poems.from_photo(c, jpeg, cfg, usage)
            if not d.get("error"):
                log(f"[стих] {c.get('name')}: со снимка «{d['title']}», строк {len(d['lines'])}")
                _session_note(cid, f"[Учим стих «{d['title']}»:]\n" + "\n".join(d["lines"]), "poem")
            return h._json(d)
        if path == "/api/practice/poem/result" and method == "POST":
            p = poems.get(cid, str(jd.get("id") or ""))
            st = int(jd.get("stage") or 0)
            r = poems.result(cid, str(jd.get("id") or ""), st, int(jd.get("percent") or 0),
                             [str(x) for x in jd.get("missed") or []], int(jd.get("hinted") or 0))
            if p and not r.get("error"):
                _session_note(cid, f"[Стих «{p['title']}», шаг «{poems.STAGES[st]}»: {jd.get('percent')}% слов"
                                   + (f", забыл: {', '.join(map(str, (jd.get('missed') or [])[:8]))}" if jd.get("missed") else "")
                                   + (f", подсказок {jd.get('hinted')}" if jd.get("hinted") else "") + "]", "poem")
                log(f"[стих] {c.get('name')}: «{p['title']}» шаг {st + 1} — {jd.get('percent')}%"
                    + (" — выучил!" if r.get("learned") else ""))
                if r.get("learned"):
                    a = extras.award(cid, "reading", why=f"выучил стих «{p['title']}»")
                    r["awards"] = [a] if a else []
            return h._json(r)
        if path == "/api/practice/poem/delete" and method == "POST":
            poems.delete(cid, str(jd.get("id") or ""))
            return h._json({"ok": True})
        if path == "/api/practice/mistakes":
            return h._json({"mistakes": practice.mistakes(cid)[:30]})
    except tutor.AIError as e:
        return h._json({"error": f"ИИ не ответил: {e}"})
    except (ValueError, KeyError) as e:
        log("[режимы]", path, e)
        return h._json({"error": "ИИ ответил не в том виде — попробуйте ещё раз"})
    return h._json({"error": "нет такого адреса"}, 404)


def _live_transcript(child: str, you: str, him: str):
    with LOCK:
        s = load_session(child)
        if you:
            s["messages"].append({"role": "user", "content": "[сказал голосом] " + you, "kind": "live", "t": time.time()})
        if him:
            s["messages"].append({"role": "assistant", "content": json.dumps({"say": him, "show": ""}, ensure_ascii=False),
                                  "say": him, "show": "", "kind": "live", "t": time.time()})
        save_session(child, s)


def _today_text(child: str) -> str:
    """Что было на занятии сегодня — для вечерней викторины."""
    s = load_session(child)
    out = []
    for m in s.get("messages") or []:
        t = str(m.get("content") or "")
        if t and not t.startswith("[Начался живой") and m.get("kind") != "live_sys":
            out.append(("Ребёнок: " if m.get("role") == "user" and m.get("kind") in (None, "", "live") else "") + t[:600])
    return "\n".join(out)[-8000:]


LIVE_API = {"log": lambda *a: log(*a), "note": lambda c, t, k: _session_note(c, t, k), "transcript": _live_transcript,
            "new_task": lambda c: api_new_task(c), "data": DATA, "today": _today_text, "cfg": lambda: load_cfg(),
            "poem_text": lambda c: poems.current_text(c)}


def english_api(h: "Handler", cfg: dict, method: str, path: str, q: dict):
    raw = h._body() if method == "POST" else b""
    jd = json.loads(raw or b"{}") if raw else {}
    cid = str(jd.get("child") or (q.get("child") or [""])[0])
    c = child_by_id(cfg, cid)
    if not c:
        return h._json({"error": "Сначала выберите, кто занимается."}, 400)
    p = path[len("/api/english/"):]
    award = None
    if p == "home":
        return h._json(english.home(c))
    if p == "lesson":
        n = int((q.get("unit") or [0])[0] or english.current_unit(english._st(cid)))
        return h._json(english.lesson(c, n, tutor.Usage(DATA / "usage.json", cfg)))
    if p == "answer" and method == "POST":
        return h._json(english.mark(cid, str(jd.get("en") or ""), bool(jd.get("ok")), str(jd.get("kind") or "")))
    if p == "time" and method == "POST":
        return h._json({"today_min": english.add_time(cid, float(jd.get("sec") or 0))})
    if p == "lesson_done" and method == "POST":
        r = english.lesson_done(c, int(jd.get("unit") or 1), float(jd.get("score") or 0))
        award = extras.award(cid, "english_lesson", why=f"урок английского «{english.BY_N[int(jd.get('unit') or 1)]['en']}»")
        _session_note(cid, f"[Английский: урок {jd.get('unit')} пройден, {round(float(jd.get('score') or 0) * 100)}% верно]", "english")
        log(f"[английский] {c.get('name')}: урок {jd.get('unit')}, {round(float(jd.get('score') or 0) * 100)}%")
        return h._json(dict(r, awards=[award] if award else []))
    if p == "review":
        return h._json({"items": english.review_set(c)})
    if p == "test":
        return h._json({"items": english.test_set(c)})
    if p == "placement":
        return h._json({"items": english.placement_set()})
    if p == "placement_done" and method == "POST":
        r = english.placement_done(c, {str(k): int(v) for k, v in (jd.get("per_unit") or {}).items()})
        log(f"[английский] {c.get('name')}: проверка уровня — знает уроков {len(r['known'])}, начинаем с {r['start']}")
        return h._json(r)
    if p == "test_done" and method == "POST":
        kind = str(jd.get("kind") or "test")
        r = english.test_done(c, int(jd.get("ok") or 0), int(jd.get("total") or 0), jd.get("wrong") or [], kind)
        if kind == "test":
            award = extras.award(cid, "english_test", why="тест по английскому")
            _session_note(cid, f"[Английский: тест {r['ok']} из {r['total']}]", "english")
        elif kind == "review" and int(jd.get("total") or 0) >= 4:
            award = extras.award(cid, "english_review")
        elif kind == "talk":
            award = extras.award(cid, "english_talk")
        return h._json(dict(r, awards=[award] if award else []))
    if p == "words":
        return h._json({"items": english.words_list(c)})
    return h._json({"error": "нет такого адреса"}, 404)


def plan_api(h: "Handler", cfg: dict, method: str, path: str, q: dict):
    raw = h._body() if method == "POST" else b""
    jd = json.loads(raw or b"{}") if raw and h.headers.get("Content-Type", "").startswith("application/json") else {}
    cid = str(jd.get("child") or (q.get("child") or [""])[0])
    c = child_by_id(cfg, cid)
    if not c:
        return h._json({"error": "Сначала выберите, кто занимается."}, 400)
    if path == "/api/plan":
        return h._json(extras.plan(cid))
    if path == "/api/plan/shot" and method == "POST":
        usage = tutor.Usage(DATA / "usage.json", cfg)
        if usage.over_limit():
            return h._json({"error": "На сегодня лимит на ИИ закончился — дела можно добавить вручную."})
        if len(raw) < 1000:
            return h._json({"error": "пустой снимок"})
        jpeg, _, _, _ = save_and_crop(cfg, cid, raw, "_plan")
        try:
            d = extras.plan_from_shot(c, jpeg, cfg, usage)
        except Exception as e:  # noqa: BLE001
            log("[план] ошибка:", e)
            return h._json({"error": f"Не получилось прочитать дневник: {str(e)[:120]}"})
        log(f"[план] {c.get('name')}: из дневника {d['found']} дел на {d.get('for') or '?'}")
        return h._json(d)
    if path == "/api/plan/add" and method == "POST":
        return h._json(extras.plan_add(cid, [{"subject": jd.get("subject"), "task": jd.get("task")}]))
    if path == "/api/plan/toggle" and method == "POST":
        d, awards = extras.plan_toggle(cid, str(jd.get("id") or ""), bool(jd.get("done")))
        return h._json(dict(d, awards=awards))
    if path == "/api/plan/delete" and method == "POST":
        return h._json(extras.plan_delete(cid, str(jd.get("id") or "")))
    if path == "/api/plan/start" and method == "POST":
        it = next((i for i in extras.plan(cid)["items"] if i["id"] == str(jd.get("id") or "")), None)
        if it:
            api_new_task(cid)
            _session_note(cid, f"[Ребёнок начал дело из плана на вечер: {it['subject']} — {it['task']}]", "plan")
        return h._json({"ok": bool(it)})
    return h._json({"error": "нет такого адреса"}, 404)


# ---------------------------------------------------------------- настройки родителя (вкладка «Дети» в окне Джарвиса)


def day_stats(child: str, day: str) -> dict:
    s = jload(session_path(child, day), None)
    if not s:
        return {}
    ts = [m.get("t") for m in s.get("messages", []) if m.get("t")]
    minutes = 0
    if ts:                     # время занятия — сумма промежутков между действиями, паузы больше 10 минут не считаем
        ts.sort()
        minutes = round(sum(min(b - a, 600) for a, b in zip(ts, ts[1:])) / 60 + 1)
    asks = sum(1 for m in s.get("messages", []) if m.get("role") == "user" and m.get("kind") in ("text", ""))
    return {"date": day, "minutes": minutes, "shots": s.get("shots", 0), "checks": s.get("checks", 0),
            "hints": s.get("hints", 0), "questions": asks, "messages": len(s.get("messages", []))}


def admin(h: "Handler", method: str, path: str, q: dict):
    cfg = load_cfg()
    body = h._body() if method == "POST" else b""
    jd = {}
    if body and (h.headers.get("Content-Type", "").startswith("application/json")):
        jd = json.loads(body or b"{}")
    usage = tutor.Usage(DATA / "usage.json", cfg)
    if path == "/api/admin/overview":
        devs = [{"id": k[:6], "name": v.get("name"), "ip": v.get("ip"), "t": v.get("t")} for k, v in tokens().items()]
        ver, apk = latest_apk()
        return h._json({"version": VERSION, "code": PAIR["code"], "devices": devs, "key": tutor.key_source(),
                        "ips": local_ips(), "port": cfg.get("port"), "rub_today": round(usage.today(), 2),
                        "children": cfg.get("children") or [], "books": books.list_books(),
                        "settings": {"day_rub": (cfg.get("limits") or {}).get("day_rub", 0),
                                     "allow_final_answer": bool(cfg.get("allow_final_answer")),
                                     "read": (cfg.get("models") or {}).get("read"),
                                     "tutor": (cfg.get("models") or {}).get("tutor"),
                                     "read_fallback": (cfg.get("models") or {}).get("read_fallback"),
                                     "voice": cfg.get("voice", "silero"), "speaker": cfg.get("speaker") or "",
                                     "page_find": bool(cfg.get("page_find", True))},
                        "voice_status": voice.status(), "speakers": voice.speakers(),
                        "default_speaker": voice.default_speaker(),
                        "live": dict(live.settings(cfg), **{"ready": live.public_state(cfg)}), "live_voices": live.VOICES,
                        "live_now": live.status(),
                        "apk": apk.name if apk else ""})
    if path == "/api/admin/settings" and method == "POST":
        with LOCK:
            cfg = load_cfg()
            if "day_rub" in jd:
                cfg.setdefault("limits", {})["day_rub"] = max(0, float(jd["day_rub"] or 0))
            if "allow_final_answer" in jd:
                cfg["allow_final_answer"] = bool(jd["allow_final_answer"])
            if jd.get("voice") in ("silero", "android"):
                cfg["voice"] = jd["voice"]
            if "speaker" in jd:
                cfg["speaker"] = str(jd.get("speaker") or "")[:20]
            if "page_find" in jd:
                cfg["page_find"] = bool(jd["page_find"])
            for k in ("read", "tutor", "read_fallback"):
                if jd.get(k) is not None:
                    cfg.setdefault("models", {})[k] = str(jd[k])[:60]
            if isinstance(jd.get("live"), dict):
                lv = cfg.setdefault("live", {})
                for k, v in jd["live"].items():
                    if k in ("on", "auto", "affective", "proactive"):
                        lv[k] = bool(v)
                    elif k in ("video_every", "idle_min", "nudge_min", "price_in", "price_out", "english_min", "silence_ms", "quiet_min"):
                        lv[k] = max(0.0, min(600.0, float(v or 0)))
                    elif k == "voice" and v in live.VOICES:
                        lv[k] = v
                    elif k == "model":
                        lv[k] = str(v or "")[:60]
            save_cfg(cfg)
        log("[настройки] изменены из окна Джарвиса")
        return h._json({"ok": True})
    if path == "/api/admin/child" and method == "POST":
        name = str(jd.get("name") or "").strip()[:40]
        if not name:
            return h._json({"error": "нужно имя"}, 400)
        with LOCK:
            cfg = load_cfg()
            kids = cfg.setdefault("children", [])
            c = child_by_id(cfg, jd.get("id")) if jd.get("id") else None
            if not c:
                c = {"id": str(int(time.time()))}
                kids.append(c)
            c.update(name=name, grade=str(jd.get("grade") or "").strip()[:4], books=str(jd.get("books") or "").strip()[:300],
                     notes=str(jd.get("notes") or "").strip()[:1500])
            if "self_check" in jd:
                c["self_check"] = bool(jd["self_check"])
            save_cfg(cfg)
        return h._json({"ok": True, "child": c})
    if path == "/api/admin/child_delete" and method == "POST":
        with LOCK:
            cfg = load_cfg()
            cfg["children"] = [c for c in cfg.get("children") or [] if str(c.get("id")) != str(jd.get("id"))]
            save_cfg(cfg)
        return h._json({"ok": True})
    if path == "/api/admin/newcode" and method == "POST":
        PAIR["code"] = f"{random.randint(0, 9999):04d}"
        (DATA / "код для планшета.txt").write_text(PAIR["code"], encoding="utf-8")
        return h._json({"code": PAIR["code"]})
    if path == "/api/admin/device_delete" and method == "POST":
        with LOCK:
            t = {k: v for k, v in tokens().items() if not k.startswith(str(jd.get("id") or "-"))}
            jsave(DATA / "devices.json", t)
        return h._json({"ok": True})
    if path == "/api/admin/stats":
        days = max(1, min(90, int((q.get("days") or ["14"])[0])))
        u = jload(DATA / "usage.json", {})
        dates = [time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400)) for i in range(days)][::-1]
        out = {}
        for c in cfg.get("children") or []:
            cid = str(c["id"])
            rows = []
            for d in dates:
                st = day_stats(cid, d) or {"date": d, "minutes": 0, "shots": 0, "checks": 0, "hints": 0, "questions": 0}
                st["rub"] = round(((u.get(d) or {}).get("by_child") or {}).get(cid, 0), 2)
                rows.append(st)
            out[cid] = rows
        total = [{"date": d, "rub": round((u.get(d) or {}).get("rub", 0), 2)} for d in dates]
        return h._json({"children": out, "total": total})
    if path == "/api/admin/sessions":
        cid = (q.get("child") or [""])[0]
        d = session_path(cid).parent
        dates = sorted((p.stem for p in d.glob("*.json")), reverse=True) if d.exists() else []
        return h._json({"dates": dates[:120]})
    if path == "/api/admin/session":
        cid, day = (q.get("child") or [""])[0], (q.get("date") or [""])[0]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            return h._json({"error": "дата"}, 400)
        s = jload(session_path(cid, day), {"messages": []})
        rep = jload(DATA / "reports" / f"{day}_{cid}.json", {})
        return h._json({"messages": s.get("messages", []), "stats": day_stats(cid, day), "report": rep.get("text", "")})
    if path == "/api/admin/shot":
        f = (q.get("file") or [""])[0]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}/[\w-]+\.jpg", f):
            return h._json({"error": "файл"}, 400)
        p = DATA / "shots" / f
        if not p.is_file():
            return h._json({"error": "нет снимка"}, 404)
        return h._send(200, p.read_bytes(), "image/jpeg")
    if path == "/api/admin/report" and method == "POST":
        return h._json(api_report(cfg, str(jd.get("child", ""))))
    if path == "/api/admin/book" and method == "POST":
        cid = (q.get("child") or [""])[0]
        if not child_by_id(cfg, cid):
            return h._json({"error": "выберите ребёнка"}, 400)
        try:
            m = books.add_book(cid, (q.get("subject") or [""])[0], (q.get("title") or [""])[0], body)
        except ValueError as e:
            return h._json({"error": str(e)}, 400)
        log(f"[учебник] добавлен: {m['title']} ({m['subject']}) для {cid}, {len(body) // 1024} КБ")
        return h._json({"ok": True, "book": m})
    if path == "/api/admin/books":
        return h._json({"books": books.list_books()})
    if path == "/api/admin/book_delete" and method == "POST":
        return h._json({"ok": books.delete_book(str(jd.get("id") or ""))})
    if path == "/api/admin/practice":
        cid = (q.get("child") or [""])[0]
        c = child_by_id(cfg, cid) or {}
        d = practice.summary(cid)
        d["norm"] = practice.reading_norm(c.get("grade"))
        d["points"] = extras.points_summary(cid)
        d["kinds"] = extras.kinds_summary(cid)
        d["narrations"] = extras.narrations(cid)
        d["plan"] = extras.plan(cid)
        d["english"] = english.summary(c) if c.get("id") else None
        return h._json(d)
    if path == "/api/admin/gift" and method == "POST":
        cid = str(jd.get("child") or "")
        if not child_by_id(cfg, cid):
            return h._json({"error": "нет ребёнка"}, 400)
        pts = max(1, min(500, int(jd.get("pts") or 10)))
        a = extras.award(cid, "gift", pts=pts, why=str(jd.get("why") or "подарок от папы"))
        log(f"[пояса] подарок {pts} очков для {cid}")
        return h._json({"ok": True, "award": a})
    if path == "/api/admin/live":
        f = extras.live_latest()
        if not f:
            return h._send(204, b"", "text/plain")
        t, j, cid, dev = f
        c = child_by_id(cfg, cid) or {}
        from urllib.parse import quote
        return h._send(200, j, "image/jpeg", {"X-Age": str(round(time.time() - t, 1)), "X-Child": quote(c.get("name") or ""),
                                              "X-Device": quote(dev or ""), "Access-Control-Expose-Headers": "X-Age, X-Child, X-Device"})
    if path == "/api/admin/log":
        try:
            lines = (DATA / "study.log").read_text(encoding="utf-8").splitlines()[-80:]
        except OSError:
            lines = []
        return h._json({"lines": lines})
    return h._json({"error": "нет такого адреса"}, 404)


# ---------------------------------------------------------------- поиск в сети (UDP)


def discovery(port: int, http_port: int):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", port))
    except OSError as e:
        log("[поиск] UDP-порт занят:", e)
        return
    name = socket.gethostname()
    while True:
        try:
            data, addr = s.recvfrom(256)
            if data.strip() == b"JARVIS_STUDY?":
                s.sendto(f"JARVIS_STUDY {http_port} {name}".encode("utf-8"), addr)
        except OSError:
            time.sleep(1)


def local_ips() -> list[str]:
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.0.1", 9))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def _respawn():
    """Запустить новую копию Учёбы (без окна) — она сама закроет эту и займёт порт."""
    import subprocess
    venv = HERE.parent / ".venv" / "Scripts"
    exe = venv / "pythonw.exe" if (venv / "pythonw.exe").exists() else Path(sys.executable)
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0) | \
        getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        p = subprocess.Popen([str(exe), str(HERE / "study_server.py")], cwd=str(HERE), env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags)
    except OSError:                                    # BREAKAWAY не разрешён — без него
        flags &= ~getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
        p = subprocess.Popen([str(exe), str(HERE / "study_server.py")], cwd=str(HERE), env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags)
    log(f"[обновление] новая копия: процесс {p.pid} ({exe.name})")


def _takeover(port: int):
    """Если порт держит другая (старая) Учёба — закрываем её."""
    import subprocess
    if os.name != "nt":
        return
    try:
        raw = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout or b""
        try:
            out = raw.decode("oem", "replace")
        except LookupError:
            out = raw.decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        log("[запуск] netstat:", e)
        return
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3].upper() in ("LISTENING", "ПРОСЛУШИВАНИЕ"):
            if parts[4].isdigit() and int(parts[4]) != os.getpid():
                pids.add(parts[4])
    for pid in pids:
        try:
            subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            log(f"[запуск] закрыл старую копию Учёбы (процесс {pid})")
        except Exception as e:  # noqa: BLE001
            log("[запуск] taskkill:", e)
    if pids:
        time.sleep(1.5)


class StudyHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"          # в Windows повторное использование пускает две копии на один порт
    daemon_threads = True

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _watch_code():
    """Обновили код Учёбы — запускаем новую копию (она закроет эту)."""
    files = [HERE / n for n in ("study_server.py", "tutor.py", "practice.py", "books.py", "pagefind.py", "voice.py", "extras.py", "live.py", "wsmini.py", "voskget.py", "english.py")]
    seen = {f: f.stat().st_mtime for f in files if f.exists()}
    while True:
        time.sleep(15)
        for f in files:
            try:
                if f.exists() and f.stat().st_mtime != seen.get(f):
                    log("[обновление] код Учёбы изменился — перезапускаюсь")
                    time.sleep(2)
                    try:
                        _respawn()
                    except Exception as e:  # noqa: BLE001
                        log("[обновление] не перезапустилась:", e)
                    time.sleep(1)
                    os._exit(0)
            except OSError:
                pass


def main():
    os.chdir(HERE)
    DATA.mkdir(parents=True, exist_ok=True)
    APK.mkdir(parents=True, exist_ok=True)
    cfg = load_cfg()
    if not CFG_FILE.exists():
        save_cfg(cfg)
    port = int(os.getenv("STUDY_PORT") or cfg.get("port", 8790))
    srv = None
    for attempt in range(6):                      # после перезапуска старая копия освобождает порт не сразу
        _takeover(port)
        try:
            srv = StudyHTTPServer(("0.0.0.0", port), Handler)
            break
        except OSError:
            time.sleep(1.5)
    if srv is None:
        print(f"Учёба уже запущена (порт {port} занят). Её настройки — во вкладке «Дети» в окне Джарвиса.")
        return
    threading.Thread(target=discovery, args=(int(cfg.get("discovery_port", 8791)), port), daemon=True).start()
    (DATA / "код для планшета.txt").write_text(PAIR["code"], encoding="utf-8")
    print("=" * 60)
    print("  ДЖАРВИС · УЧЁБА — репетитор для планшета, версия", VERSION)
    print("  Адрес в сети:", ", ".join(f"{ip}:{port}" for ip in local_ips()) or f"порт {port}")
    print("  КОД ДЛЯ ПЛАНШЕТА:", PAIR["code"], "  (нужен один раз при первом подключении)")
    print("  ИИ:", tutor.key_source(), "| лимит в день:", (cfg.get("limits") or {}).get("day_rub"), "₽")
    print("  Окно не закрывайте, пока дети занимаются.")
    print("=" * 60, flush=True)
    log(f"[старт] порт {port}, код {PAIR['code']}")
    threading.Thread(target=_watch_code, daemon=True).start()
    if load_cfg().get("voice", "silero") == "silero":
        voice.start()
    voskget.fetch(log)                  # модель распознавания для планшета — заранее
    voiceid.start()                     # узнавание голоса детей: библиотеки и модель ставятся сами, один раз
    threading.Thread(target=books.resume_all, daemon=True).start()   # дочитать сканы учебников после перезапуска
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 — запуск без окна: причину падения пишем в журнал
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            with open(DATA / "study.log", "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "[ПАДЕНИЕ]\n" + traceback.format_exc() + "\n")
        except Exception:  # noqa: BLE001
            pass
        raise
