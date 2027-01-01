"""Связь Джарвиса с приложением на телефоне — через посредника на вашем сервере (jarvis.example.com).

Джарвис сам держит исходящее соединение с посредником (WebSocket), поэтому на домашнем роутере ничего открывать
не нужно. Телефон шлёт команды посреднику по HTTPS, тот передаёт их сюда, ответ уходит обратно.

Настройки:  config.json → "remote": {"url": "https://jarvis.example.com", "notify": true}
            keys.env    → RELAY_SECRET=<секрет, который выдал установщик посредника>
"""
from __future__ import annotations

import safe_io
import base64
import datetime as dt
import itertools
import json
import re
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = "1.0"

S: dict = {"api": None, "ws": None, "online": False, "error": "", "since": 0.0, "pending": {}, "last_paired": "",
           "send_lock": threading.Lock(), "started": False}
_ids = itertools.count(1)


def _cfg() -> dict:
    return (S["api"]["config"].get("remote") or {}) if S["api"] else {}


def _secret() -> str:
    try:
        from dotenv import dotenv_values
        return (dotenv_values(ROOT / "keys.env").get("RELAY_SECRET") or os.getenv("RELAY_SECRET") or "").strip()
    except Exception:  # noqa: BLE001
        return os.getenv("RELAY_SECRET", "").strip()


def url() -> str:
    return str(_cfg().get("url") or "").rstrip("/")


def configured() -> bool:
    return bool(url() and _secret())


def status() -> dict:
    return {"configured": configured(), "online": S["online"], "url": url(), "error": S["error"],
            "since": S["since"], "last_paired": S["last_paired"]}


# ------------------------------------------------------------------ соединение
def _send(obj: dict):
    ws = S["ws"]
    if ws is None:
        raise ConnectionError("нет связи с сервером")
    with S["send_lock"]:
        ws.send(json.dumps(obj, ensure_ascii=False, default=str))


def relay_op(op: str, timeout: float = 15, **kw) -> dict:
    """Запрос к самому посреднику (код привязки, список устройств, уведомление)."""
    rid = f"j{next(_ids)}"
    ev = threading.Event()
    S["pending"][rid] = {"ev": ev, "res": None}
    try:
        _send({"id": rid, "op": op, **kw})
        if not ev.wait(timeout):
            raise TimeoutError("сервер не ответил")
        return S["pending"][rid]["res"] or {}
    finally:
        S["pending"].pop(rid, None)


_SAY_KIND: dict[str, str] = {}


def say_kind(text: str, kind: str):
    """Фраза, которую Джарвис сейчас скажет сам, уйдёт на телефон с этой меткой: «agent:12» откроет тред 12."""
    if len(_SAY_KIND) > 50:
        _SAY_KIND.clear()
    _SAY_KIND[text] = kind


def notify(text: str, title: str = "Джарвис", kind: str = "say"):
    kind = _SAY_KIND.pop(text, kind)
    if not S["online"] or not _cfg().get("notify", True) or not text:
        return
    try:
        _send({"id": f"j{next(_ids)}", "op": "notify", "title": title, "body": text, "kind": kind})
    except Exception:  # noqa: BLE001
        pass


def _loop():
    from websockets.sync.client import connect
    delay = 3
    while True:
        if not configured():
            S.update(online=False, error="не настроено")
            time.sleep(30)
            continue
        target = url().replace("https://", "wss://").replace("http://", "ws://") + "/jarvis"
        try:
            kw = {}
            try:
                import websockets
                if int(str(websockets.__version__).split(".")[0]) >= 15:
                    kw["proxy"] = None    # прокси VPN из Windows подменял сертификат: «Hostname mismatch» (05.12.2026)
            except Exception:  # noqa: BLE001
                pass
            if S["error"]:                    # напрямую не вышло — через SSH, если он настроен (ssh_tunnel.py)
                import ssh_tunnel
                sock = ssh_tunnel.relay_socket()
                if sock is not None:
                    kw["sock"] = sock
            with connect(target, additional_headers={"Authorization": f"Bearer {_secret()}"},
                         open_timeout=15, ping_interval=25, ping_timeout=20, max_size=None, **kw) as ws:
                S.update(ws=ws, online=True, error="", since=time.time())
                delay = 3
                print(f"[телефон] связь с сервером {url()} есть — приложение может подключаться")
                threading.Thread(target=lambda: relay_op("hello", name=os.environ.get("COMPUTERNAME", ""),
                                                         version=VERSION), daemon=True).start()
                for raw in ws:
                    msg = json.loads(raw)
                    if "method" in msg:
                        threading.Thread(target=_handle, args=(msg,), daemon=True).start()
                    elif msg.get("event") == "paired":
                        S["last_paired"] = msg.get("name") or "телефон"
                        print(f"[телефон] привязано устройство: {S['last_paired']}")
                    elif msg.get("id") in S["pending"]:
                        p = S["pending"][msg["id"]]
                        p["res"] = msg
                        p["ev"].set()
        except Exception as e:  # noqa: BLE001
            err = str(e)
            if "4401" in err or "401" in err:
                err = "сервер не принял секрет (RELAY_SECRET в keys.env)"
            if S["online"] or S["error"] != err:
                print(f"[телефон] нет связи с сервером: {err}", file=sys.stderr)
            S.update(error=err[:200])
        S.update(ws=None, online=False)
        time.sleep(delay)
        delay = min(delay * 2, 15)        # j64: было до 60 с — телефон всё это время видел «Джарвис не в сети»


def start(api: dict):
    """api — то, что даёт server.py: config, handle_text, synthesize, dashboard, run_action, plugins, brain, core."""
    if S["started"]:
        return
    S.update(api=api, started=True)
    core = api.get("core")
    if core is not None:                     # то, что Джарвис говорит сам (напоминания, звонки, поручения) — на телефон
        core.events.listeners.append(lambda text: notify(text))
    threading.Thread(target=_boot, daemon=True, name="remote_link").start()


def _boot():
    """Нужен компонент websockets; при запуске «в фоне» start.bat не работает — доставим его сами."""
    try:
        import websockets  # noqa: F401
    except ImportError:
        print("[телефон] устанавливаю компонент websockets…")
        py = Path(sys.executable)
        if py.name.lower() == "pythonw.exe":
            py = py.with_name("python.exe")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        r = subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", "websockets>=12"],
                           capture_output=True, text=True, creationflags=flags)
        try:
            import importlib
            importlib.invalidate_caches()
            import websockets  # noqa: F401,F811
        except ImportError:
            S["error"] = "не установился компонент websockets — запустите start.bat"
            print(f"[телефон] {S['error']}: {r.stderr[-300:]}", file=sys.stderr)
            return
    if not configured():
        print("[телефон] связь с телефоном не настроена — запустите «Подключить телефон.bat»")
    _loop()


# ------------------------------------------------------------------ обработка запросов с телефона
# j66: телефон при плохой связи повторяет запрос с тем же "_rid" — второй раз не выполняем
# (сообщение в чат не уйдёт дважды), а ждём / возвращаем результат первого.
_DONE: dict = {}            # _rid → {"ev": Event, "out": {...}, "at": время}
_DONE_LOCK = threading.Lock()


def _handle(msg: dict):
    rid, method, params = msg.get("id"), msg.get("method", ""), dict(msg.get("params") or {})
    key = str(params.pop("_rid", "") or "")
    if key:
        key = f"{msg.get('device') or ''}:{key}"
        with _DONE_LOCK:
            now = time.time()
            for k in [k for k, v in _DONE.items() if now - v["at"] > 900]:
                _DONE.pop(k, None)
            old = _DONE.get(key)
            if old is None:
                _DONE[key] = {"ev": threading.Event(), "out": None, "at": now}
        if old is not None:
            print(f"[телефон] повтор {method} — отдаю результат первого запроса")
            old["ev"].wait(600)
            out = dict(old["out"] or {"error": "первый запрос ещё выполняется"})
            out["id"] = rid
            try:
                _send(out)
            except Exception:  # noqa: BLE001
                pass
            return
    fn = METHODS.get(method)
    out: dict
    try:
        if not fn:
            raise ValueError(f"неизвестная команда {method}")
        print(f"[телефон] {msg.get('device') or 'телефон'}: {method}")
        out = {"result": fn(params)}
    except Exception as e:  # noqa: BLE001
        print(f"[телефон] {method}: {e}", file=sys.stderr)
        out = {"error": str(e)[:300] or "ошибка"}
    if key:
        with _DONE_LOCK:
            d = _DONE.get(key)
            if d is not None:
                d["out"] = out if len(json.dumps(out, ensure_ascii=False, default=str)) < 3_000_000 else {"error": "ответ слишком большой — повторите"}
                d["ev"].set()
    try:
        _send({"id": rid, **out})
    except Exception:  # noqa: BLE001
        pass


def m_ping(_p):
    b = S["api"]["brain"]
    return {"name": S["api"]["config"].get("assistant_name", "Джарвис"), "brain": b.state(), "version": VERSION,
            "onec": "onec" in S["api"]["plugins"], "time": time.time()}


def _plain(md: str) -> str:
    """Markdown → читаемый текст (для приложения, которое пока не показывает разметку)."""
    import re as _re
    out = []
    for line in md.splitlines():
        s = line.rstrip()
        if _re.fullmatch(r"\s*\|?\s*:?-{2,}.*", s):
            continue                                           # разделитель таблицы
        s = _re.sub(r"^\s*#{1,6}\s*", "", s)
        s = _re.sub(r"^(\s*)[-*+]\s+", r"\1• ", s)
        if s.strip().startswith("|"):
            s = " · ".join(c.strip() for c in s.strip().strip("|").split("|"))
        s = _re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), s)
        s = _re.sub(r"`([^`]*)`", r"\1", s)
        s = _re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", s)
        out.append(s)
    return "\n".join(out).strip()


def m_upload(p):
    """Кусок файла с телефона (посредник пропускает только небольшие сообщения)."""
    import attachments
    return attachments.put_chunk(str(p.get("id") or ""), str(p.get("name") or "файл"), int(p.get("seq", -1)),
                                 int(p.get("total", 0)), str(p.get("data") or ""))


def m_file_get(p):
    """Кусок файла, который Джарвис отправил на телефон ([[sendfile: …]])."""
    import attachments
    f = attachments.resolve(str(p.get("id") or ""))
    if not f:
        raise ValueError("файл не найден")
    off, size = int(p.get("offset") or 0), min(int(p.get("size") or 400_000), 900_000)
    with open(f, "rb") as fh:
        fh.seek(off)
        data = fh.read(size)
    total = f.stat().st_size
    return {"data": base64.b64encode(data).decode(), "eof": off + len(data) >= total, "size": total}


def _ps(cmd: str, stdin: str | None = None) -> str:
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], input=stdin, capture_output=True, text=True,
                       encoding="utf-8", timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout


def m_clip_get(p):
    """Буфер обмена компьютера → телефон."""
    text = _ps("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw")
    return {"text": (text or "").rstrip("\r\n")[:100_000]}


def m_clip_set(p):
    """Текст с телефона → в буфер обмена компьютера."""
    text = str(p.get("text") or "")[:100_000]
    _ps("[Console]::InputEncoding=[Text.Encoding]::UTF8; $t=[Console]::In.ReadToEnd(); Set-Clipboard -Value $t", text)
    return {"ok": True}


def m_tg_voice(p):
    """Голосовое с телефона → в Telegram от имени пользователя (через подключённый аккаунт на ПК)."""
    import attachments
    f = attachments.resolve(str(p.get("file") or ""))
    who = str(p.get("to") or "").strip()
    if not f or not who:
        raise ValueError("нет файла или получателя")
    plugins = S["api"].get("plugins") or {}
    tg = plugins.get("telegram") if isinstance(plugins, dict) else None
    if tg is None:
        import importlib
        tg = importlib.import_module("plugins.telegram")
    return {"text": tg.send_voice(who, str(f))}


def m_contacts_sync(p):
    """Контакты с телефона (имя + номер) → data/phone_contacts.json — для «позвони…» с компьютера."""
    f = Path(__file__).resolve().parent / "data" / "phone_contacts.json"
    items = [{"n": str(x.get("n", ""))[:80], "p": str(x.get("p", ""))[:20]} for x in (p.get("items") or [])
             if x.get("n") and x.get("p")]
    old = []
    if not p.get("first") and f.exists():
        try:
            old = json.loads(f.read_text(encoding="utf-8")).get("items", [])
        except (OSError, ValueError):
            old = []
    safe_io.write_text(f, json.dumps({"updated": time.time(), "items": old + items}, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "count": len(old) + len(items)}


def _ask_kw(p) -> tuple[str, dict]:
    text = str(p.get("text") or "").strip()[:30000]   # было 4000 — длинную диктовку обрезало
    files = [str(f) for f in (p.get("files") or [])][:10]
    if not text and not files:
        raise ValueError("пустая команда")
    import inspect
    params = inspect.signature(S["api"]["handle_text"]).parameters
    kw = {"source": "телефон"} if "source" in params else {}
    if files and "files" in params:
        kw["files"] = files
    if p.get("phone") and "phone" in params:            # новое приложение: умеет выполнять [[phone: …]]
        kw["phone"] = True
    if p.get("spoken") and "spoken" in params:          # сказано голосом — живая манера ответа
        kw["spoken"] = True
    if p.get("add_to") and "add_to" in params:          # договорил или поправил себя, пока Джарвис готовил ответ (29.12)
        kw["add_to"] = str(p["add_to"]).strip()[:1500]
    if p.get("chat") and "rich" in params:              # чат приложения показывает таблицы; машина и шар — нет (22.12)
        kw["rich"] = True
    return text, kw


def _in_chat(p, run):
    """Вопрос с телефона в его собственный чат (p["chat"]): чат, открытый на компьютере, остаётся прежним."""
    chat = re.sub(r"[^\w-]", "", str(p.get("chat") or ""))[:60]
    f = S["api"].get("in_chat")
    return f(chat, run) if chat and f else run()


def m_ask(p):
    text, kw = _ask_kw(p)
    t0 = time.time()
    r = _in_chat(p, lambda: S["api"]["handle_text"](text, voice=False, **kw))
    return _ask_result(r, t0, bool(p.get("chat")))


def _ask_result(r: dict, t0: float, rich: bool = False) -> dict:
    """rich — спрашивает чат приложения (он называет свой чат): разметку показывает сам, таблицы не портим (22.12).
    Машина, шар и быстрый голос получают простой текст."""
    agent_id = r.get("agent", "")
    if not agent_id:                     # Джарвис сам поручил задачу агенту действием [[agent: …]]
        try:
            import agent
            j = agent.busy()
            if j and j["started"] >= t0 - 1:
                agent_id = j["id"]
        except Exception:  # noqa: BLE001
            pass
    reply = r.get("reply", "")
    if r.get("screen"):
        reply += "\n\n" + (r["screen"] if rich else _plain(r["screen"]))
    return {"reply": reply, "speech": r.get("speech", ""), "screen": r.get("screen", ""), "agent": agent_id,
            "acts": bool(r.get("acts") or agent_id),       # ответ что-то сделал: «заново» сделает это ещё раз
            "extra": [e.get("text", "") for e in r.get("extra") or []], "phone": r.get("phone") or [],
            "actions": [{"action": a.get("action"), "ok": a.get("ok")} for a in r.get("actions") or []]}


# ------------------------------------------------------------------ живой разговор (05.12.2026)
# ask_live — начать ответ (сразу возвращает номер); ask_parts — забирать готовые куски голоса по порядку, пока
# мозг ещё пишет. Телефон играет первый кусок через пару секунд, не дожидаясь всего ответа и всей озвучки.
def m_ask_live(p):
    if "live_start" not in S["api"]:
        raise RuntimeError("обновите Джарвиса на компьютере")
    text, kw = _ask_kw(p)
    sid = re.sub(r"[^\w-]", "", str(p.get("sid") or ""))[:40] or f"p{int(time.time() * 1000)}"
    t0 = time.time()
    ht = S["api"]["handle_text"]
    voice = p.get("voice") is not False            # новое приложение без озвучки: только текст, по мере написания
    before = S["api"]["talks"].get(str(p.get("after_sid") or ""))

    def run():
        if before is not None:                     # «Учесть сейчас»: прежний ответ прерван, ждём, пока он запишется
            with before.cond:
                before.cond.wait_for(lambda: before.done, timeout=20)
        def one():
            r = p["_run"](voice) if callable(p.get("_run")) else ht(text, voice=voice, **kw)
            return {**r, "_t0": t0, "_rich": bool(p.get("chat"))}
        return _in_chat(p, one)
    S["api"]["live_start"](sid, run, **({} if voice else {"text_only": True}))
    return {"sid": sid}


def _wav_24k(audio: bytes) -> bytes:
    """WAV 48 кГц → 24 кГц: вдвое меньше по сети, для речи разницы не слышно."""
    import array
    import io
    import wave
    try:
        with wave.open(io.BytesIO(audio), "rb") as w:
            ch, sw, fr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            if ch != 1 or sw != 2 or fr < 44100:
                return audio
            a = array.array("h")
            a.frombytes(w.readframes(n))
        if sys.byteorder != "little":
            a.byteswap()
        b = array.array("h", ((a[i] + a[i + 1]) >> 1 for i in range(0, len(a) - 1, 2)))
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(fr // 2)
            w.writeframes(b.tobytes())
        return out.getvalue()
    except Exception:  # noqa: BLE001
        return audio


def m_ask_parts(p):
    t = S["api"]["talks"].get(str(p.get("sid") or ""))
    if t is None:
        raise ValueError("ответ не найден — спросите ещё раз")
    after = max(0, int(p.get("after") or 0))
    wait = min(20.0, max(0.0, float(p.get("wait") or 10)))
    if t.text_only:
        text, ver, done = t.wait_text(after, wait)
        return {"parts": [], "text": text, "next": ver, "done": done, "result": _live_result(t) if done else None}
    end = time.time() + wait
    parts, _ = t.wait_parts(after, wait)
    out = []
    strip = S["api"].get("strip_marks") or (lambda x: x)
    for part in parts:                     # по порядку: отдаём только куски, у которых звук уже готов
        job = part.get("job")
        audio, mime = b"", "audio/mpeg"
        if job is not None:
            left = end - time.time()
            if out and left <= 0:
                break
            if not job.wait_first(max(0.5, left)) and not job.done:
                break
            data = job.wait_all(max(1.0, end - time.time() + 8))
            if not job.done:
                break
            audio = data or b""
            mime = S["api"]["voice_mime"](job.who) if audio else ""
            if mime == "audio/wav":
                audio = _wav_24k(audio)
        out.append({"text": strip(part["text"]), "audio": base64.b64encode(audio).decode() if audio else "",
                    "mime": mime})
    n = after + len(out)
    done = t.done and n >= len(t.parts)
    return {"parts": out, "text": t.text_now(), "next": n, "done": done, "result": _live_result(t) if done else None}


def _live_result(t) -> dict:
    r = dict(t.result or {})
    if r.get("error") and not r.get("reply"):
        return {"error": r["error"]}
    return {**_ask_result(r, float(r.get("_t0") or t.created), bool(r.get("_rich"))), "stopped": bool(r.get("stopped"))}


def m_ask_stop(p):
    """Замолчать; с hard — ещё и прекратить отвечать: мозг останавливается, действия не выполняются."""
    t = S["api"]["talks"].get(str(p.get("sid") or ""))
    if t is not None:
        if p.get("hard"):
            t.halt.set()
        t.cancelled = True                 # дальше кусков не готовим; ответ в чате всё равно появится
    return {"ok": True}


def m_live_setup(p):
    f = S["api"].get("live_setup")
    if not f:
        raise RuntimeError("обновите Джарвиса на компьютере")
    return f(str(p.get("client") or ""))


def m_live_log(p):
    f = S["api"].get("live_log")
    if f:
        f(str(p.get("you") or "")[:4000], str(p.get("him") or "")[:6000], str(p.get("client") or ""))
    return {"ok": True}


def m_tts(p):
    text = str(p.get("text") or "").strip()[:3000]
    if not text:
        raise ValueError("пустой текст")
    audio, mime = S["api"]["synthesize"](text)
    if not audio:
        raise RuntimeError("голос не получился")
    return {"audio": base64.b64encode(audio).decode(), "mime": mime or "audio/mpeg"}


def m_dashboard(_p):
    d = S["api"]["dashboard"]()
    return json.loads(json.dumps(d, ensure_ascii=False, default=str))


def m_brain(p):
    b = S["api"]["brain"]
    if p.get("pref"):
        if not b.set_pref(str(p["pref"])):
            raise ValueError("этот ИИ не подключён")
    return b.state()


# ---- 1С
def _onec():
    mod = S["api"]["plugins"].get("onec")
    if not mod:
        raise RuntimeError("1С не подключена к Джарвису")
    return mod


def _with_1c(fn):
    mod = _onec()
    with mod.LOCK:
        D, od, cl, cfg = mod._load(S["api"]["config"])
        return fn(mod, D, od, cl, cfg)


def _num(x):
    try:
        return round(float(x), 3) if x is not None else None
    except (TypeError, ValueError):
        return None


def _rows(rows):
    out = []
    for r in rows or []:
        out.append({"name": r.get("name"), "spec": r.get("spec"), "n": r.get("n"), "first": r.get("first"),
                    "booked": _num(r.get("booked")), "sched": _num(r.get("sched")), "free": _num(r.get("free"))})
    return out


def m_clinic_day(p):
    day = dt.date.fromisoformat(p["date"]) if p.get("date") else dt.date.today()

    def go(mod, D, od, cl, cfg):
        rows = _rows(D.day_load(od, cl, mod.midnight(day)))
        res = {"date": day.isoformat(), "doctors": rows,
               "booked_total": sum(r["n"] or 0 for r in rows), "first_total": sum(r["first"] or 0 for r in rows)}
        if day <= dt.date.today():
            s = mod.midnight(day)
            e = s + dt.timedelta(days=1)
            m = D.metrics(cl, D.load(od, cl, s, e), s, e)
            by = {r.get("name"): r for r in m.get("doctors") or []}
            for r in rows:                               # сколько сдал каждый врач за день
                x = by.pop(r["name"], None)
                r["revenue"] = _num(x.get("total")) if x else None
                r["visits"] = x.get("visits") if x else None
            for name, x in by.items():                   # врачи с оплатами, но без записей в расписании
                if _num(x.get("total")):
                    rows.append({"name": name, "spec": x.get("spec"), "n": 0, "first": x.get("first"),
                                 "booked": None, "sched": None, "free": None,
                                 "revenue": _num(x.get("total")), "visits": x.get("visits")})
            rows.sort(key=lambda r: -(r.get("revenue") or 0))
            res.update(revenue=_num(m.get("revenue")), cash=_num(m.get("cash")), card=_num(m.get("card")),
                       visits=m.get("visits"), first=m.get("first"), noshow=len(m.get("noshow") or []),
                       cancel=len(m.get("cancel") or []), fill=_num(m.get("fill")), avg_check=_num(m.get("avg_check")))
        return res
    return _with_1c(go)


def m_clinic_stats(p):
    def go(mod, D, od, cl, cfg):
        s, e, word = mod.period(str(p.get("period") or "month"))
        return json.loads(mod.stats(D, od, cl, cfg, s, e, word))
    return _with_1c(go)


def m_clinic_debts(_p):
    def go(mod, D, od, cl, cfg):
        r = D.debts(od, cl, mod.midnight(dt.date.today()) + dt.timedelta(days=1), limit=50)
        return {"total": _num(r.get("total")), "more": r.get("more", 0),
                "rows": [{"patient": x.get("patient"), "sum": _num(x.get("sum"))} for x in r.get("rows") or []]}
    return _with_1c(go)


_doctors_cache = {"at": 0.0, "items": []}


def m_doctors(_p):
    if time.time() - _doctors_cache["at"] < 3600 and _doctors_cache["items"]:
        return {"items": _doctors_cache["items"]}

    def go(mod, D, od, cl, cfg):
        names = {}
        for i in range(0, 14):
            for r in D.day_load(od, cl, mod.midnight(dt.date.today() + dt.timedelta(days=i))) or []:
                if r.get("name"):
                    names.setdefault(r["name"], r.get("spec") or "")
        return [{"name": n, "spec": s} for n, s in sorted(names.items())]
    _doctors_cache.update(at=time.time(), items=_with_1c(go))
    return {"items": _doctors_cache["items"]}


def _action(name: str, arg: str) -> str:
    out = S["api"]["run_action"](name, arg)
    if isinstance(out, dict):
        out = out.get("followup") or out.get("text") or json.dumps(out, ensure_ascii=False)
    return str(out or "")


def m_booking(p):
    """Шаги записи — те же, что голосом: free / book / comment / book_confirm / unbook / unbook_confirm."""
    step = str(p.get("step") or "")
    allowed = {"free", "book", "comment", "book_confirm", "unbook", "unbook_confirm"}
    if step not in allowed:
        raise ValueError("неизвестный шаг записи")
    args = [step] + [str(a).replace("|", "/").strip() for a in (p.get("args") or [])]
    mod = S["api"]["plugins"].get("booking")
    if mod is None:
        raise RuntimeError("запись в 1С не подключена к Джарвису")
    pend = getattr(mod, "PENDING", {})
    if step.endswith("_confirm") and pend.get("t"):        # «да» не раньше, чем через паузу после вопроса
        wait = float(getattr(mod, "MIN_CONFIRM_DELAY", 0)) - (time.time() - pend["t"]) + 0.3
        if 0 < wait < 15:
            time.sleep(wait)
    text = _action("booking", " | ".join(args))
    ready = pend.get("kind") if pend.get("stage", "ready") == "ready" and pend.get("kind") else ""
    if step.endswith("_confirm"):
        ready = ""
    return {"text": text or "Готово.", "confirm": f"{ready}_confirm" if ready else ""}


def m_calls(p):
    what = str(p.get("what") or "report")
    if what not in ("report", "missed"):
        raise ValueError("неизвестный запрос по звонкам")
    arg = what + (f" | {p['date']}" if what == "report" and p.get("date") else "")
    return {"text": _action("calls", arg)}


_NOWIN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
REPORT_LIBS = ["requests", "reportlab", "matplotlib"]
_report_py = {"path": ""}


def _report_python() -> str:
    """Python, в котором есть всё для отчётов (requests, reportlab, matplotlib); при нужде доставим."""
    if _report_py["path"]:
        return _report_py["path"]
    venv = Path(sys.executable)
    if venv.name.lower() == "pythonw.exe":
        venv = venv.with_name("python.exe")
    cands = [str(venv)] + [x for x in (shutil.which("python"), shutil.which("py")) if x]
    check = "import " + ", ".join(REPORT_LIBS)
    for c in cands:
        try:
            if subprocess.run([c, "-c", check], capture_output=True, timeout=60, creationflags=_NOWIN).returncode == 0:
                _report_py["path"] = c
                return c
        except Exception:  # noqa: BLE001
            continue
    print("[телефон] ставлю для отчётов: " + ", ".join(REPORT_LIBS))
    r = subprocess.run([str(venv), "-m", "pip", "install", "-q", "--disable-pip-version-check", *REPORT_LIBS],
                       capture_output=True, text=True, timeout=600, creationflags=_NOWIN)
    if subprocess.run([str(venv), "-c", check], capture_output=True, timeout=60, creationflags=_NOWIN).returncode == 0:
        _report_py["path"] = str(venv)
        return str(venv)
    raise RuntimeError("для отчётов не установились библиотеки: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])


def m_report(p):
    kind = str(p.get("kind") or "daily")
    if kind not in ("daily", "weekly", "monthly"):
        raise ValueError("бывают отчёты за день, неделю и месяц")
    mod = _onec()
    d = mod._dir(S["api"]["config"])
    # адрес 1С, который отвечает отсюда (дома — внешний, в клинике — локальный), как у голосовых ответов по 1С
    url = _with_1c(lambda mod_, D, od, cl, cfg: cfg["odata"]["base_url"])
    py = _report_python()
    t0 = time.time()
    code = ("import sys, configparser, runpy\n"
            "_r = configparser.ConfigParser.read\n"
            "def _read(self, *a, **k):\n"
            "    res = _r(self, *a, **k)\n"
            "    if self.has_section('odata'):\n"
            f"        self['odata']['base_url'] = {url!r}\n"
            "    return res\n"
            "configparser.ConfigParser.read = _read\n"
            f"sys.argv = ['report.py', {kind!r}, '--no-send']\n"
            "sys.path.insert(0, '.')\n"
            "runpy.run_path('report.py', run_name='__main__')\n")
    r = subprocess.run([py, "-c", code], cwd=str(d), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=220, creationflags=_NOWIN)
    if r.returncode != 0:
        tail = [x for x in (r.stderr or r.stdout or "").strip().splitlines() if x.strip()][-1:] or ["?"]
        print(f"[телефон] отчёт: {(r.stderr or r.stdout)[-800:]}", file=sys.stderr)
        raise RuntimeError(f"отчёт не сформировался: {tail[0][:200]}")
    pdfs = sorted((d / "reports").glob("*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True)
    if not pdfs or pdfs[0].stat().st_mtime < t0 - 5:
        raise RuntimeError("PDF не найден")
    data = pdfs[0].read_bytes()
    if len(data) > 20 * 1024 * 1024:
        raise RuntimeError("отчёт слишком большой для отправки")
    return {"name": pdfs[0].name, "pdf": base64.b64encode(data).decode()}


def m_agent_status(p):
    import agent
    jid = str(p.get("id") or "")
    if not jid:                                        # без номера — текущая работающая задача (телефон пишет во время ответа)
        cur = agent.busy()
        if not cur:
            return {"status": "idle", "steps": [], "plan": [], "stage": ""}
        jid = cur["id"]
    st = agent.status(jid)
    if not st:
        raise ValueError("такой задачи агента нет (Джарвис перезапускался?)")
    st["steps"] = st["steps"][-12:]
    job = agent.JOBS.get(jid) or {}
    plan = agent._plan_view(job.get("plan"))           # этапы TodoWrite — как в панели «Работа агента»
    st["plan"] = [{"text": x.get("text"), "status": x.get("status")} for x in plan]
    cur_p = next((x for x in plan if x.get("status") == "in_progress"), None)
    done_n = sum(1 for x in plan if x.get("status") == "completed")
    st["stage"] = ((cur_p.get("active") or cur_p.get("text")) if cur_p else "")
    st["stage_no"], st["stage_total"] = done_n + (1 if cur_p else 0), len(plan)
    return st


def m_agent_stop(p):
    import agent
    return {"stopped": agent.stop(str(p.get("id") or "") or None)}


def m_restart(_p):
    fn = S["api"].get("restart")
    if not fn:
        raise RuntimeError("этот Джарвис не умеет перезапускаться сам — обновите server.py")
    return {"text": fn("с телефона")}


def _jsonable(x):
    return json.loads(json.dumps(x, ensure_ascii=False, default=str))


def m_today(p):
    """Вкладка «Сегодня» в приложении: погода, напоминания, заметки, режим сна, VPN, Synology и копии."""
    api = S["api"]
    d = api["dashboard"]()
    out = {"weather": d.get("weather"), "reminders": d.get("reminders") or [], "notes": d.get("notes") or [],
           "sleep": d.get("sleep"), "now": time.time()}
    if "summary" in api:                                  # старый server.py без сводки — просто без VPN/Synology
        sm = api["summary"](1 if p.get("force") else 0)
        out.update({"vpn": sm.get("vpn"), "nas": sm.get("nas"), "err": {k: v for k, v in (sm.get("err") or {}).items()
                    if k in ("vpn", "nas")}, "busy": [k for k in sm.get("busy") or [] if k in ("vpn", "nas")],
                    "at": {k: v for k, v in (sm.get("at") or {}).items() if k in ("vpn", "nas")}})
    return _jsonable(out)


def m_today_do(p):
    """Кнопки вкладки «Сегодня»: заметка, удалить заметку/напоминание, режим сна."""
    api = S["api"]
    a, arg = str(p.get("action") or ""), str(p.get("arg") or "").strip()[:500]
    if a in ("note_add", "note_del", "cancel_reminder"):
        if "control" not in api:
            raise RuntimeError("обновите Джарвиса на компьютере")
        return _jsonable(api["control"](a, arg))
    if a in ("sleep_on", "sleep_off"):
        if "sleep" not in api:
            raise RuntimeError("обновите Джарвиса на компьютере")
        text = api["sleep"]("иду спать" + (f" до {arg}" if arg else "") if a == "sleep_on" else "выключи режим сна")
        return {"ok": True, "text": text or ("Режим сна и так выключен" if a == "sleep_off" else "")}
    raise ValueError("неизвестная кнопка")


def _split_pcm(pcm: bytes, max_sec: float = 25.0) -> list[bytes]:
    """PCM 16 кГц 16 бит → куски до max_sec секунд; границу ищем в самом тихом месте последних 4 с куска."""
    import array
    size, win = int(max_sec * 32000) & ~1, 3200      # 0,1 с = 3200 байт
    if len(pcm) <= size:
        return [pcm]
    out, pos = [], 0
    while len(pcm) - pos > size:
        lo, hi = pos + size - 128000, pos + size
        best, best_e = hi, None
        for a in range(lo, hi - win, win):
            seg = array.array("h", pcm[a:a + win])
            e = sum(abs(x) for x in seg) / max(1, len(seg))
            if best_e is None or e < best_e:
                best, best_e = a + win // 2, e
        best &= ~1
        out.append(pcm[pos:best])
        pos = best
    out.append(pcm[pos:])
    return out


_STT_OFF = {"until": 0.0}


def m_stt(p):
    """Речь с микрофона машины (wav 16 кГц) → текст. Сначала Yandex SpeechKit (точнее), не вышло — Vosk на ПК."""
    import attachments
    f = attachments.resolve(str(p.get("file") or ""))
    if not f:
        raise ValueError("нет файла")
    raw = Path(f).read_bytes()
    pcm = raw[44:] if raw[:4] == b"RIFF" else raw
    text, how = "", ""
    if time.time() > _STT_OFF["until"]:
        try:
            import backup_ai
            import httpx
            s = backup_ai.settings(S["api"]["config"], "yandexgpt")
            if s and s.get("provider") == "yandexgpt" and s.get("key"):
                q = {"lang": "ru-RU", "format": "lpcm", "sampleRateHertz": "16000"}
                folder = backup_ai._folder(s)
                if folder:
                    q["folderId"] = folder
                # короткий режим SpeechKit — до 30 с и 1 МБ за запрос: длинную речь режем на куски по тишине
                parts, bad = [], False
                for seg in _split_pcm(pcm):
                    r = httpx.post("https://stt.api.cloud.yandex.net/speech/v1/stt:recognize", params=q, content=seg,
                                   headers={"Authorization": f"Api-Key {s['key']}"}, timeout=30, trust_env=False)
                    if r.status_code in (401, 403):
                        _STT_OFF["until"] = time.time() + 3600      # нет роли ai.speechkit-stt.user — час не пробуем
                        print(f"[телефон] SpeechKit-распознавание не пускает ({r.status_code}) — нужна роль ai.speechkit-stt.user")
                        bad = True
                        break
                    if r.status_code >= 400:
                        bad = True
                        break
                    parts.append(str(r.json().get("result") or "").strip())
                if not bad:
                    text, how = " ".join(x for x in parts if x).strip(), "speechkit"
        except Exception as e:  # noqa: BLE001
            print(f"[телефон] SpeechKit-распознавание: {e}")
    if not text:
        try:
            import speech_to_text
            text, how = speech_to_text.transcribe(Path(f), "big").strip(), "vosk"
        except Exception as e:  # noqa: BLE001
            print(f"[телефон] Vosk на ПК: {e}")
    try:
        Path(f).unlink()
    except OSError:
        pass
    return {"text": text, "how": how}


def _chats(op):
    def m(p):
        f = S["api"].get("chats")
        if not f:
            raise RuntimeError("обновите Джарвиса на компьютере")
        return f(op, p or {})
    return m



def m_ocr(p):
    """«Обвести» на телефоне: текст выделенной области экрана (Yandex Vision) — с рамками строк."""
    import attachments
    import httpx
    f = attachments.resolve(str(p.get("file") or ""))
    if not f:
        raise ValueError("картинка не найдена")
    s, folder = attachments._yandex(S["api"]["config"])
    if not s:
        raise RuntimeError("распознавание идёт через Яндекс — он не подключён")
    headers = {"Authorization": f"Api-Key {s['key']}", "Content-Type": "application/json"}
    if folder:
        headers["x-folder-id"] = folder
    body = {"mimeType": "PNG" if f.suffix.lower() == ".png" else "JPEG", "languageCodes": ["ru", "en"],
            "model": "page", "content": base64.b64encode(f.read_bytes()).decode()}
    with httpx.Client(trust_env=False, timeout=60) as c:
        r = c.post(attachments.OCR_URL, headers=headers, json=body)
    if r.status_code in (401, 403):
        raise RuntimeError("у ключа Яндекса нет доступа к распознаванию — нужна роль ai.vision.user")
    r.raise_for_status()
    js = r.json()
    ta = (js.get("result") or js).get("textAnnotation") or {}

    def num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0

    lines = []
    for b in ta.get("blocks") or []:
        for ln in b.get("lines") or []:
            v = (ln.get("boundingBox") or {}).get("vertices") or []
            if not v:
                continue
            xs, ys = [num(q.get("x")) for q in v], [num(q.get("y")) for q in v]
            t = ln.get("text") or " ".join(w.get("text", "") for w in ln.get("words") or [])
            lines.append({"t": t, "x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)})
    return {"text": (ta.get("fullText") or "").strip(), "lines": lines,
            "w": num(ta.get("width")), "h": num(ta.get("height"))}


# ------------------------------------------------------------------ встроенный браузер (23.11.2026)
def _br():
    import browser_core
    return browser_core, browser_core.BR


def m_browser_state(_p):
    bc, br = _br()
    out = {"visible": br.visible, "running": br.running, **bc.settings(), "pending": [], "tabs": [], "url": "", "title": ""}
    if br.running:
        st = br.call(br.state(), 10)
        out.update({k: st[k] for k in ("url", "title", "tabs", "active", "pending")})
    import agent
    j = agent.busy()
    out["agent"] = ({"id": j["id"], "browser": bool(j.get("browser")), "steps": j.get("steps", [])[-6:],
                     "engine": j.get("engine"), "task": str(j.get("task", ""))[:200]} if j else None)
    return out


def m_browser_shot(p):
    _, br = _br()
    if not br.running and not p.get("start"):
        return {"running": False}
    return br.call(br.shot(int(p.get("w") or 720), int(p.get("q") or 55)), 30)


def m_browser_input(p):
    _, br = _br()
    for ev in (p.get("events") or [])[:20]:
        if isinstance(ev, dict):
            br.queue_input(ev)
    return {"ok": True}


def m_browser_open(p):
    _, br = _br()
    return {"say": br.call(br.open(str(p.get("url") or ""), bool(p.get("new_tab"))), 60)}


def m_browser_nav(p):
    _, br = _br()
    a = str(p.get("a") or "")
    if a in ("back", "forward", "reload", "stop"):
        br.call(br.simple(a), 30)
    elif a == "tab":
        br.call(br.tab(str(p.get("do") or ""), p.get("i"), str(p.get("url") or "")), 30)
    return {"ok": True}


def m_browser_mobile(p):
    _, br = _br()
    br.call(br.mobile(bool(p.get("on")), int(p.get("w") or 412), int(p.get("h") or 800)), 120)
    return {"ok": True}


def m_browser_task(p):
    task = str(p.get("task") or "").strip()
    if not task:
        raise ValueError("пустое задание")
    import agent
    agent.allow(True, "телефон")
    t0 = time.time()
    say = _action("browser", "task | " + task)
    j = agent.busy()
    return {"say": say, "agent": j["id"] if j and j["started"] >= t0 - 1 else ""}


def m_browser_stop(_p):
    import agent
    return {"stopped": agent.stop()}


def m_browser_answer(p):
    _, br = _br()
    return {"ok": br.answer(str(p.get("id") or ""), bool(p.get("yes")), str(p.get("value") or "")) if br.loop else False}


def m_browser_bookmarks(_p):
    bc, _ = _br()
    return {"items": bc.bookmarks()}


def m_browser_bookmark_add(p):
    bc, _ = _br()
    url = str(p.get("url") or "")
    if not url.startswith("http"):
        raise ValueError("нет адреса")
    items = bc.bookmarks()
    if not any(b["url"] == url for b in items):
        items.append({"title": (str(p.get("title") or "") or url)[:60], "url": url})
        bc.set_bookmarks(items)
    return {"ok": True}


def m_browser_settings(p):
    bc, br = _br()
    if p.get("engine"):
        bc.set_engine(str(p["engine"]))
    return bc.settings()


# ------------------------------------------------------------------ камера (camera_link.py): живое видео в приложении
def m_camera_state(_p):
    import camera_link
    st = camera_link.state()
    return {"installed": camera_link.installed(), "on": bool(st.get("on")),
            "mode": camera_link.mode_ru(st.get("mode", ""))}


def m_camera_shot(p):
    """Текущий кадр камеры (JPEG в base64). start=true — включить камеру (жесты + видео), если выключена."""
    import base64
    import camera_link
    st = camera_link.state()
    if not st.get("on") and p.get("start"):
        _action("camera", str(p.get("mode") or "control_window"))
        for _ in range(40):                      # камера и MediaPipe стартуют 2–8 с
            time.sleep(0.25)
            st = camera_link.state()
            if st.get("on"):
                break
    if not st.get("on"):
        return {"running": False, "installed": camera_link.installed()}
    jpg = b""
    for _ in range(8):
        jpg = camera_link.frame()
        if jpg:
            break
        time.sleep(0.15)
    return {"running": True, "mode": camera_link.mode_ru(st.get("mode", "")),
            "img": base64.b64encode(jpg).decode("ascii") if jpg else ""}


def m_camera_control(p):
    arg = str(p.get("arg") or "").strip()
    if arg not in ("stop", "control", "control_window", "face", "mesh", "hands"):
        raise ValueError("неизвестный режим камеры")
    return {"say": _action("camera", arg)}


def m_camera_snapshot(_p):
    """Снимок в полном качестве (для «Сохранить в галерею»): JPEG в base64 и имя файла."""
    import base64
    import camera_link
    path = camera_link.snapshot()
    return {"name": path.name, "img": base64.b64encode(path.read_bytes()).decode("ascii")}


# ---- дневник приёма (вкладка «Расписание ААА» в приложении): расписание врача, шаблоны 1С, диктовка, запись
def _diary_api(od):
    import onec_diary
    booking = S["api"]["plugins"].get("booking")
    if booking is None:
        raise RuntimeError("запись в 1С не подключена к Джарвису")
    try:
        return onec_diary.Api(od, booking._writer(od)), booking
    except booking.NoWrite:
        raise RuntimeError("нет логина на запись в 1С — «Подключить запись в 1С.bat»") from None


DIARY_DOCTOR = ""                    # врач по умолчанию (config.json → remote.diary_doctor)


def _norm(n: str) -> str:
    return re.sub(r"[\s.]+", "", (n or "").lower().replace("ё", "е"))


def _my_doctor(booking, cl, who: str = ""):
    """Врач для расписания: ключ из приложения, точное имя («Иванов И.И.») или врач по умолчанию"""
    who = (who or "").strip() or DIARY_DOCTOR
    staff = getattr(cl, "staff", {}) or {}
    if who in staff:
        return who, staff[who]["name"]
    exact = [(k, v["name"]) for k, v in staff.items() if _norm(v.get("name")) == _norm(who)]
    if exact:
        return exact[0]
    try:
        return booking.find_doctor(cl, who)
    except booking.Ask as e:
        raise RuntimeError(str(e)) from None


def _doctor_choices(cl) -> list[dict]:
    """Варианты для окошка выбора врача: все сотрудники, врач по умолчанию первым."""
    staff = getattr(cl, "staff", {}) or {}
    out = [{"key": k, "name": v["name"]} for k, v in staff.items() ]
    out.sort(key=lambda d: (_norm(d["name"]) != _norm(DIARY_DOCTOR), d["name"]))
    return out


def m_diary_day(p):
    """Расписание врача на день: время, пациент, статус — pink (приёма ещё нет), blue (приём есть, карты нет),
    green (карта заполнена — вручную или Джарвисом), gray (отменён / не пришёл)."""
    day = dt.date.fromisoformat(p["date"]) if p.get("date") else dt.date.today()

    def go(mod, D, od, cl, cfg):
        api, booking = _diary_api(od)
        doc_key, doc_name = _my_doctor(booking, cl, str(p.get("doctor") or ""))
        s = dt.datetime.combine(day, dt.time())
        e = s + dt.timedelta(days=1)
        ev = od.get("Document_Событие",
                    f"Врач_Key eq guid'{doc_key}' and Date ge datetime'{booking._iso(s)}' and Date lt datetime'{booking._iso(e)}' "
                    "and DeletionMark eq false", ["Ref_Key", "Date", "ДатаОкончания", "Статус", "Контрагент_Key"]) or []
        vis = api.get("Document_Прием", **{"$filter": f"Сотрудник_Key eq guid'{doc_key}' and Date ge datetime'{booking._iso(s)}' "
                                                      f"and Date lt datetime'{booking._iso(e)}' and DeletionMark eq false",
                                           "$select": "Ref_Key,Date,Number,Posted,Контрагент_Key"})
        keys = {r.get("Контрагент_Key") for r in ev + vis} - {None, booking.EMPTY}
        names = {}
        kl = list(keys)
        for i in range(0, len(kl), 15):
            flt = " or ".join(f"Ref_Key eq guid'{k}'" for k in kl[i:i + 15])
            for r in od.get("Catalog_Контрагенты", flt, ["Ref_Key", "Description"]) or []:
                names[r["Ref_Key"]] = (r.get("Description") or "").strip()
        by_pat: dict = {}
        for v in vis:
            by_pat.setdefault(v.get("Контрагент_Key"), []).append(v)
        items, used = [], set()
        for x in sorted(ev, key=lambda r: r.get("Date") or ""):
            pk = x.get("Контрагент_Key")
            v = next((v for v in by_pat.get(pk, []) if v["Ref_Key"] not in used), None)
            if v:
                used.add(v["Ref_Key"])
            items.append({"time": str(x.get("Date") or "")[11:16], "end": str(x.get("ДатаОкончания") or "")[11:16],
                          "patient": names.get(pk, "") or "(без пациента)", "patient_key": pk,
                          "event_status": x.get("Статус") or "", "visit": v["Ref_Key"] if v else "",
                          "number": v.get("Number", "") if v else ""})
        for v in vis:                                   # приёмы без записи в расписании
            if v["Ref_Key"] not in used:
                items.append({"time": str(v.get("Date") or "")[11:16], "end": "", "patient": names.get(v.get("Контрагент_Key"), ""),
                              "patient_key": v.get("Контрагент_Key"), "event_status": "", "visit": v["Ref_Key"],
                              "number": v.get("Number", "")})
        for it in items:
            if it["visit"]:
                n = len(api.get(onec_diary_reg(), **{"$filter": f"Документ_Key eq guid'{it['visit']}'", "$select": "Параметр_Key"}))
                it["status"] = "green" if n else "blue"
                it["fields"] = n
            else:
                it["status"] = "gray" if it["event_status"] in (booking.CANCEL, booking.NOSHOW) else "pink"
        items.sort(key=lambda r: r["time"])
        return {"date": day.isoformat(), "doctor": doc_name, "doctor_key": doc_key, "doctors": _doctor_choices(cl),
                "items": items}
    return _with_1c(go)


def onec_diary_reg():
    import onec_diary
    return onec_diary.REG


def m_diary_templates(p):
    def go(mod, D, od, cl, cfg):
        import onec_diary
        api, _ = _diary_api(od)
        tl = onec_diary.templates(api, refresh=bool(p.get("refresh")))
        return {"items": [{"key": t["key"], "name": t["name"], "n": len(t["fields"])} for t in tl]}
    return _with_1c(go)


def m_diary_open(p):
    """Карта приёма: уже заполненная (saved=true) или новая по выбранному шаблону — поля с текстами шаблона."""
    visit = str(p.get("visit") or "")
    if not visit:
        raise ValueError("приём ещё не создан в 1С — сначала проведите его и выставьте счёт")

    def go(mod, D, od, cl, cfg):
        import onec_diary
        api, _ = _diary_api(od)
        have = onec_diary.existing(api, visit)
        if have:
            return {"saved": True, **have}
        if not p.get("template"):
            return {"saved": False, "need_template": True}
        t = onec_diary.find_template(api, str(p["template"]))
        if not t:
            raise ValueError("шаблон не найден в 1С")
        return {"saved": False, "template_key": t["key"], "template": t["name"],
                "fields": [{"key": f["key"], "name": f["name"], "order": f["order"], "text": f.get("default") or ""}
                           for f in t["fields"]]}
    return _with_1c(go)


def m_diary_fill(p):
    """Голос врача (диктовка или «исправь жалобы: …») → изменённые поля. В 1С ничего не пишет."""
    import onec_diary
    fields = [dict(f) for f in (p.get("fields") or [])]
    speech = str(p.get("text") or "").strip()
    if not fields or not speech:
        raise ValueError("нет полей или текста диктовки")
    return onec_diary.update(fields, str(p.get("template") or ""), speech)


def m_diary_save(p):
    visit, tkey = str(p.get("visit") or ""), str(p.get("template_key") or "")
    fields = [dict(f) for f in (p.get("fields") or [])]
    if not visit or not tkey or not fields:
        raise ValueError("не хватает приёма, шаблона или полей")

    def go(mod, D, od, cl, cfg):
        import onec_diary
        api, _ = _diary_api(od)
        t = onec_diary.find_template(api, tkey)
        if not t:
            raise ValueError("шаблон не найден в 1С")
        known = {f["key"] for f in t["fields"]}
        fields_ok = [dict(f, order=int(f.get("order") or 0)) for f in fields if f.get("key") in known]
        label = f"{p.get('patient') or 'пациент'}, {t['name']}"
        try:
            onec_diary.write(api, visit, t, fields_ok, label)
        except onec_diary.DiaryError as e:
            return {"ok": False, "text": f"Не записал: {e}"}
        return {"ok": True, "text": f"Карта записана в 1С: {label}."}
    return _with_1c(go)


def m_diary_undo(_p):
    def go(mod, D, od, cl, cfg):
        import onec_diary
        api, _ = _diary_api(od)
        return {"text": onec_diary.undo(api)}
    return _with_1c(go)


METHODS = {
    "browser_state": m_browser_state, "browser_shot": m_browser_shot, "browser_input": m_browser_input,
    "browser_open": m_browser_open, "browser_nav": m_browser_nav, "browser_mobile": m_browser_mobile,
    "browser_task": m_browser_task, "browser_stop": m_browser_stop, "browser_answer": m_browser_answer,
    "browser_settings": m_browser_settings, "browser_bookmarks": m_browser_bookmarks,
    "browser_bookmark_add": m_browser_bookmark_add,
    "camera_state": m_camera_state, "camera_shot": m_camera_shot, "camera_control": m_camera_control,
    "camera_snapshot": m_camera_snapshot,
    "agent_status": m_agent_status, "agent_stop": m_agent_stop, "restart": m_restart,
    "ping": m_ping, "ask": m_ask, "ask_live": m_ask_live, "ask_parts": m_ask_parts, "ask_stop": m_ask_stop, "live_setup": m_live_setup, "live_log": m_live_log, "upload": m_upload, "ocr": m_ocr, "file_get": m_file_get, "clip_get": m_clip_get,
    "clip_set": m_clip_set, "tg_voice": m_tg_voice, "contacts_sync": m_contacts_sync, "tts": m_tts, "dashboard": m_dashboard, "brain": m_brain,
    "today": m_today, "today_do": m_today_do, "stt": m_stt,
    "chats_list": _chats("list"), "chat_open": _chats("open"), "chat_new": _chats("new"),
    "chat_since": _chats("since"), "chat_current": _chats("current"),
    "clinic_day": m_clinic_day, "clinic_stats": m_clinic_stats, "clinic_debts": m_clinic_debts,
    "doctors": m_doctors, "booking": m_booking, "calls": m_calls, "report": m_report,
    "diary_day": m_diary_day, "diary_templates": m_diary_templates, "diary_open": m_diary_open,
    "diary_fill": m_diary_fill, "diary_save": m_diary_save, "diary_undo": m_diary_undo,
}

try:                                    # j64: камеры клиники, финансы, наблюдения, история браузера
    import phone_more
    METHODS.update(phone_more.METHODS)
except Exception as _e:  # noqa: BLE001
    print(f"[телефон] дополнительные команды не загрузились: {_e}", file=sys.stderr)
