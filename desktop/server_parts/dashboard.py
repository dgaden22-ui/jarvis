# ----------------------------------------------------------------- панель окна: погода, дела, музыка
class _Slow:
    """Медленные сведения (погода, Телеграм, YouGile) обновляются в фоне, окно получает готовое."""

    def __init__(self):
        self.data = {"weather": None, "telegram": None, "yougile": None, "home": None, "calendar": None}
        self.when = {"weather": 0.0, "telegram": 0.0, "yougile": 0.0, "home": 0.0, "calendar": 0.0}
        self.ttl = {"weather": 900, "telegram": 120, "yougile": 180, "home": 30, "calendar": 120}
        self.err = {"weather": False, "telegram": False, "yougile": False, "home": False, "calendar": False}
        self.lock = threading.Lock()
        self.running = False

    def kick(self, force: str = ""):
        if force:
            self.when[force] = 0.0
        with self.lock:
            if self.running:
                return
            self.running = True
        threading.Thread(target=self._refresh, daemon=True).start()

    def _refresh(self):
        try:
            for name, fn in (("home", _dash_home), ("calendar", _dash_calendar), ("weather", _dash_weather),
                             ("telegram", _dash_telegram), ("yougile", _dash_yougile)):
                if time.time() - self.when[name] < self.ttl[name]:
                    continue
                try:
                    self.data[name] = fn()
                    self.err[name] = False
                except Exception as e:  # noqa: BLE001
                    self.err[name] = True
                    print(f"[окно] {name}: {e}")
                self.when[name] = time.time()
        finally:
            self.running = False


SLOW = _Slow()


def _dash_weather():
    mod = PLUGINS.get("weather")
    return mod.brief(CONFIG) if mod and hasattr(mod, "brief") else None


def _dash_telegram():
    mod = PLUGINS.get("telegram")
    if not mod or not mod._creds():
        return None

    async def go(client):
        chats, total = [], 0
        async for d in client.iter_dialogs(limit=150):
            if d.unread_count and not getattr(d, "archived", False):
                total += d.unread_count
                chats.append({"name": d.name, "count": d.unread_count})
        return {"total": total, "chats": chats[:5]}

    try:
        return mod._run(go)
    except mod.NotSetup:
        return None


def _dash_yougile():
    mod = PLUGINS.get("yougile")
    if not mod:
        return None
    try:
        mod._key()
        mod._settings()
    except Exception:  # noqa: BLE001
        return None          # YouGile не подключён
    from datetime import datetime as _dt
    end = _dt.combine(_dt.now().date(), _dt.max.time()).timestamp() * 1000
    items = [t for t, _c in mod._open_tasks() if (t.get("deadline") or {}).get("deadline")
             and t["deadline"]["deadline"] <= end]
    items.sort(key=lambda t: t["deadline"]["deadline"])
    return {"tasks": [{"id": t.get("id", ""), "title": t.get("title", ""), "when": mod._deadline_text(t),
                       "late": "просроч" in mod._deadline_text(t)} for t in items[:8]],
            "total": len(items)}


DEVICE_KIND = {"light": "light", "socket": "socket", "switch": "socket", "thermostat.ac": "ac", "thermostat": "ac",
               "sensor": "sensor", "media_device.tv": "tv", "media_device": "media", "humidifier": "humidifier",
               "purifier": "humidifier", "vacuum_cleaner": "vacuum", "openable": "openable", "kettle": "kettle"}


def _dash_home():
    """Устройства и сценарии «Дома с Алисой» для плиток окна (None — умный дом не подключён)."""
    mod = PLUGINS.get("smart_home")
    if not mod:
        return None
    try:
        mod._token()
    except Exception:  # noqa: BLE001
        return None
    info = mod._info(fresh=True)
    rooms = {r["id"]: r.get("name", "") for r in info.get("rooms", [])}
    devs = []
    for d in info.get("devices", []):
        t = d.get("type", "").replace("devices.types.", "")
        if t.startswith("smart_speaker"):
            continue                                  # колонки — через сценарии
        kind = next((v for k, v in DEVICE_KIND.items() if t.startswith(k)), "other")
        on, bright, extra = None, None, []
        for c in d.get("capabilities", []):
            st = c.get("state") or {}
            if c.get("type", "").endswith("on_off"):
                on = bool(st.get("value")) if "value" in st else None
            if c.get("type", "").endswith("range") and st.get("instance") == "brightness":
                bright = st.get("value")
            if c.get("type", "").endswith("range") and st.get("instance") == "temperature":
                extra.append(f"{st.get('value')}°")
        for pr in d.get("properties", []):
            st = pr.get("state") or {}
            if "value" in st and st.get("instance") in ("temperature", "humidity"):
                extra.append(f"{st['value']}{'°' if st['instance'] == 'temperature' else '%'}")
        devs.append({"id": d["id"], "name": d.get("name", ""), "room": rooms.get(d.get("room"), ""),
                     "kind": kind, "on": on, "brightness": bright, "extra": " · ".join(extra),
                     "can_toggle": on is not None})
    return {"devices": devs[:40], "scenarios": [x["name"] for x in info.get("scenarios", [])][:24]}


def _dash_calendar():
    mod = PLUGINS.get("calendar")
    if not mod or not mod.configured():
        return None
    return mod.brief()


def _dash_tvs():
    mod = PLUGINS.get("tv")
    if not mod:
        return None
    try:
        return [{"room": t.get("room") or t.get("name") or "телевизор", "name": t.get("name", "")} for t in mod.tvs()]
    except Exception:  # noqa: BLE001
        return None


NOTES_FILE = Path.home() / "Documents" / "Заметки Джарвиса.txt"


def _dash_notes() -> list[dict]:
    try:
        lines = [ln for ln in NOTES_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        return []
    out = []
    for i, ln in enumerate(lines):
        when, _, text = ln.partition(" — ")
        out.append({"i": i, "when": when if text else "", "text": text or ln})
    return out[-8:][::-1]


def _dash_status() -> dict:
    """Точки состояния в окне: ok — работает, err — ошибка, off — не подключено."""
    def st(name, configured):
        if not configured:
            return "off"
        return "err" if SLOW.err.get(name) else "ok"
    tg = PLUGINS.get("telegram")
    yg = PLUGINS.get("yougile")
    return {
        "brain": "ok" if BRAIN.mode != "none" else "err",
        "voice": "ok" if (PROVIDER == "browser" or edge_tts is not None or ELEVEN_KEY) else "err",
        "home": st("home", SLOW.data["home"] is not None or SLOW.err["home"]),
        "tv": "ok" if _dash_tvs() else "off",
        "calendar": st("calendar", SLOW.data["calendar"] is not None or SLOW.err["calendar"]),
        "yougile": st("yougile", SLOW.data["yougile"] is not None or SLOW.err["yougile"]),
        "telegram": st("telegram", bool(tg and tg._creds() and (ROOT / "data" / "telegram.session").exists())),
    }


def _dash_meeting():
    mod = PLUGINS.get("meeting")
    return mod.status() if mod else None


def _dash_reminders() -> list[dict]:
    out = []
    for r in CORE.reminders.items:
        text = r.get("text", "")
        kind = "reminder"
        if r.get("wake"):
            names = getattr(PLUGINS.get("wake"), "ACTION_NAMES", {})
            act = (r.get("action") or "").split(":")[0].strip()
            kind, text = "wake", "Будильник компьютера" + (f", потом {names.get(act, act)}" if act else "")
        elif text.startswith("[") and "] " in text:
            kind, text = "service", text.split("] ", 1)[1]
        elif text.startswith("таймер"):
            kind = "timer"
            text = text.replace(" истёк", "").replace("таймер на", "Таймер")
        out.append({"id": r["id"], "due": r["due"], "text": text, "kind": kind})
    return sorted(out, key=lambda x: x["due"])[:12]


def _dash_music():
    try:                                      # Яндекс Музыка играет в колонках (yamusic.py)
        import yamusic
        st = yamusic.PLAYER.status()
        if st["on"]:
            return {"on": True, "title": st["title"] or "Яндекс Музыка", "playing": st["playing"]}
    except Exception:  # noqa: BLE001
        pass
    pl = CORE.player
    if pl.get("on") and time.time() - pl.get("ui_at", 0) < 8:
        return {"on": True, "title": pl.get("title", ""), "embedded": True, "playing": pl.get("playing", False)}
    mod = PLUGINS.get("music")
    if not mod:
        return None
    try:
        wins = mod._music_windows()
    except Exception:  # noqa: BLE001
        wins = []
    if not wins:
        return {"on": False, "title": ""}
    title = re.sub(r"\s*[-–—]\s*YouTube Music$", "", wins[0][1]).strip()
    return {"on": True, "title": "" if title == "YouTube Music" else title}


def _dash_settings():
    """Настройки для окна: те же значения, что отдаёт GET /api/settings (без сети, быстро)."""
    try:
        out = {k: _get_setting(k) for k in SETTINGS_SPEC}
        out["voice_choice"] = _voice_choice()
        out["voice_choices"] = VOICE_CHOICES
        return out
    except Exception:  # noqa: BLE001
        return {}


@app.get("/api/dashboard")
def dashboard():
    SLOW.kick()
    try:
        from win_utils import get_volume
        vol = get_volume()
    except Exception:  # noqa: BLE001
        vol = None
    return {
        "weather": SLOW.data["weather"],
        "telegram": SLOW.data["telegram"],
        "yougile": SLOW.data["yougile"],
        "reminders": _dash_reminders(),
        "music": _dash_music(),
        "volume": vol,
        "home": SLOW.data["home"],
        "calendar": SLOW.data["calendar"],
        "tvs": _dash_tvs(),
        "notes": _dash_notes(),
        "status": _dash_status(),
        "meeting": _dash_meeting(),
        "brain": BRAIN.state(),
        "agent": agent.settings(CONFIG, BRAIN),
        "schemes": _schemes_state(),
        "sleep": {"on": sleep_mode.active(), "until": sleep_mode.until_text()},
        "settings": _dash_settings(),
        "now": time.time(),
    }


@app.get("/tz.js")
def tz_js():
    """Часовой пояс Джарвиса для окна (подключён первым скриптом в index.html)."""
    return Response(jarvis_tz.shim_js(), media_type="application/javascript", headers={"Cache-Control": "no-store"})


# ---------- скиллы, диктовка после приёма, самоконтроль (23.11.2026)
import llm
import skills_core

llm.BRAIN["obj"] = BRAIN


class SkillIn(BaseModel):
    name: str = ""
    text: str = ""
    on: bool = True
    engine: str = ""
    yes: bool = False


def _skill_refresh():
    mod = PLUGINS.get("skill")
    if mod and hasattr(mod, "refresh"):
        mod.refresh(plugin_ctx())


@app.get("/api/skills")
def skills_list():
    mod = PLUGINS.get("skill")
    return {"items": skills_core.items(), "pending": mod.pending() if mod else None}


@app.get("/api/skills/get")
def skills_get(name: str):
    s = skills_core.get(name)
    return s or JSONResponse({"error": "нет такого скилла"}, status_code=404)


@app.post("/api/skills/save")
def skills_save(body: SkillIn):
    try:
        n = skills_core.save(body.name, body.text)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _skill_refresh()
    return {"ok": True, "name": n}


class SkillFileIn(BaseModel):
    name: str = ""
    file: str = ""
    text: str = ""


@app.get("/api/skills/file")
def skills_file_get(name: str, file: str):
    try:
        return {"name": name, "file": file, "text": skills_core.file_get(name, file)}
    except (ValueError, OSError) as e:
        return JSONResponse({"error": str(e)}, status_code=404)


@app.post("/api/skills/file")
def skills_file_save(body: SkillFileIn):
    try:
        rel = skills_core.file_save(body.name, body.file, body.text)
    except (ValueError, OSError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _skill_refresh()
    return {"ok": True, "file": rel}


@app.post("/api/skills/toggle")
def skills_toggle(body: SkillIn):
    ok = skills_core.set_on(body.name, body.on)
    _skill_refresh()
    return {"ok": ok}


@app.post("/api/skills/delete")
def skills_delete(body: SkillIn):
    ok = skills_core.delete(body.name)
    _skill_refresh()
    return {"ok": ok}


@app.post("/api/skills/pending")
def skills_pending(body: SkillIn):
    """Черновик скилла, подготовленный голосом: сохранить (с правкой из окна) или отменить."""
    mod = PLUGINS.get("skill")
    p = mod.pending() if mod else None
    if not p:
        return JSONResponse({"error": "черновика нет"}, status_code=404)
    mod.PENDING.clear()
    if not body.yes:
        return {"ok": True}
    try:
        if p.get("kind") == "file":
            n = skills_core.file_save(p["skill"], p["rel"], body.text or p["text"])
        else:
            n = skills_core.save(p["name"], body.text or p["text"])
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _skill_refresh()
    return {"ok": True, "name": n}


@app.get("/api/dictation")
def dictation_state():
    mod = PLUGINS.get("dictation")
    return {"draft": mod.load() if mod else None, **llm.settings(),
            "templates": mod.template_list() if mod and hasattr(mod, "template_list") else [],
            "engines": [{"id": k, "name": v} for k, v in llm.ENGINES.items()]}


class DictTplIn(BaseModel):
    id: str = ""


@app.post("/api/dictation/template")
def dictation_template(body: DictTplIn):
    """Врач выбрал в карточке другой шаблон — оформить ту же диктовку заново."""
    mod = PLUGINS.get("dictation")
    d = mod.load() if mod else None
    if not d:
        return JSONResponse({"error": "черновика нет"}, status_code=404)
    try:
        nd = mod.retemplate(d, body.id, plugin_ctx())
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)[:200]}, status_code=502)
    mod.store(nd)
    return {"ok": True}


@app.post("/api/dictation/save")
def dictation_save(body: SkillIn):
    mod = PLUGINS.get("dictation")
    if not mod:
        return JSONResponse({"error": "умение диктовки не загружено"}, status_code=400)
    return {"ok": True, "say": mod.save(plugin_ctx(), body.text or None)}


@app.post("/api/dictation/update")
def dictation_update(body: SkillIn):
    mod = PLUGINS.get("dictation")
    d = mod.load() if mod else None
    if not d:
        return JSONResponse({"error": "черновика нет"}, status_code=404)
    d["text"] = body.text
    mod.store(d)
    return {"ok": True}


@app.post("/api/dictation/cancel")
def dictation_cancel():
    mod = PLUGINS.get("dictation")
    if mod:
        mod.store(None)
    return {"ok": True}


@app.post("/api/features/engine")
def features_engine(body: SkillIn):
    return {"ok": llm.set_engine(body.engine), **llm.settings()}


@app.get("/api/self_check")
def self_check_state():
    mod = PLUGINS.get("self_check")
    return mod._st() if mod else {}
