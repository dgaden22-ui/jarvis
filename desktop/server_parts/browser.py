# ---------- встроенный браузер (browser_core.py, 23.11.2026): кадры и ввод — по /ws/browser
import browser_core
import atexit

BRW = browser_core.BR


def _brw_close():
    try:
        if BRW.running:
            BRW.call(BRW._close_ctx(), 10)
    except Exception:  # noqa: BLE001
        pass


atexit.register(_brw_close)


class BrowserIn(BaseModel):
    on: bool | None = None
    engine: str = ""
    dark: bool | None = None
    task: str = ""
    name: str = ""
    args: dict = {}
    id: str = ""
    yes: bool = False
    value: str = ""


@app.get("/api/browser/state")
def browser_state():
    out = {"visible": BRW.visible, "running": BRW.running, "error": BRW.error, **browser_core.settings()}
    busy = agent.busy()
    out["agent"] = ({"browser": bool(busy.get("browser")), "steps": busy.get("steps", [])[-1:], "engine": busy.get("engine")}
                    if busy else None)
    return out


@app.post("/api/browser/show")
def browser_show(body: BrowserIn):
    BRW.visible = bool(body.on)            # Edge запускает само окно, когда подключится (/ws/browser)
    return {"ok": True, "visible": BRW.visible}


@app.post("/api/browser/settings")
def browser_settings(body: BrowserIn):
    if body.engine and not browser_core.set_engine(body.engine):
        return JSONResponse({"error": "нет такого агента"}, status_code=400)
    if body.dark is not None:
        BRW.submit(BRW.set_dark(body.dark))
    return {"ok": True, **browser_core.settings()}


@app.post("/api/browser/task")
def browser_task(body: BrowserIn):
    """Задание браузеру из поля в окне браузера — это сам пользователь."""
    if not body.task.strip():
        return JSONResponse({"error": "пустое задание"}, status_code=400)
    agent.allow(True, "окно")
    r = run_action("browser", "task | " + body.task.strip())
    return {"ok": True, "say": r if isinstance(r, str) else ""}


@app.post("/api/browser/tool")
def browser_tool(body: BrowserIn, request: Request):
    """Для MCP-моста Claude Code (tools/browser_mcp.py) — только с этого компьютера."""
    if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost"):
        return JSONResponse({"error": "только локально"}, status_code=403)
    try:
        return browser_core.tool_sync(body.name, body.args or {}, agent=True, timeout=190)
    except Exception as e:  # noqa: BLE001
        return {"text": f"Ошибка браузера: {e}", "error": True}


class BookmarkIn(BaseModel):
    action: str = ""          # add | remove | import | move
    url: str = ""
    title: str = ""
    to: int = -1


@app.get("/api/browser/bookmarks")
def browser_bookmarks():
    return {"items": browser_core.bookmarks()}


@app.post("/api/browser/bookmarks")
def browser_bookmarks_do(body: BookmarkIn):
    items = browser_core.bookmarks()
    say = ""
    if body.action == "add" and body.url:
        if not any(b["url"] == body.url for b in items):
            items.append({"title": (body.title or body.url)[:60], "url": body.url})
        browser_core.set_bookmarks(items)
    elif body.action == "remove":
        browser_core.set_bookmarks([b for b in items if b["url"] != body.url])
    elif body.action == "rename" and body.url:
        browser_core.set_bookmarks([dict(b, title=body.title[:60]) if b["url"] == body.url else b for b in items])
    elif body.action == "move" and body.url and body.to >= 0:
        b = next((x for x in items if x["url"] == body.url), None)
        if b:
            items.remove(b)
            items.insert(min(body.to, len(items)), b)
            browser_core.set_bookmarks(items)
    elif body.action == "import":
        n = browser_core.import_bookmarks()
        say = f"Добавил закладок: {n}." if n else "Новых закладок в Chrome/Edge не нашёл."
    return {"ok": True, "say": say, "items": browser_core.bookmarks()}


@app.get("/api/browser/history")
def browser_history(q: str = "", limit: int = 300):
    """История встроенного браузера (j60)."""
    return {"items": browser_core.history(q, max(1, min(int(limit), 2000)))}


class HistoryIn(BaseModel):
    action: str = ""          # remove | clear
    url: str = ""
    since: float = 0.0        # clear: удалить начиная с этого времени (0 — всё)


@app.post("/api/browser/history")
def browser_history_do(body: HistoryIn):
    if body.action == "remove" and body.url:
        n = browser_core.history_remove(url=body.url)
    elif body.action == "clear":
        n = browser_core.history_remove(since=body.since)
    else:
        return JSONResponse({"error": "нет такого действия"}, status_code=400)
    return {"ok": True, "removed": n}


@app.post("/api/browser/stop")
def browser_stop():
    return {"ok": True, "say": "Остановил агента." if agent.stop() else "Агент сейчас ничего не делает."}


@app.post("/api/browser/answer")
def browser_answer(body: BrowserIn):
    return {"ok": BRW.answer(body.id, body.yes, body.value) if BRW.loop else False}


_BR_OPEN: set = set()                      # окна, где браузер сейчас открыт
_BR_ACTIVE = {"cid": None, "t": 0.0}       # окно, в котором пользователь последним работал в браузере


chat_sync.register(app)


@app.websocket("/ws/browser")
async def browser_ws(ws: WebSocket):
    await ws.accept()
    last_f, last_m, last_st, last_e = -1, -1, "", BRW.ev_seq
    viewer = False
    cid = id(ws)
    my_size: dict = {}

    async def apply_size(m: dict):
        await BRW.acall(BRW.resize(m.get("w", 1100), m.get("h", 760), m.get("dpr", 1),
                                   int(m.get("cw") or 0), int(m.get("ch") or 0)), 120)

    def others_active() -> bool:
        """Другое открытое окно работало с браузером последним — его размер не сбиваем, иначе там картинка другой формы.
        Перейти к этому окну: фокус или любое движение мыши над страницей."""
        return _BR_ACTIVE["cid"] != cid and _BR_ACTIVE["cid"] in _BR_OPEN

    async def reader():
        nonlocal viewer
        while True:
            m = await ws.receive_json()
            t = m.get("t")
            if t != "size":
                if _BR_ACTIVE["cid"] != cid and my_size:          # пользователь перешёл в это окно — страница под него
                    _BR_ACTIVE.update(cid=cid, t=time.time())
                    try:
                        await apply_size(my_size)
                    except Exception:  # noqa: BLE001
                        pass
                _BR_ACTIVE.update(cid=cid, t=time.time())
            if t == "size":
                my_size.clear()
                my_size.update(m)
                if m.get("focus"):                                  # окно в фокусе — оно и главное
                    _BR_ACTIVE.update(cid=cid, t=time.time())
                if not viewer:
                    viewer = True
                    _BR_OPEN.add(cid)
                    await BRW.acall(BRW.viewer(1), 10)
                BRW.visible = True
                if others_active() and BRW.running:
                    continue
                try:
                    await apply_size(m)
                    if not BRW.running:
                        await BRW.acall(BRW.ensure(), 120)
                    if BRW.page and BRW.page.url == "about:blank":
                        await BRW.acall(BRW.open(""), 60)
                    else:
                        await BRW.acall(BRW._cast(False), 30)
                except Exception as e:  # noqa: BLE001
                    print(f"[браузер] запуск: {e}")
                    await ws.send_text(json.dumps({"meta": {"error": BRW.error or f"Браузер не запустился: {e}",
                                                            "running": False}}, ensure_ascii=False))
            else:
                BRW.queue_input(m)

    task = asyncio.create_task(reader())
    # 31.12: кадр отправляем сразу, как он готов (раньше — опрос раз в 12–16 мс: видео шло неровно)
    loop, fresh = asyncio.get_running_loop(), asyncio.Event()

    def on_fresh():
        loop.call_soon_threadsafe(fresh.set)
    BRW.frame_cbs.add(on_fresh)
    st_t = 0.0
    try:
        while not task.done():
            if BRW.frame_seq != last_f and BRW.frame:
                last_f = BRW.frame_seq
                await ws.send_bytes(BRW.frame)
            if BRW.running and (BRW.meta_seq != last_m or time.time() - st_t > 1.2):
                last_m, st_t = BRW.meta_seq, time.time()
                try:
                    st = await BRW.acall(BRW.state(), 5)
                    sig = json.dumps(st, ensure_ascii=False, sort_keys=True)
                    if sig != last_st:
                        last_st = sig
                        await ws.send_text(json.dumps({"meta": st}, ensure_ascii=False))
                except Exception:  # noqa: BLE001
                    pass
            for seq, d in list(BRW.events):
                if seq > last_e:
                    last_e = seq
                    await ws.send_text(json.dumps(d, ensure_ascii=False))
            try:
                await asyncio.wait_for(fresh.wait(), 0.03)
            except asyncio.TimeoutError:
                pass
            fresh.clear()
        task.result()
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception as e:  # noqa: BLE001
        print(f"[браузер] ws: {e}")
    finally:
        task.cancel()
        BRW.frame_cbs.discard(on_fresh)
        _BR_OPEN.discard(cid)
        if viewer:
            BRW.submit(BRW.viewer(-1))
