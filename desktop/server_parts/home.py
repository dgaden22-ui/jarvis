# ---------- расширение «Джарвис для Chrome» (chrome_bridge.py, 25.11.2026): агент в настоящем Chrome
import chrome_bridge
chrome_bridge.register(app)

# ---------- MCP-серверы (mcp_hub.py, 26.11.2026): готовые плагины по стандарту MCP; настройка — кнопка «MCP» в окне
try:
    import mcp_hub
    mcp_hub.register(app)
except Exception as _e:  # noqa: BLE001
    print(f"[mcp] не запустился: {_e}")

# ---------- карточка «Настроение» в Сводке (mood_core.py, 01.12.2026): статистика эмоций по лицу, локально
try:
    import mood_core
    mood_core.register(app)
except Exception as _e:  # noqa: BLE001
    print(f"[настроение] не запустилось: {_e}")


# ---------- окно «Календарь»: события за период, добавить, изменить, удалить (23.11.2026)
class CalEventIn(BaseModel):
    id: str = ""
    cal_id: str = ""
    orig: str = ""                 # исходное начало события (ISO) — по нему мост находит событие
    recurring: bool = False
    title: str | None = None
    where: str | None = None
    date: str = ""                 # ГГГГ-ММ-ДД
    start: str = ""                # ЧЧ:ММ
    end: str = ""                  # ЧЧ:ММ
    all_day: bool = False
    fam: bool | None = None        # семейное (наша пометка, data/calendar_marks.json)
    remind: int | None = None      # за сколько минут напомнить; 0 — не напоминать
    repeat: str = ""               # day | week | month | year
    scope: str = ""                # удаление повторяющегося: one | series


def _cal_mod():
    mod = PLUGINS.get("calendar")
    if not mod or not mod.configured():
        return None
    return mod


def _cal_when(body: CalEventIn):
    """(day, start, end): day — для события на весь день, start/end — для события со временем."""
    from datetime import date as _d, datetime as _dt, timedelta as _td
    d = _d.fromisoformat(body.date.strip()[:10])
    if body.all_day:
        return d, None, None
    tz = _dt.now().astimezone().tzinfo
    h1, m1 = [int(x) for x in body.start.split(":")[:2]]
    st = _dt(d.year, d.month, d.day, h1, m1, tzinfo=tz)
    if body.end:
        h2, m2 = [int(x) for x in body.end.split(":")[:2]]
        en = _dt(d.year, d.month, d.day, h2, m2, tzinfo=tz)
        if en <= st:                       # закончилось после полуночи
            en += _td(days=1)
    else:
        en = st + _td(hours=1)
    return None, st, en


def _cal_done():
    SLOW.kick("calendar")
    return {"ok": True}


@app.get("/api/calendar/range")
def calendar_range(start: str, end: str, force: int = 0):
    mod = _cal_mod()
    if not mod:
        return {"items": None}
    from datetime import date as _d
    try:
        d1, d2 = _d.fromisoformat(start[:10]), _d.fromisoformat(end[:10])
        if (d2 - d1).days > 62:
            return JSONResponse({"error": "слишком большой период"}, status_code=400)
        if force:                       # кнопка «Обновить»: сразу перечитать из Google
            mod.sync()
        return {"items": mod.range_events(d1, d2), **mod.state()}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": mod.error_text(e)}, status_code=502)


@app.post("/api/calendar/add")
def calendar_add(body: CalEventIn):
    mod = _cal_mod()
    if not mod:
        return JSONResponse({"error": "Google Календарь не подключён."}, status_code=400)
    try:
        day, st, en = _cal_when(body)
        title = (body.title or "").strip() or "Событие"
        if day:
            mod.add_event(day.isoformat(), title, 60, body.where or "", repeat=body.repeat, fam=bool(body.fam), remind=body.remind)
        else:
            mins = max(5, int((en - st).total_seconds() // 60))
            mod.add_event(st.strftime("%Y-%m-%d %H:%M"), title, mins, body.where or "", repeat=body.repeat, fam=bool(body.fam), remind=body.remind)
        return _cal_done()
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": mod.error_text(e)}, status_code=502)


@app.post("/api/calendar/update")
def calendar_update(body: CalEventIn):
    mod = _cal_mod()
    if not mod:
        return JSONResponse({"error": "Google Календарь не подключён."}, status_code=400)
    try:
        ref = {"id": body.id, "cal_id": body.cal_id, "orig": body.orig, "recurring": body.recurring}
        day = st = en = None
        if body.date:
            day, st, en = _cal_when(body)
        if body.title is not None or body.where is not None or body.date:
            mod.update_event(ref, title=body.title, where=body.where, start=st, end=en, day=day)
        if body.fam is not None or body.remind is not None:
            mod.set_mark(body.id, fam=body.fam, remind=body.remind)
        return _cal_done()
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": mod.error_text(e)}, status_code=502)


@app.post("/api/calendar/delete")
def calendar_delete(body: CalEventIn):
    mod = _cal_mod()
    if not mod:
        return JSONResponse({"error": "Google Календарь не подключён."}, status_code=400)
    try:
        mod.delete_ref({"id": body.id, "cal_id": body.cal_id, "orig": body.orig, "recurring": body.recurring}, body.scope)
        return _cal_done()
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": mod.error_text(e)}, status_code=502)


# ---------- «Сводка» в правой колонке: клиника сегодня, VPN-сервер, Synology, компьютер
SUMMARY: dict = {"clinic": None, "vpn": None, "nas": None, "pc": None, "err": {}, "at": {}}
_SUM_BUSY: set = set()
SUM_EVERY = 300          # секунд — не чаще (VPN и Synology не дёргаем лишний раз)
CLINIC_EVERY = 1200      # 1С — раз в 20 минут и только в часы работы клиники (config.json → "summary")


def _clinic_hours() -> bool:
    """Будни 8:00–21:00, суббота и воскресенье 9:00–18:00 (можно поменять в config.json → "summary")."""
    c = CONFIG.get("summary") or {}
    t = time.localtime()
    if t.tm_wday >= 5:
        return int(c.get("weekend_from", 9)) <= t.tm_hour < int(c.get("weekend_to", 18))
    return int(c.get("clinic_from", 8)) <= t.tm_hour < int(c.get("clinic_to", 21))


def _sum_clinic(date: str = ""):
    import remote_link
    d = remote_link.m_clinic_day({"date": date} if date else {})
    docs = [{"name": r.get("name"), "revenue": r.get("revenue"), "n": r.get("n"), "visits": r.get("visits"), "free": r.get("free")}
            for r in d.get("doctors") or [] if r.get("revenue") or r.get("n")]
    fill, sched = d.get("fill"), sum(r.get("sched") or 0 for r in d.get("doctors") or [])
    if fill is None and sched:                         # будущий день: занято часов / часов в графике
        fill = round(sum(r.get("booked") or 0 for r in d["doctors"]) / sched, 3)
    return {"date": d.get("date"), "revenue": d.get("revenue"), "visits": d.get("visits"),
            "first": d.get("first") if d.get("first") is not None else d.get("first_total"),
            "booked": d.get("booked_total"), "noshow": d.get("noshow"), "cancel": d.get("cancel"),
            "avg_check": d.get("avg_check"), "fill": fill, "doctors": docs[:12]}


@app.get("/api/clinic/day")
def clinic_day_get(date: str = ""):
    """Цифры клиники за любой день (раздел «Клиника», 23.12.2026)."""
    try:
        return {**_sum_clinic(date), "at": time.time()}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)[:200]}, status_code=502)


def _sum_vpn():
    mod = PLUGINS.get("vpn")
    if not mod or not mod.configured():
        return {"configured": False}
    d = mod.status_data()
    sy, co = d.get("system") or {}, d.get("core") or {}
    mem = round(100 * float(sy.get("mem_used", 0)) / float(sy["mem_total"])) if sy.get("mem_total") else None
    return {"configured": True, "ok": co.get("started") is not False, "online": sy.get("online_users"),
            "active": sy.get("users_active"), "total": sy.get("total_user"),
            "cpu": round(float(sy["cpu_usage"])) if sy.get("cpu_usage") is not None else None, "mem": mem}


def _sum_nas():
    mod = PLUGINS.get("nas")
    if not mod or not mod.configured():
        return {"configured": False}
    d = mod.collect()
    last = [b for b in d.get("backups") or []]
    return {"configured": True, "model": d.get("model"), "temp": d.get("temp"), "cpu": d.get("cpu"),
            "ram": d.get("ram"), "volumes": d.get("volumes") or [],
            "backups": [{"name": b.get("name"), "last": b.get("last_time"), "result": b.get("last_result"),
                         "next": b.get("next_time")} for b in last][:4],
            "problems": d.get("problems") or []}


def _sum_pc():
    import shutil
    out = {}
    try:
        u = shutil.disk_usage("C:\\" if os.name == "nt" else "/")
        out["disk_free_gb"] = round(u.free / 1024 ** 3)
        out["disk_pct"] = round(100 * u.used / u.total)
    except OSError:
        pass
    out["voice"] = voice_label()
    try:
        import remote_link as _rl
        out["relay"] = bool(_rl.S.get("online"))
    except Exception:  # noqa: BLE001
        pass
    try:
        import agent as _ag
        j = _ag.busy()
        out["agent"] = j["task"][:80] if j else ""
    except Exception:  # noqa: BLE001
        pass
    return out


_SUM_FN = {"clinic": _sum_clinic, "vpn": _sum_vpn, "nas": _sum_nas, "pc": _sum_pc}


def _sum_refresh(key: str):
    try:
        SUMMARY[key] = _SUM_FN[key]()
        SUMMARY["err"].pop(key, None)
    except Exception as e:  # noqa: BLE001
        SUMMARY["err"][key] = str(e)[:200]
    SUMMARY["at"][key] = time.time()
    _SUM_BUSY.discard(key)


@app.get("/api/summary")
def summary_get(force: int = 0):
    for key in _SUM_FN:
        every = 60 if key == "pc" else CLINIC_EVERY if key == "clinic" else SUM_EVERY
        stale = time.time() - SUMMARY["at"].get(key, 0) > every
        if key == "clinic" and stale and not force and not _clinic_hours() \
                and (SUMMARY["clinic"] or {}).get("date") == time.strftime("%Y-%m-%d"):      # после полуночи — уже новый день
            stale = False                          # ночью и вне часов работы 1С не трогаем — показываем последнее
        if (stale or force) and key not in _SUM_BUSY:
            _SUM_BUSY.add(key)
            threading.Thread(target=_sum_refresh, args=(key,), daemon=True).start()
    return {**SUMMARY, "busy": sorted(_SUM_BUSY), "now": time.time()}


CAM_URL = "http://127.0.0.1:8766"     # скрипты камеры (camera/common.py, режим --embed) отдают кадры здесь


@app.get("/api/camera/state")
def camera_state():
    try:
        r = httpx.get(CAM_URL + "/state", timeout=0.6, trust_env=False)
        return r.json()
    except Exception:  # noqa: BLE001
        return {"on": False}


@app.get("/api/camera/stream")
def camera_stream():
    """Видео с камеры для окошка в окне Джарвиса (MJPEG через сервер — работает и со второго компьютера)."""
    def gen():
        try:
            with httpx.stream("GET", CAM_URL + "/stream", timeout=httpx.Timeout(5, read=10), trust_env=False) as r:
                for chunk in r.iter_bytes():
                    yield chunk
        except Exception:  # noqa: BLE001
            return
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store"})
