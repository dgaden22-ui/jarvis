# ----------------------------------------------------------------- мини-шар (mini_orb.py)
UI_STATE = {"mode": "idle", "level": 0.0, "mic_off": False, "text": "", "at": 0.0}
UI_CMDS: list[str] = []
ORB_SEEN = {"at": 0.0}     # когда мини-шар последний раз был на экране и спрашивал состояние


class UiStateIn(BaseModel):
    mode: str = "idle"
    level: float = 0.0
    mic_off: bool = False
    text: str = ""
    music_on: bool = False
    music_title: str = ""
    music_playing: bool = False


@app.post("/api/ui_state")
def ui_state_set(body: UiStateIn):
    """Окно Джарвиса сообщает, что оно делает; в ответ получает команды от мини-шара."""
    UI_STATE.update(mode=body.mode, level=max(0.0, min(1.5, body.level)), mic_off=body.mic_off,
                    text=body.text[:200], at=time.time())
    CORE.player.update(on=body.music_on, title=body.music_title[:120], playing=body.music_playing, ui_at=time.time())
    cmd = UI_CMDS.pop(0) if UI_CMDS else ""
    # orb: мини-шар сейчас виден — тогда окну есть смысл сообщать состояние часто
    return {"cmd": cmd, "orb": time.time() - ORB_SEEN["at"] < 3}


class MeetIn(BaseModel):
    text: str = ""


@app.post("/api/meeting/append")
def meeting_append(body: MeetIn):
    mod = PLUGINS.get("meeting")
    if mod:
        mod.append(body.text[:4000])
    return {"ok": bool(mod)}


@app.get("/api/ui_state")
def ui_state_get(v: int = 1):
    if v:
        ORB_SEEN["at"] = time.time()
    st = dict(UI_STATE)
    if time.time() - st["at"] > 6:           # окно Джарвиса не отвечает (закрыто)
        st.update(mode="idle", level=0.0, text="Окно Джарвиса закрыто — двойной клик, чтобы открыть")
    return st


class OverlayIn(BaseModel):
    cmd: str


@app.post("/api/overlay")
def overlay_cmd(body: OverlayIn):
    if body.cmd in ("ptt", "mic"):
        UI_CMDS[:] = (UI_CMDS + [body.cmd])[-3:]
    elif body.cmd == "open" and time.time() - UI_STATE["at"] > 6:
        open_ui(int(CONFIG.get("port", 8765)))
    return {"ok": True}


ORB_PROC: dict = {"p": None}
RESTART_RE = re.compile(r"^\s*(?:джарвис[\s,]+)?(?:(?:перезапустись|перезагрузись|перезапусти себя|перезагрузи себя)\b"
                        r"|(?:перезапустить|перезагрузить|перезапуск|перезагрузка)(?:ся|\s+себя)?\s*[.!]*\s*$)"
                        r"|^\s*(?:jarvis[\s,]+)?restart (?:yourself|jarvis)\s*[.!]*\s*$", re.I)


def restart_self(reason: str = "") -> str:
    """Перезапустить Джарвиса: новый процесс поднимется, как только старый освободит порт. Окно переподключится само."""
    import subprocess
    if agent.busy():
        return "Сейчас работает агент — перезапущусь, когда он закончит. Или скажите «агент, стоп»."

    def go():
        time.sleep(1.5)                                  # дать договорить «перезапускаюсь»
        print(f"[перезапуск] {reason or 'по просьбе'}")
        try:
            BRAIN._close_live()
        except Exception:  # noqa: BLE001
            pass
        if ORB_PROC.get("p"):
            try:
                ORB_PROC["p"].terminate()
            except Exception:  # noqa: BLE001
                pass
        exe = Path(sys.executable)
        args = [str(exe), str(ROOT / "server.py")] + [a for a in sys.argv[1:] if a != "--no-browser"] + ["--no-browser"]
        port = int(CONFIG.get("port", 8765))
        new_console = 0 if BACKGROUND else getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        helper = ("import socket, subprocess, time\n"
                  "for _ in range(80):\n"
                  "    s = socket.socket(); s.settimeout(0.3)\n"
                  f"    busy = s.connect_ex(('127.0.0.1', {port})) == 0; s.close()\n"
                  "    if not busy: break\n"
                  "    time.sleep(0.5)\n"
                  f"subprocess.Popen({args!r}, cwd={str(ROOT)!r}, creationflags={new_console})\n")
        pyw = exe.with_name("pythonw.exe")
        flags = 0
        if os.name == "nt":
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        subprocess.Popen([str(pyw if pyw.exists() else exe), "-c", helper], cwd=str(ROOT), creationflags=flags,
                         close_fds=True)
        os._exit(0)

    threading.Thread(target=go, daemon=True, name="restart").start()
    return lang_mode.tr(f"Перезапускаюсь, {CONFIG.get('user_title', 'сэр')}. Вернусь через несколько секунд.")


# ---------------------------------------------------------------- перезапуск: кнопка в окне и файл-заявка (11.12.2026)
BOOT_ID = f"{os.getpid()}-{time.time():.0f}"     # меняется при каждом запуске — окно по нему понимает, что пора обновиться
RESTART_FILE = ROOT / "data" / "restart.request"   # положили файл — Джарвис перезапустится сам (так делают обновления от Claude)


@app.get("/api/restart/boot")
def restart_boot():
    return {"boot": BOOT_ID}


@app.post("/api/restart")
def restart_api():
    if agent.busy():
        return {"ok": False, "boot": BOOT_ID,
                "msg": "Сейчас работает агент — перезапуск оборвёт его. Скажите «агент, стоп» и нажмите ещё раз."}
    return {"ok": True, "boot": BOOT_ID, "msg": restart_self("кнопка в окне")}


def _restart_file_loop():
    """Ждёт файл data/restart.request. Агент занят — подождём, пока закончит."""
    ready_at = 0.0
    while True:
        time.sleep(2)
        try:
            if not RESTART_FILE.exists() or agent.busy() or agent.PENDING:   # 22.12: и очередь пуста — иначе она пропадёт
                ready_at = 0.0
                continue
            ready_at = ready_at or time.time()
            if voice_busy() and time.time() - ready_at < 90:   # 28.12: итог агента и начатый ответ договариваем до конца
                continue
            reason = (RESTART_FILE.read_text(encoding="utf-8", errors="ignore").strip() or "заявка-файл")[:200]
            RESTART_FILE.unlink()
            restart_self(f"файл restart.request: {reason}")
            return
        except Exception as e:  # noqa: BLE001
            print(f"[перезапуск] файл-заявка: {e}")
            time.sleep(30)


def start_mini_orb(port: int):
    show = (CONFIG.get("mini_orb") or {}).get("show", "auto")
    if show == "off" or os.name != "nt":
        return
    import subprocess
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    exe = pyw if pyw.exists() else exe
    try:
        p = subprocess.Popen([str(exe), str(ROOT / "mini_orb.py"), str(port)], cwd=ROOT,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ORB_PROC["p"] = p
        import atexit
        atexit.register(p.terminate)
    except OSError as e:
        print(f"[мини-шар] не запустился: {e}")


@app.get("/api/events")
def events():
    """Интерфейс опрашивает этот адрес: здесь фразы, которые Джарвис должен сказать сам."""
    return {"events": CORE.events.pop_all()}


# ----------------------------------------------------------------- приложение на телефоне
import remote_link


@app.get("/api/remote/status")
def remote_status():
    st = remote_link.status()
    if st["online"]:
        try:
            st["devices"] = remote_link.relay_op("devices").get("items", [])
        except Exception:  # noqa: BLE001
            st["devices"] = []
    return st


@app.post("/api/remote/pair")
def remote_pair():
    """Одноразовый код для QR: приложение сканирует его и получает постоянный ключ."""
    if not remote_link.status()["online"]:
        return JSONResponse({"error": remote_link.status()["error"] or "нет связи с сервером"}, status_code=503)
    r = remote_link.relay_op("pair_create")
    payload = json.dumps({"jarvis": remote_link.url(), "code": r.get("code")}, ensure_ascii=False)
    return {"code": r.get("code"), "ttl": r.get("ttl"), "url": remote_link.url(), "qr": payload}


@app.post("/api/remote/revoke")
def remote_revoke(body: IdIn):
    return remote_link.relay_op("revoke", device_id=body.id)


# ----------------------------- свой чат у телефона (18.12.2026): телефон называет чат в каждом вопросе
PHONE_CHAT_LOCK = threading.Lock()


def _conv_return(prev: dict, was_private: bool, prev_chat: dict):
    """Вернуть компьютеру чат, который был открыт до вопроса с телефона."""
    back = CONV.switch(prev["id"])
    if back:
        BRAIN.restore(back.get("session_id"), back.get("messages", []))
    else:
        # на компьютере был новый, ещё пустой чат (файла у него нет) — возвращаем его же, с тем же id
        # (по id окно узнаёт «Новый чат», открытый кнопкой: CONV.blank_id)
        with CONV.lock:
            CONV.current = prev_chat
            CONV.current_folder = prev.get("folder")
            CONV.pointer.write_text(prev_chat["id"], encoding="utf-8")
        BRAIN.restore(prev_chat.get("session_id"), prev_chat.get("messages", []))
    CONV.private = was_private
    BRAIN.warmup()


def phone_in_chat(cid: str, fn):
    """Выполнить вопрос с телефона в чате cid. Если на компьютере открыт другой чат, на время ответа мозг
    переходит в чат телефона и потом возвращается: окно на компьютере свой чат не меняет."""
    cid = str(cid or "")
    if not cid or cid == CONV.current["id"]:
        with chat_turn():                  # окно не сменит чат посреди этого ответа
            return fn()
    with PHONE_CHAT_LOCK:
        if cid == CONV.current["id"]:
            return fn()
        prev, was_private, prev_chat = CONV.mark(), CONV.private, CONV.current
        c = CONV.switch(cid)
        if not c:
            raise ValueError("чат не найден — начните новый")
        BRAIN.restore(c.get("session_id"), c.get("messages", []))
        print(f"[телефон] вопрос в свой чат: {c.get('title') or cid}")
        try:
            return fn()
        finally:
            if CONV.current["id"] == cid:      # на компьютере за это время сами не открыли другой чат
                try:
                    _conv_return(prev, was_private, prev_chat)
                except Exception as e:  # noqa: BLE001
                    print(f"[телефон] не вернул чат компьютера: {e!r}")


def _chat_wait(cid: str, after: int, seconds: float):
    """Подождать (не дольше seconds), пока в чате появится сообщение с номером больше after."""
    end = time.time() + seconds
    path, stamp = None, 0
    while time.time() < end:
        try:
            if CONV.current.get("id") == cid:
                if len(CONV.current.get("messages", [])) > after + 1:
                    return
            elif path is None:
                folder, c = CONV.find(cid)
                if not c or len(c.get("messages", [])) > after + 1:
                    return
                path = Path(folder) / f"{cid}.json"
                stamp = path.stat().st_mtime_ns
            elif path.stat().st_mtime_ns != stamp:   # файл чата изменился — в нём что-то новое
                return
        except OSError:
            return
        time.sleep(0.5)


def _phone_msg(idx: int, m: dict) -> dict:
    """Одно сообщение чата для приложения: files — фото и файлы, acts — ответ что-то сделал (22.12.2026)."""
    v = {"idx": idx, "me": m.get("role") == "user", "text": str(m.get("text") or "")[:6000], "ts": m.get("ts")}
    return {**v, **{k: m[k] for k in ("files", "acts") if m.get(k)}}


def _chat_view(c: dict) -> dict:
    allm = c.get("messages", [])
    first = max(len(allm) - 150, 0)
    msgs = [_phone_msg(first + i, m) for i, m in enumerate(allm[first:])]
    return {"id": c["id"], "title": c.get("title") or "Без названия", "project": c.get("project"),
            "total": len(allm), "messages": msgs}


# ----------------------------- чаты для приложения на телефоне (шторка слева): тот же список, что в окне
def phone_chats(op: str, p: dict) -> dict:
    """op: list — проекты и чаты; open — открыть чат (он же станет текущим и в окне; с peek — только прочитать);
    new — новый чат (с keep — создать его, не трогая чат компьютера); since — дочитать новое (wait — подождать его)."""
    store = projects_store()
    if op == "list":
        projects = [{"id": x.get("id"), "name": x.get("name") or "Проект"} for x in store.list()]
        items = [{k: c.get(k) for k in ("id", "title", "updated", "count", "project")} for c in CONV.list(300)]
        return {"projects": projects, "items": items, "current": CONV.current["id"],
                "current_project": CONV.current.get("project")}
    if op == "open" and p.get("peek"):
        # только прочитать чат: на компьютере остаётся открыт свой
        cid = str(p.get("id") or "")
        c = CONV.current if CONV.current.get("id") == cid else None
        if c is None:
            _, c = CONV.find(cid)
        if not c:
            raise ValueError("чат не найден")
        return _chat_view(c)
    if op == "open":
        cid = str(p.get("id") or "")
        c = CONV.switch(cid)
        if not c:
            raise ValueError("чат не найден")
        BRAIN.restore(c.get("session_id"), c.get("messages", []))
        BRAIN.warmup()
        CORE.events.push({"type": "chat"})
        print(f"[телефон] открыл чат: {c.get('title')}")
        allm = c.get("messages", [])
        first = max(len(allm) - 150, 0)
        msgs = [_phone_msg(first + i, m) for i, m in enumerate(allm[first:])]
        return {"id": c["id"], "title": c.get("title") or "Без названия", "project": c.get("project"),
                "total": len(allm), "messages": msgs}
    if op in ("since", "current"):
        # Дочитать новое без смены текущего чата: since {id, after} → сообщения с номером > after (номер с 0).
        # current → какой чат сейчас текущий на ПК и сколько в нём сообщений.
        cid = str(p.get("id") or "") if op == "since" else CONV.current["id"]
        waited = False
        if op == "since" and p.get("wait"):
            # приложение ждёт новое сообщение одним долгим запросом вместо опроса раз в 7 секунд
            waited = True
            try:
                _chat_wait(cid, int(p.get("after", -1)), min(25.0, max(0.0, float(p.get("wait") or 0))))
            except (TypeError, ValueError):
                pass
        c = CONV.current if CONV.current.get("id") == cid else None
        if c is None:
            try:
                _, c = CONV.find(cid)
            except Exception:  # noqa: BLE001
                c = None
        if not c:
            raise ValueError("чат не найден")
        allm = c.get("messages", [])
        if op == "current":
            return {"id": c["id"], "title": c.get("title") or "Без названия", "total": len(allm),
                    "project": c.get("project"), "updated": c.get("updated")}
        try:
            after = int(p.get("after", -1))
        except (TypeError, ValueError):
            after = -1
        start = max(after + 1, 0)
        if start > len(allm):                      # на телефоне больше, чем в чате (чат пересоздан) — отдать хвост заново
            start = max(len(allm) - 150, 0)
        part = allm[start:start + 300]
        return {"id": c["id"], "total": len(allm), "reset": start != max(after + 1, 0), "waited": waited,
                "messages": [_phone_msg(start + i, m) for i, m in enumerate(part)]}
    if op == "new" and p.get("keep"):
        # чат для телефона: создаём файл чата и сразу возвращаем компьютеру его чат
        pid = str(p.get("project") or "")
        with PHONE_CHAT_LOCK:
            prev, was_private, prev_chat = CONV.mark(), CONV.private, CONV.current
            try:
                CONV.current_folder = store.dir_for(pid) if pid and store.get(pid) else None
                CONV.new()
                c = CONV.current
                c["source"] = "phone"
                folder = Path(CONV.current_folder) if CONV.current_folder else CONV.dir
                folder.mkdir(parents=True, exist_ok=True)
                safe_io.write_text(folder / f"{c['id']}.json", json.dumps(c, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
                out = {"id": c["id"], "project": c.get("project")}
            finally:
                _conv_return(prev, was_private, prev_chat)
        CORE.events.push({"type": "chat"})
        return out
    if op == "new":
        pid = str(p.get("project") or "")
        if pid and store.get(pid):
            CONV.current_folder = store.dir_for(pid)
        else:
            CONV.current_folder = None
        BRAIN.reset()
        CONV.new()
        CONV.current["source"] = "phone"            # в списке чатов — значок 📱
        BRAIN.warmup()
        CORE.events.push({"type": "chat"})
        return {"id": CONV.current["id"], "project": CONV.current.get("project")}
    raise ValueError("неизвестная команда")


@app.post("/api/reset")
def reset():
    BRAIN.reset()
    CONV.new()
    CONV.blank_id = CONV.current["id"]      # 18.12: «Новый чат» по кнопке — пустой экран, без ленты прошлого
    BRAIN.warmup()
    return {"ok": True}
