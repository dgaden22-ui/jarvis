# ----------------------------------------------------------------- web
app = FastAPI(title="J.A.R.V.I.S.")
from local_guard import LocalGuard                # чужие сайты не пускаем (Host/Origin), 02.12.2026
app.add_middleware(LocalGuard, config=CONFIG)
import remote_access                           # второй компьютер через Tailscale: пароль, голос в своём окне, 11.12.2026
app.add_middleware(remote_access.RemoteGate, core=CORE)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.post("/api/upload")
async def upload(request: Request):
    """Вложение из окна: тело запроса — сам файл, имя — в заголовке X-Filename (urlencoded)."""
    from urllib.parse import unquote
    name = unquote(request.headers.get("x-filename") or "файл")
    data = await request.body()
    if not data:
        return JSONResponse({"error": "пустой файл"}, status_code=400)
    try:
        return attachments.save(name, data)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=413)


class ChatIn(BaseModel):
    text: str = ""
    typed: bool = False          # написано в строке ввода, а не сказано голосом
    files: list[str] = []        # вложения: id из /api/upload
    mute: bool = False           # кнопка 🔇 в окне: ответ без голоса — голос не готовить
    conf: float = 0              # уверенность распознавания речи, 0 — неизвестна
    alts: list[str] = []         # другие варианты распознавания
    add_to: str = ""             # это дополнение к прошлой реплике, на которую ответ ещё не дан
    chat: str = ""               # в какой чат эта реплика (01.01.2027); пусто — в текущий
    talk: str = ""               # живой разговор: окно забирает куски голоса через /api/talk по этому номеру


class TtsIn(BaseModel):
    text: str
    lang: str = "ru"


@app.get("/")
def index():
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    # дополнения окна отдельными файлами (баланс ИИ) — подключаем, не меняя index.html
    extra = "".join(f'<script src="/static/{n}?v={int((ROOT / "static" / n).stat().st_mtime)}"></script>'
                    for n in ("balance_widget.js", "projects_all.js", "voice_mute_v1.js", "live_v1.js", "restart_v1.js", "remote_v1.js", "retell_v1.js") if (ROOT / "static" / n).exists())
    if extra:
        html = html.replace("</body>", extra + "</body>", 1) if "</body>" in html else html + extra
    lay = json.dumps(layout_read(), ensure_ascii=False).replace("</", "<\\/")
    # раскладка панелей: модуль JLAY берёт её из этой переменной (файл data/layout.json)
    html = html.replace("</body>", f"<script>window.__JLAY_STATE__ = {lay};</script></body>", 1)
    if lang_mode.EN:                                # перевод окна — до остальных скриптов
        v = int((ROOT / "static" / "i18n_en.js").stat().st_mtime)
        html = html.replace('<html lang="ru">', '<html lang="en">', 1).replace(
            "<head>", f'<head><script>window.JLANG = {json.dumps(lang_mode.CODE)};</script>'
                      f'<script src="/static/i18n_en.js?v={v}"></script>', 1)
    return Response(content=html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.get("/api/balance")
def balance():
    mod = PLUGINS.get("balance")
    return mod.status() if mod and hasattr(mod, "status") else {"items": []}


class GeminiBalIn(BaseModel):
    amount: float
    mode: str = "set"          # set — «сейчас осталось X», topup — «пополнил на X»


@app.post("/api/balance/gemini")
def balance_gemini(body: GeminiBalIn):
    """Ручная правка баланса Gemini из окна (щелчок по «Gemini ≈ …»)."""
    if not (-1000 < body.amount < 100000):
        return {"ok": False, "error": "странная сумма"}
    try:
        import gemini_usage
        st = gemini_usage.topup(body.amount) if body.mode == "topup" else gemini_usage.set_balance(body.amount)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:200]}
    return {"ok": True, "left": st["left"]}


@app.get("/api/config")
def get_config():
    return {
        "assistant_name": CONFIG.get("assistant_name", "Джарвис"),
        "user_title": CONFIG.get("user_title", "сэр"),
        "wake_words": CONFIG.get("wake_words", ["джарвис"]),
        "language": CONFIG.get("language", "ru-RU"),
        "listen_timeout_sec": CONFIG.get("listen_timeout_sec", 8),
        "greeting": CONFIG.get("greeting", True),
        # короткие команды, которые работают без слова «Джарвис»
        "direct_commands": CONFIG.get("direct_commands", True),
        "mini_orb_cfg": CONFIG.get("mini_orb") or {"show": "auto"},
        # слушать ответ после вопроса Джарвиса: question / always / off
        "follow_up": CONFIG.get("follow_up", "always"),
        "follow_up_sec": CONFIG.get("follow_up_sec", 5),
        # через сколько мс тишины в распознанном тексте выполнять команду, не дожидаясь конца фразы (0 — ждать)
        "early_ms": CONFIG.get("early_ms", 1800),
        # сколько ещё мс ждать, если фраза оборвана на полуслове (союз, предлог, запятая); 0 — не ждать
        "continue_ms": CONFIG.get("continue_ms", 3000),
        # Голос браузера как запасной: только мужской, если не разрешено иное
        "browser_voice_any": bool(VOICE.get("browser_voice_any", False)),
        # живой разговор (05.12.2026): голос по предложениям, пока ответ пишется; перебивание голосом
        "live_voice": bool(CONFIG.get("live_voice", True)),
        "barge_in": str(CONFIG.get("barge_in", "on")),     # on — любой фразой, wake — только «Джарвис…», off
        "evening": CONFIG.get("evening", [22, 7]), "evening_volume": CONFIG.get("evening_volume", 0.6),
        "brain": BRAIN.describe(),
        "brain_mode": BRAIN.mode,
        "voice": voice_label(),
        "plugins": list(PLUGINS.keys()),
        "private": CONV.private,
        "conversation": CONV.current.get("title", ""),
    }


class IdIn(BaseModel):
    id: str
    hard: bool = False


def prepare_voice(speech: str) -> list[str]:
    """Разбить ответ на куски и сразу начать озвучивать первые два — пока ответ летит в браузер."""
    chunks = split_speech(speech) if speech else []
    if PROVIDER != "browser":
        for c in chunks[:2]:
            voice_job(c, "ru")
    return chunks


# ---------- реплика из окна называет свой чат (01.01.2027): голос — туда, откуда говорил Джарвис, текст — в открытый
import contextlib
_TURN = threading.Condition()
_TURNS = {"n": 0}                # сколько реплик сейчас в работе: чат мозгу меняем только между ними
_LEFT: dict = {}                 # чаты, из которых ушли: ещё пустые (файла нет) и «не записывать»


def _chat_go(cid: str) -> bool:
    """Сделать чат cid текущим. Пустой новый чат и режим «не записывать» прежнего чата помним."""
    folder, c = CONV.find(cid)
    left = _LEFT.get(cid) or {}
    if not c:
        folder, c = left.get("folder"), left.get("chat")
    if not c:
        return False
    with CONV.lock:
        old = CONV.current
        _LEFT.pop(cid, None)
        _LEFT[old["id"]] = {"chat": None if old.get("messages") else old, "folder": CONV.current_folder, "private": CONV.private}
        while len(_LEFT) > 50:
            _LEFT.pop(next(iter(_LEFT)))
        CONV.current, CONV.current_folder = c, (None if folder == CONV.dir else folder)
        CONV.private = bool(left.get("private"))
        CONV.pointer.write_text(cid, encoding="utf-8")
        if not c.get("messages"):
            CONV.blank_id = cid
    BRAIN.restore(c.get("session_id"), c.get("messages", []))
    print(f"[чат] реплика в чат «{c.get('title') or cid}»")
    return True


@contextlib.contextmanager
def chat_turn(cid: str = ""):
    """На время реплики. Нужен другой чат — ждём, пока закончатся начатые ответы: иначе их продолжение ушло бы не туда."""
    end = time.time() + 600
    with _TURN:
        while cid and cid != CONV.current["id"]:
            if (_TURNS["n"] == 0 or time.time() > end) and PHONE_CHAT_LOCK.acquire(blocking=False):
                try:
                    if cid != CONV.current["id"]:
                        _chat_go(cid)
                finally:
                    PHONE_CHAT_LOCK.release()
                break
            _TURN.wait(0.3)
        _TURNS["n"] += 1
        now = CONV.current["id"]
    try:
        yield now
    finally:
        with _TURN:
            _TURNS["n"] -= 1
            _TURN.notify_all()


AGENT_STOP_RE = re.compile(r"^\s*(?:джарвис[\s,]+)?агент[\s,]+(?:стоп|остановись|хватит)\b|^\s*(?:jarvis[\s,]+)?(?:agent[\s,]+stop|stop (?:the )?agent)\b", re.I)


@app.post("/api/chat")
def chat(body: ChatIn, request: Request):  # sync -> FastAPI выполняет в отдельном потоке
    text = body.text.strip()
    if not text:
        return {"reply": "", "speech": ""}
    if request.client and request.client.host in ("127.0.0.1", "::1", "localhost"):   # только сам компьютер, не телефон
        try:
            face_greet.on_window_message()            # раз в час и после запуска — один взгляд в камеру: кто пишет
        except Exception as e:  # noqa: BLE001
            print(f"[камера-приветствие] {e}")
    talk = talk_open(body.talk) if body.talk and not body.mute else None
    _TALK.cur = talk
    _HEARD.cur = None if body.typed else {"conf": body.conf, "alts": [a.strip()[:300] for a in body.alts[:2] if a.strip()]}
    wait = threading.Timer(float(CONFIG.get("wait_phrase_sec", 4)), talk.filler) if talk is not None and not body.typed else None
    if wait is not None:
        wait.daemon = True
        wait.start()
    r: dict = {}
    try:
        cid = "" if AGENT_STOP_RE.match(text) or RESTART_RE.match(text) else body.chat.strip()[:80]      # «стоп» не ждёт
        with chat_turn(cid) as cid, chat_sync.origin(request.headers.get("x-jarvis-client", "")):   # окно само рисует свои реплики
            r = handle_text(text, voice=not body.mute, typed=body.typed, files=body.files, add_to=body.add_to.strip()[:1500])
            r["chat"] = cid
        return r
    finally:
        _TALK.cur = _HEARD.cur = None
        if wait is not None:
            wait.cancel()
        if talk is not None:
            talk.close(r)


@app.websocket("/ws/live")
async def live_proxy(ws: WebSocket):
    """Живой разговор (Gemini Live) из окна: звук идёт через сервер-посредник, ключ Gemini хранится там."""
    import asyncio
    import remote_link as _rl
    await ws.accept()
    if not _rl.configured():
        await ws.send_json({"type": "error", "text": "Нет связи с сервером-посредником: запустите «Подключить телефон.bat»"})
        await ws.close()
        return
    target = _rl.url().replace("https://", "wss://").replace("http://", "ws://") + "/live"
    try:
        from websockets.asyncio.client import connect
    except ImportError:
        from websockets import connect  # type: ignore
    try:
        kw = {}
        try:
            import websockets
            if int(str(websockets.__version__).split(".")[0]) >= 15:
                kw["proxy"] = None        # прокси VPN из Windows не берём: он подменял сертификат (05.12.2026)
        except Exception:  # noqa: BLE001
            pass
        import ssh_tunnel
        sock = await asyncio.to_thread(ssh_tunnel.relay_socket)       # через SSH, если настроен: напрямую соединение рвётся
        if sock is not None:
            sock.setblocking(False)
            kw["sock"] = sock
        async with connect(target, additional_headers={"Authorization": f"Bearer {_rl._secret()}"},
                           open_timeout=15, max_size=None, ping_interval=20, ping_timeout=20, **kw) as up:
            async def down_pump():
                async for m in up:
                    if isinstance(m, (bytes, bytearray)):
                        await ws.send_bytes(bytes(m))
                    else:
                        await ws.send_text(m)

            async def up_pump():
                while True:
                    m = await ws.receive()
                    if m.get("type") == "websocket.disconnect":
                        return
                    if m.get("bytes"):
                        await up.send(m["bytes"])
                    elif m.get("text"):
                        await up.send(m["text"])
            tasks = [asyncio.create_task(down_pump()), asyncio.create_task(up_pump())]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in tasks:
                t.cancel()
    except Exception as e:  # noqa: BLE001
        txt = str(e)
        if "HTTP 404" in txt or "HTTP 403" in txt or "rejected" in txt:
            txt = "сервер-посредник ещё старый — запустите «Обновить посредника.bat»"
        print(f"[live] окно: {txt[:200]}")
        try:
            await ws.send_json({"type": "error", "text": f"Живой разговор не начался: {txt[:200]}"})
        except Exception:  # noqa: BLE001
            pass
    try:
        await ws.close()
    except Exception:  # noqa: BLE001
        pass


@app.get("/api/talk")
def talk_parts(sid: str, after: int = 0, wait: float = 15):
    """Живой разговор: куски ответа, готовые к озвучке, начиная с номера after. Ждёт новые до wait секунд."""
    t = TALKS.get(sid)
    if t is None:
        return {"parts": [], "done": True, "missing": True}
    parts, done = t.wait_parts(max(0, after), min(25.0, max(0.0, wait)))
    return {"parts": [p["text"] for p in parts], "done": done and len(t.parts) <= after + len(parts)}


@app.post("/api/talk/stop")
def talk_stop(body: IdIn):
    """Пользователь перебил: больше кусков не готовим. hard — и мозг прекращает отвечать, действия не выполняются."""
    t = TALKS.get(body.id)
    if t is not None:
        if body.hard:
            t.quiet_stop = True
            t.halt.set()
        t.cancel()
    return {"ok": True}


class VoiceNoteIn(BaseModel):
    text: str = ""


@app.post("/api/voice/note")
def voice_note_log(body: VoiceNoteIn):
    """Окно сообщает в журнал, почему замолчало посреди ответа: по этому видно, был ли это человек или эхо."""
    print("[перебивание] " + re.sub(r"\s+", " ", body.text)[:300])
    return {"ok": True}


def say_short(text: str, limit: int = 280) -> str:
    """Начало текста для голоса: целыми предложениями, без обрыва на полуслове."""
    t = speakable(clean_text(text.replace("\n", " ")))
    out = ""
    for s in re.split(r"(?<=[.!?…])\s+", t)[:2]:
        if out and len(out) + len(s) + 1 > limit:
            break
        out = (out + " " + s).strip()
    if len(out) <= limit:
        return out
    cut = out[:limit]
    i = max(cut.rfind(c) for c in ",;:—")
    cut = cut[:i] if i > limit // 2 else cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:—-") + ". Остальное в окне."


def _agent_done(job: dict):
    """Агент закончил: итог — в разговор, Джарвису в память, вслух и на телефон."""
    res = job.get("result") or "Готово."
    try:
        new = reload_plugins()                     # агент мог написать Джарвису новое умение — подхватываем сразу
        if new:
            print(f"[агент] новые умения: {', '.join(new)}")
    except Exception as e:  # noqa: BLE001
        print(f"[агент] умения не перечитались: {e}")
    if not job.get("inner"):
        agent_talk.cancel(job.get("id"))           # агент закончил — его вопрос больше не ждёт ответа
    if job.get("quiet"):
        return
    ok = bool(job.get("ok", True)) and job.get("status") != "error"
    if not ok and not job.get("stopped") and not res.lower().startswith(("агент не", "агент остановлен")):
        res = "Агент не справился с задачей. " + res       # сбой — всегда текстом, без молчания (16.12)
    chat = agent_talk.chat_of(job.get("thread"))   # итог — в тот чат, где дали задачу (01.01.2027)
    title = agent.job_title(job) if job.get("thread") else ""
    many = bool(agent.roots()) or bool(agent.PENDING)      # идёт ещё что-то — скажем, какая именно задача готова
    short, cut = res, False
    if job.get("thread"):                          # в чат и вслух — коротко, целиком — в треде агента (01.01.2027)
        import agent_quality
        short, cut = agent_quality.chat_text(res, job.get("short") or "", job.get("check") or "")
    if job.get("source") != "тред":                # писали в треде — итог там же, основной чат не засоряем (23.12.2026)
        who = "[Агент] " + (f"«{title}» (тред {job['thread']}): " if title else "")
        CONV.add("assistant", who + short + (f"\n\nПолный отчёт: тред {job['thread']}" if cut else ""),
                 origin=chat, full=who + res if cut else "")     # full — для мозга (chat_store._msgs): на экран не выводится
    BRAIN.note(f"Агент {'выполнил' if ok else 'НЕ выполнил'} задачу «{str(job.get('request') or job['task'])[:600]}». Итог: {res[:2500]}")
    short = say_short(short)
    name = f" «{title}»" if many and title else ""
    head = f"агент закончил{name}." if ok else f"агент не закончил задачу{name}."
    phrase = f"{CONFIG.get('user_title', 'сэр').capitalize()}, {head} {short}"
    if job.get("thread"):                          # нажатие на уведомление откроет этот тред (22.12.2026)
        remote_link.say_kind(phrase, f"agent:{job['thread']}")
    CORE.events.say(phrase, chat=(chat or {}).get("id", ""))


from brain import Cancelled                         # «Стоп» в приложении на телефоне
agent.HOOKS.update(on_done=_agent_done, on_step=lambda s: CORE.events.push({"type": "status", "text": s}))
import tastes                                       # вкусы и поправки пользователя для обычных команд (31.12.2026)
import fast_commands_en
import agent_talk                                   # агент пишет вам по ходу работы и задаёт вопросы (19.12.2026)
agent_talk.HOOKS.update(post=lambda t, chat=None: CONV.add("assistant", t, origin=chat), mark=CONV.mark,
                        say=lambda t, chat=None: CORE.events.say(t, soon=True, chat=(chat or {}).get("id", "")))


def _schemes_state() -> dict:
    try:
        import agent_schemes
        return agent_schemes.state()
    except Exception as e:  # noqa: BLE001
        print(f"[схемы] {e}")
        return {}


def _agent_reply(task: str, source: str, voice: bool) -> dict:
    title = CONFIG.get("user_title", "сэр")
    job_id = ""
    try:
        cfg = dict(CONFIG)
        cfg["_conversations"] = CORE.conversations      # агент возьмёт отсюда ТОЛЬКО активный проект
        job = agent.start(task, BRAIN, cfg, on_done=_agent_done, source=source, queue=True,
                          on_step=lambda s: CORE.events.push({"type": "status", "text": s}))
        job_id = job["id"]
        msg = (f"Принял, {title}. Задача в очереди ({job['position']}-я), начнётся сама: {job.get('why') or 'агент занят'}."
               if job.get("status") == "queued" else
               f"Принял, {title}. Берусь за задачу как агент. Ход работы видно в окне, о результате сообщу.")
        msg = lang_mode.tr(msg)
    except Exception as e:  # noqa: BLE001
        msg = f"{title.capitalize()}, {e}."
    CONV.add("assistant", msg, acts=True)
    print(f"< {CONFIG.get('assistant_name', 'Джарвис')}: {msg}")
    return {"reply": msg, "speech": msg, "chunks": _voice_out(msg) if voice else [], "extra": [],
            "actions": [], "private": CONV.private, "agent": job_id}


def _send_file_to_phone(path: str) -> str:
    """Скопировать файл в исходящие для телефона; телефон скачает его после ответа."""
    import shutil
    p = Path(path.strip().strip('"«»'))
    if not p.is_file():
        return f"Файл не найден: {path}"
    if p.stat().st_size > 50 * 1024 * 1024:
        return "Файл больше 50 МБ — на телефон такой не отправлю."
    dst = attachments.UPLOADS / "to_phone" / time.strftime("%Y-%m-%d")
    dst.mkdir(parents=True, exist_ok=True)
    target = dst / p.name
    shutil.copy2(p, target)
    _phone_items().append({"action": "download", "args": [attachments.token(target), p.name,
                                                           str(target.stat().st_size)]})
    return f"Файл «{p.name}» отправлен на телефон."


def handle_text(text: str, voice: bool = True, prefix: str = "", source: str = "", typed: bool = False,
                files: list[str] | None = None, phone: bool = False, spoken: bool = False,
                rich: bool = False, add_to: str = "") -> dict:
    """Одна реплика пользователя (окно — голос или текст, Телеграм): быстрые команды или Claude с шагами."""
    said = text                                   # как написано: в ссылке исправления речи не нужны
    fixed = FIXER.fix(text)
    if fixed != text.replace("ё", "е").replace("Ё", "Е"):
        print(f"\n> Вы: {text}   (исправлено: {fixed})")
    else:
        print(f"\n> Вы: {text}")
    text = fixed
    paths = [p for p in (attachments.resolve(f) for f in (files or [])[:10]) if p]
    if paths and not text.strip():
        text = "Посмотри приложенные файлы: что в них главное?"
    CONV.add("user", text + ("\n📎 " + ", ".join(p.name for p in paths) if paths else ""),
             files=[{k: v for k, v in attachments.info(p).items() if k != "kind"} for p in paths])

    # «Джарвис, агент: …» — только от самого пользователя (окно или его телефон), не из Телеграма
    agent.allow(not prefix, source or "окно")      # и действие [[agent: …]] в этом ответе — тоже
    if not prefix and not agent_talk.grabs(text):  # просьба дословно + вложения: агент получит их целиком (16.12)
        try:
            agent.note_request(f"{add_to} … {text}" if add_to else text, paths)
        except Exception as e:  # noqa: BLE001
            print(f"[агент] просьба не запомнилась: {e}")
    if not prefix and RESTART_RE.match(text):
        msg = restart_self("по просьбе пользователя")
        CONV.add("assistant", msg)
        return {"reply": msg, "speech": msg, "chunks": _voice_out(msg) if voice else [], "extra": [],
                "actions": [], "private": CONV.private}
    if not prefix and re.match(r"^\s*(?:джарвис[\s,]+)?агент[\s,]+(?:стоп|остановись|хватит)\b|^\s*(?:jarvis[\s,]+)?(?:agent[\s,]+stop|stop (?:the )?agent)\b", text, re.I):
        agent_talk.cancel()
        msg = lang_mode.tr("Остановил агента." if agent.stop() else "Агент сейчас ничего не делает.")
        CONV.add("assistant", msg)
        return {"reply": msg, "speech": msg, "chunks": _voice_out(msg) if voice else [], "extra": [],
                "actions": [], "private": CONV.private}
    if not prefix:
        voice_brief.heard(text)                     # спросили номер — прочитаем и его
    held = confirm_gate.take(CONV.current.get("id")) if not prefix and not phone else None
    kind = confirm_gate.answer(text) if held else ""
    if kind in ("yes", "no"):                      # ответ на «Верно?» — сразу, без мозга
        return _confirm_reply(held, kind == "yes", text, voice)
    if not prefix and not held and agent_talk.grabs(text) and agent_talk.answer(text):
        msg = lang_mode.tr("Передал ответ агенту.")               # агент задал вопрос — эта реплика и есть ответ (19.12.2026)
        CONV.add("assistant", msg)
        return {"reply": msg, "speech": msg, "chunks": _voice_out(msg) if voice else [], "extra": [],
                "actions": [], "private": CONV.private}
    slept = _sleep_command(text)
    if slept:
        CONV.add("assistant", slept)
        return {"reply": slept, "speech": slept, "chunks": _voice_out(slept) if voice else [], "extra": [],
                "actions": [], "private": CONV.private}
    task = agent.match(text) if not prefix else None
    if task:
        if paths:
            task += "\nПриложенные файлы: " + "; ".join(str(p) for p in paths)
        return _agent_reply(task, source or "окно", voice)
    link = "" if prefix or paths or add_to or held else _retell_link(said)
    if link:                                    # прислали ссылку на видео или статью — сразу пересказ (31.12.2026)
        return _retell_reply(link, voice)
    if paths or phone:                          # файлы и телефон — сразу к мозгу (быстрые команды ПК тут ни при чём)
        return _ask_brain(text, voice, prefix, source, not spoken, paths, phone, spoken=spoken, rich=rich, add_to=add_to)

    if add_to:                                  # договорил или поправил себя, пока мозг думал: отвечаем на всё вместе
        return _ask_brain(text, voice, prefix, source, typed, add_to=add_to, held=held)
    more = read_screen(text) if (not typed or held) and not prefix else ""
    if more:                                    # «подробнее» — читаем вслух то, что на экране
        if held:
            confirm_gate.back(held, more)           # вопрос «Верно?» ещё ждёт ответа
        BRAIN.note(f"«{text}» → прочитал вслух подробности с экрана")
        CONV.add("assistant", more)
        print(f"< {CONFIG.get('assistant_name', 'Джарвис')} (с экрана): {more[:200]}")
        return {"reply": more, "speech": more, "chunks": _voice_out(more) if voice else [], "extra": [],
                "actions": [], "private": CONV.private}

    # Простые команды — сразу, без Claude (доли секунды)
    # поправку («не среда, а четверг») и новое правило («никогда не включай…») поймёт мозг
    if CONFIG.get("fast_commands", True) and not confirm_gate.is_fix(text) and not tastes.is_rule(text):
        done_fast: list = []
        t0 = time.time()

        def fast_action(n, a):
            if not done_fast:
                tastes.check_fast(text, n, a)      # команды касается правило пользователя — её выполнит мозг (31.12.2026)
            return run_action(n, a, done_fast)
        try:
            fast = (fast_commands_en.try_fast if lang_mode.EN else try_fast)(text, fast_action, CONFIG.get("user_title", "сэр"))
        except tastes.Divert as e:
            print(f"[вкусы] команду выполнит мозг, есть правило: {e}")
            fast = None
        if fast:
            BRAIN.note(f"«{text}» → {fast}")
            CONV.add("assistant", fast)
            print(f"< {CONFIG.get('assistant_name', 'Джарвис')} (мгновенно, {time.time() - t0:.2f} с): {fast}")
            return {"reply": fast, "speech": speakable(fast), "chunks": _voice_out(speakable(fast)) if voice else [], "extra": [],
                    "actions": done_fast, "private": CONV.private}

    return _ask_brain(text, voice, prefix, source, typed, held=held)


def _retell_link(text: str) -> str:
    """Сообщение — только ссылка (или «перескажи» + ссылка): вернуть её, иначе ''."""
    if "retell" not in PLUGINS:
        return ""
    try:
        import retell
        return retell.direct(text)
    except Exception as e:  # noqa: BLE001
        print(f"[пересказ] {e}")
        return ""


def _retell_reply(link: str, voice: bool) -> dict:
    """Пересказ видео или статьи по ссылке: вслух — суть, на экране — главное и отметки времени (retell.py)."""
    origin = CONV.mark()
    done: list = []
    _SCREEN.items = []
    msg = run_action("retell", link, done) or "Готово."
    screen = "\n\n".join(_screen_items()).strip()
    _SCREEN.items = []
    said = speakable(msg)
    if screen:
        LAST_SCREEN.update(text=screen, at=time.time(), chat=origin["id"])
        msg = said                               # подробности и ссылки — на экране
    CONV.add("assistant", msg + (f"\n\n{screen}" if screen else ""), origin=origin)
    print(f"< {CONFIG.get('assistant_name', 'Джарвис')}: {msg}" + (f"  [+ на экране {len(screen)} символов]" if screen else ""))
    return {"reply": msg, "speech": said, "screen": screen, "chunks": _voice_out(said) if voice else [], "extra": [],
            "actions": done, "private": CONV.private}


class RetellOpenIn(BaseModel):
    id: str


@app.post("/api/retell/open")
def retell_open(body: RetellOpenIn, request: Request):
    """Нажали на отметку времени в пересказе: ролик с этого места — во встроенном браузере (static/retell_v1.js)."""
    m = re.fullmatch(r"https://youtu\.be/([\w-]{11})\?t=(\d{1,6})", body.id)
    if not m or not request.client or request.client.host not in ("127.0.0.1", "::1"):
        return {"ok": False}
    try:
        import browser_core
        br = browser_core.BR
        br.visible = True
        same = bool(br.running and br.page and m.group(1) in (br.page.url or ""))      # этот ролик уже открыт — мотаем в нём
        out = br.call(br.open(f"https://www.youtube.com/watch?v={m.group(1)}&t={m.group(2)}s", new_tab=br.running and not same), 60)
        return {"ok": out.startswith("Открыто")}
    except Exception as e:  # noqa: BLE001
        print(f"[пересказ] ролик не открылся: {e}")
        return {"ok": False}


def _confirm_reply(held: dict, yes: bool, text: str, voice: bool) -> dict:
    """«Да» или «нет» на вопрос перед важным действием: выполнить придержанное или отменить."""
    title = CONFIG.get("user_title", "сэр")
    done: list = []
    screen = ""
    if yes:
        outs = [run_action(n, a, done) for n, a in held["items"]]
        outs = [str(o.get("say") or "") if isinstance(o, dict) else str(o or "") for o in outs]
        msg, screen = voice_brief.report(outs)
        msg = lang_mode.tr(msg or f"Готово, {title}.")
        if lang_mode.for_brain(msg):                # умение ответило по-русски: перескажет ИИ, иначе — как есть
            msg = BRAIN.lookup("Retell this result of a computer action in one short English sentence. Keep names, dates "
                               "and any error.\n" + msg, web=False, timeout=20, system="Answer in English only.") or msg
        if any(n == "calendar" for n, _ in held["items"]):
            SLOW.kick("calendar")
    else:
        for n, a in held["items"]:
            if (n, a) == ("telegram", "confirm"):
                run_action(n, "cancel")            # черновик тоже убираем: позднее «да» его не отправит
        msg = lang_mode.tr(f"Хорошо, {title}, не делаю.")
    BRAIN.note(f"На вопрос «{held['ask']}» пользователь ответил «{text}» → {msg}")
    CONV.add("assistant", msg + (f"\n\n{screen}" if screen else ""), acts=yes)
    if screen:
        LAST_SCREEN.update(text=screen, at=time.time(), chat=CONV.current.get("id"))
    print(f"< {CONFIG.get('assistant_name', 'Джарвис')}: {msg}")
    said = speakable(msg)
    return {"reply": msg, "speech": said, "screen": screen, "chunks": _voice_out(said) if voice else [], "extra": [],
            "actions": done, "private": CONV.private, "acts": yes}


# только читают: такой ответ можно спросить заново, ничего не повторив (кнопка «Ответить заново» в приложении)
READ_ACTIONS = {"weather", "net", "onec", "calls", "flights", "notes_read", "time", "retell"}


def _ask_brain(text: str, voice: bool, prefix: str, source: str, typed: bool, paths: list | None = None,
               phone: bool = False, spoken: bool = False, rich: bool = False, add_to: str = "", held: dict | None = None) -> dict:
    """Ответ мозга (Claude или резервный ИИ) с действиями, голосом и подробным блоком для экрана."""
    t0 = time.time()
    origin = CONV.mark()      # чат, в котором задан вопрос: ответ пойдёт в него, даже если чат переключат
    talk = _cur_talk() if voice else None
    early = None if talk is not None else (EarlyVoice() if voice else None)
    on_text = talk.feed if talk is not None else (early.feed if early else None)
    live = _cur_talk()                         # приложение на телефоне: текст по мере написания и «Стоп» (22.12.2026)
    if live is not None:
        on_text = live.feed_raw if talk is None else (lambda d: (live.feed_raw(d), talk.feed(d)))
    att_text, blocks = "", []
    if paths:
        att_text, blocks, warn = attachments.prepare(paths)
        if warn:
            att_text += "\n(Не удалось приложить: " + "; ".join(warn) + " — скажи об этом пользователю.)"
        CORE.events.push({"type": "status", "text": "Смотрю файлы…"})

    def on_tool(name: str):
        label = {"WebSearch": "Ищу в интернете…", "WebFetch": "Читаю страницу…"}.get(name, "Работаю…")
        print(f"[мозг] {label}")
        CORE.events.push({"type": "status", "text": label})
    _SCREEN.items = []
    _PHONE.items = []
    if source == "телефон" and not spoken:
        typed = True
    _SCREEN.typed = bool(typed) and (rich or source != "телефон")   # машина и шар отвечают голосом
    aloud = not typed and (voice or spoken) and not prefix
    hint = TYPED_HINT if typed else (voice_hint(text) if aloud and CONFIG.get("voice_style", True) else "")
    if add_to:
        hint += (f"\n(Это продолжение или поправка к реплике «{add_to}»: пользователь сказал её, пока ты готовил ответ, "
                 "и ответа ещё не слышал. Пойми обе вместе и ответь один раз; действия, которые уже выполнены, не повторяй.)")
    if aloud:
        hint += heard_hint(getattr(_HEARD, "cur", None))
    if not prefix:
        hint += confirm_gate.hint(held, text) + ("" if held else tastes.hint(text))
    _GATE.on = not prefix and not phone and source in ("", "окно") and bool(CONFIG.get("confirm_important", True))
    _GATE.ok = set(held["items"]) if held and confirm_gate.YES_START_RE.match(confirm_gate.norm(text)) else set()
    if _GATE.on:
        hint += confirm_gate.BRAIN_HINT
    if lang_mode.EN:
        hint += lang_mode.TURN_HINT
    BRAIN.set_cancel(live.halt if live is not None else None, stream=live is not None, quick=aloud)
    try:
        raw = BRAIN.ask(prefix + text + hint + (PHONE_HINT if phone else "") + att_text, on_text=on_text,
                        on_tool=on_tool, blocks=blocks,
                        blocks_text=(lambda: attachments.backup_text(paths, CONFIG)) if paths else None)
        if live is not None and live.halt.is_set():
            raise Cancelled()                  # успел дописать, но «Стоп» уже нажат: действия не выполняем
        print(f"[мозг] ответ за {time.time() - t0:.1f} с")
        CONV.set_session(BRAIN.session_id, origin)
        parts, done, extra = agent_steps(BRAIN, raw, status=lambda t: CORE.events.push({"type": "status", "text": t}))
    except Cancelled:
        CONV.set_session(BRAIN.session_id, origin)
        _SCREEN.items, _SCREEN.typed, _PHONE.items = [], False, []
        part = live.text_now()
        shown = (part + "\n\n(остановлено)").strip()
        if part or not live.quiet_stop:            # перебили до первого слова — пустую пометку в чат не пишем
            CONV.add("assistant", shown, origin=origin)
        else:
            shown = ""
        print("[мозг] ответ остановлен пользователем")
        return {"reply": shown, "speech": "", "chunks": [], "extra": [], "actions": [], "private": CONV.private,
                "phone": [], "stopped": True}
    finally:
        BRAIN.set_cancel(None)
        _GATE.on, _GATE.ok = False, set()
    CONV.set_session(BRAIN.session_id, origin)
    if any(d.get("action") == "calendar" for d in done):
        SLOW.kick("calendar")
    speech = lang_mode.tr(speakable(" ".join(p for p in parts if p).strip()))
    for e in extra:
        e["text"] = speakable(e["text"])
    screen = "\n\n".join(_screen_items()).strip()
    _SCREEN.items = []
    _SCREEN.typed = False
    if screen and not prefix:
        LAST_SCREEN.update(text=screen, at=time.time(), chat=CONV.current.get("id"))
    if screen and not speech:
        speech = lang_mode.tr(f"Ответ на экране, {CONFIG.get('user_title', 'сэр')}.")
    shown = strip_marks(" ".join([speech] + [e["text"] for e in extra]).strip())
    acts = any(d.get("action") not in READ_ACTIONS for d in done)
    CONV.add("assistant", shown + (f"\n\n{screen}" if screen else ""), origin=origin, acts=acts,
             files=[{"id": a["args"][0], "name": a["args"][1], "size": int(a["args"][2] or 0)}
                    for a in _phone_items() if a.get("action") == "download"])
    print(f"< {CONFIG.get('assistant_name', 'Джарвис')}: {shown}" + (f"  [+ на экране {len(screen)} символов]" if screen else ""))
    if not prefix:
        tastes.learn_later(text, done, BRAIN, lambda t: (CONV.add("assistant", t, origin=origin), BRAIN.note(t)))
    phone_actions = list(_phone_items())
    _PHONE.items = []
    return {"reply": shown, "speech": speech, "screen": screen, "chunks": _voice_out(speech) if voice else [],
            "extra": extra, "actions": done, "private": CONV.private, "phone": phone_actions, "acts": acts}


@app.get("/api/conversations")
def conversations(project: str = ""):
    """project — id проекта (пусто/«none» — разговоры без проекта, «all» — все)."""
    project = (project or "").strip()
    if project == "all":
        items = CONV.list(2000)
    elif project in ("", "none"):
        items = CONV.list(2000, folder=CONV.dir)
    else:
        items = CONV.list(2000, folder=projects_store().dir_for(project))
    return {"items": items, "private": CONV.private,
            "current": {"id": CONV.current["id"], "project": CONV.current.get("project"),
                        "title": CONV.current.get("title", "")}}
