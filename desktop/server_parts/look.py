# ----------------------------------------------------------------- новый вид окна (23.12.2026): поиск Ctrl+K, прогноз
# Окно — static/look_v3.js. Маршруты только для самого окна на этом компьютере.
LOOK = {"files": [], "files_at": 0.0, "weather": None, "weather_at": 0.0}
LOOK_LOCK = threading.Lock()
LOOK_FILES_MAX = 6000


def _look_files() -> list:
    """Файлы работ агента и треда: папка «Документы/Джарвис», новые сверху. Список живёт минуту."""
    import agent_threads
    with LOOK_LOCK:
        if time.time() - LOOK["files_at"] < 60:
            return LOOK["files"]
        out, seen = [], set()
        base = Path.home() / "Documents" / "Джарвис"
        try:
            for folder, dirs, names in os.walk(base):
                dirs[:] = [d for d in dirs if not d.startswith((".", "__")) and d not in ("node_modules", "venv")]
                for n in names:
                    p = Path(folder) / n
                    if len(out) >= LOOK_FILES_MAX:
                        break
                    if agent_threads._allowed(p):
                        seen.add(str(p).lower())
                        out.append((p.stat().st_mtime, str(p)))
        except OSError as e:
            print(f"[поиск] папка не прочиталась: {e}")
        for t in agent_threads.listing(80):
            for f in (agent_threads.get(t["id"]) or {}).get("files", []):
                if f["path"].lower() not in seen and agent_threads.file_path(t["id"], f["n"]):
                    seen.add(f["path"].lower())
                    out.append((float(f.get("t") or 0), f["path"]))
        out.sort(reverse=True)
        LOOK.update(files=out, files_at=time.time())
        return out


_CHAT_TEXTS: dict = {}                                  # id чата → (когда изменён, сообщения): файл читаем один раз


def _chat_texts(c: dict) -> list:
    hit = _CHAT_TEXTS.get(c["id"])
    stamp = (c.get("updated"), c.get("count"))
    if not hit or hit[0] != stamp:
        _, full = CONV.find(c["id"])
        texts = [str(m.get("text") or "") for m in reversed((full or {}).get("messages") or [])]
        hit = _CHAT_TEXTS[c["id"]] = (stamp, texts)
    return hit[1]


def _snippet(text: str, words: list) -> str:
    """Кусочек сообщения вокруг первого найденного слова."""
    t = re.sub(r"[\s*#`|]+", " ", str(text)).strip()
    at = max(0, t.lower().replace("ё", "е").find(words[0]))
    a = max(0, at - 30)
    a = t.find(" ", a) + 1 if a and 0 <= t.find(" ", a) < at else a
    return ("…" if a else "") + t[a:a + 110].strip() + ("…" if len(t) > a + 110 else "")


@app.get("/api/look/search")
def look_search(request: Request, q: str = ""):
    """Поиск для Ctrl+K: файлы, треды и чаты (по словам внутри чата тоже)."""
    if not _from_window(request):
        return _only_window()
    import agent_threads
    words = [w for w in re.split(r"\s+", q.lower().replace("ё", "е").strip()) if w][:6]
    if not words:
        return {"files": [], "threads": [], "chats": []}

    def hit(s: str) -> bool:
        s = str(s).lower().replace("ё", "е")
        return all(w in s for w in words)

    files = [{"path": p, "name": Path(p).name, "folder": Path(p).parent.name, "t": t} for t, p in _look_files() if hit(Path(p).name)][:6]
    threads = [{"id": t["id"], "title": t["title"], "t": t["updated"]} for t in agent_threads.listing(80) if hit(t["title"])][:5]
    have = {t["id"] for t in threads}
    threads += [{**t, "text": _snippet(t["text"], words)} for t in agent_threads.search(hit) if t["id"] not in have][:5]
    chats, inside = [], []
    for c in CONV.list(2000):                          # новые первыми; сначала совпадения в названии, потом в переписке
        row = {"id": c["id"], "title": c.get("title") or "Без названия", "t": c.get("updated")}
        if hit(row["title"]):
            chats.append(row)
        elif len(inside) < 8 and len(words[0]) > 1:
            text = next((x for x in _chat_texts(c) if hit(x)), None)
            if text:
                inside.append({**row, "text": _snippet(text, words)})
    chats = chats[:7] + inside
    return {"files": files, "threads": threads, "chats": chats}


class LookOpenIn(BaseModel):
    path: str = ""


@app.post("/api/look/open")
def look_open(body: LookOpenIn, request: Request):
    """Открыть найденный файл в его программе. Только файлы из списка поиска; программы и скрипты — показать в папке."""
    if not _from_window(request) or os.name != "nt":
        return _only_window()
    import subprocess
    p = next((Path(x) for _t, x in _look_files() if x == body.path), None)
    if not p or not p.is_file():
        return JSONResponse({"error": "файла уже нет"}, status_code=404)
    if p.suffix.lower() in (".py", ".js", ".html", ".htm", ".svg", ".xml", ".apk", ".zip"):
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        os.startfile(str(p))                       # noqa: S606 — файл из списка поиска, тип из белого списка
    return {"ok": True}


@app.get("/api/look/weather")
def look_weather():
    """Прогноз на 5 дней и по часам на сегодня для карточки погоды (Open-Meteo, запас — 20 минут)."""
    if LOOK["weather"] and time.time() - LOOK["weather_at"] < 1200:
        return LOOK["weather"]
    mod = PLUGINS.get("weather")
    if not mod:
        return JSONResponse({"error": "умение погоды не загружено"}, status_code=404)
    try:
        lat, lon, name = mod._locate(CONFIG.get("weather_city", ""))
        d = mod._get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon, "timezone": "auto", "wind_speed_unit": "ms", "forecast_days": 5,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "hourly": "temperature_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}, timeout=15).json()
        cur, day, hr = d["current"], d["daily"], d["hourly"]
        start = next((i for i, t in enumerate(hr["time"]) if t >= cur["time"][:13]), 0)
        LOOK["weather"] = {
            "city": name, "temp": round(cur["temperature_2m"]), "feels": round(cur["apparent_temperature"]),
            "wind": round(cur["wind_speed_10m"]), "desc": mod.WMO.get(cur["weather_code"], ""),
            "days": [{"date": t, "min": round(day["temperature_2m_min"][i]), "max": round(day["temperature_2m_max"][i]),
                      "rain": day["precipitation_probability_max"][i], "desc": mod.WMO.get(day["weather_code"][i], "")}
                     for i, t in enumerate(day["time"])],
            "hours": [{"h": hr["time"][i][11:16], "t": round(hr["temperature_2m"][i])} for i in range(start, min(start + 24, len(hr["time"])), 3)]}
        LOOK["weather_at"] = time.time()
        return LOOK["weather"]
    except Exception as e:  # noqa: BLE001
        print(f"[окно] прогноз: {e}")
        return JSONResponse({"error": "прогноз сейчас не загрузился"}, status_code=502)


# ---------- закреплённые чаты (меню правой кнопки в списке чатов, 23.12.2026)
class ChatPinIn(BaseModel):
    id: str
    pinned: bool = True


def _chat_pins() -> list:
    try:
        d = json.loads((ROOT / "data" / "chat_pins.json").read_text(encoding="utf-8"))
        return [str(x) for x in d] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


@app.get("/api/chat_pins")
def chat_pins_get():
    return {"ids": _chat_pins()}


@app.post("/api/chat_pins")
def chat_pins_set(body: ChatPinIn):
    ids = [x for x in _chat_pins() if x != body.id]
    if body.pinned:
        ids.insert(0, body.id)
    safe_io.write_text(ROOT / "data" / "chat_pins.json", json.dumps(ids[:200], ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "ids": ids[:200]}


# ---------- корзина чатов и задач (23.12.2026): 30 дней можно вернуть
class TrashIn(BaseModel):
    kind: str                                          # chat | thread
    id: str
    do: str = "restore"                                # restore | erase


@app.get("/api/trash")
def trash_get(request: Request):
    if not _from_window(request):
        return _only_window()
    import agent_threads
    return {"chats": CONV.trash(), "threads": agent_threads.trash()}


@app.post("/api/trash")
def trash_do(body: TrashIn, request: Request):
    if not _from_window(request):
        return _only_window()
    import agent_threads
    fn = {("chat", "restore"): CONV.restore, ("chat", "erase"): CONV.erase,
          ("thread", "restore"): agent_threads.restore_thread, ("thread", "erase"): agent_threads.erase}.get((body.kind, body.do))
    try:
        if fn and fn(body.id):
            return {"ok": True}
    except (OSError, ValueError) as e:
        return JSONResponse({"error": str(e)[:200]}, status_code=500)
    return JSONResponse({"error": "Этого уже нет в корзине"}, status_code=404)
