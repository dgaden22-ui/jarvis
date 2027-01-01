# ===================== проекты (панель слева, как в Claude) =====================
class ProjectIn(BaseModel):
    id: str = ""
    name: str = ""
    description: str = ""


@app.get("/api/projects")
def projects_list():
    store = projects_store()
    cur = CONV.current.get("project")
    if not cur and CONV.current_folder:
        cur = CONV._project_id(CONV.current_folder)
    return {"items": store.list(), "current": cur, "main_count": len(CONV.list(2000, folder=CONV.dir)),
            "current_conversation": CONV.current["id"]}


@app.post("/api/projects/create")
def projects_create(body: ProjectIn):
    try:
        p = projects_store().create(body.name, body.description)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "project": p}


@app.post("/api/projects/rename")
def projects_rename(body: ProjectIn):
    try:
        p = projects_store().rename(body.id, body.name or None, body.description or None)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    if CONV.current.get("project") == body.id:
        CONV.current["title"] = CONV.current.get("title") or ""
    return {"ok": True, "project": p}


@app.post("/api/projects/delete")
def projects_delete(body: ProjectIn):
    """Удаляет проект вместе с его разговорами (папка уходит в Корзину Windows)."""
    store = projects_store()
    p = store.get(body.id)
    if not p:
        return JSONResponse({"error": "Проект не найден"}, status_code=404)
    folder = store.dir_for(p["id"])
    ok = store.delete(body.id)
    # текущий разговор мог быть из этого проекта — начинаем обычный, чтобы он не ожил при следующей записи
    if CONV.current_folder == folder:
        CONV.current_folder = None
        BRAIN.reset()
        CONV.new()
        BRAIN.warmup()
    elif CONV.current and CONV.current.get("project") == p["id"]:
        CONV.new()
    return {"ok": ok}


@app.post("/api/projects/open")
def projects_open(body: ProjectIn):
    """Сделать проект текущим: новые разговоры и записи пойдут в него."""
    store = projects_store()
    if body.id in ("", "none"):
        CONV.current_folder = None
        BRAIN.reset()
        CONV.new()
        CONV.blank_id = CONV.current["id"]  # 18.12: новый чат открыт вручную — показываем пустой экран
        BRAIN.warmup()
        return {"ok": True, "project": None}
    p = store.get(body.id)
    if not p:
        return JSONResponse({"error": "Проект не найден"}, status_code=404)
    CONV.current_folder = store.dir_for(p["id"])
    BRAIN.reset()
    CONV.new()
    CONV.blank_id = CONV.current["id"]
    BRAIN.warmup()
    return {"ok": True, "project": p}


# ----------------------------------------------------------------- база проекта: инструкции, память, файлы
# Лежит в data/project_docs/<код проекта>/ — оттуда chat_store.project_block() / project_context.docs_block()
# подмешивает её в разговор в чатах этого проекта. Инструкции и память — файлы с префиксом _prompt (идут первыми).
KB_TEXT = {"instructions": "_prompt_instructions.md", "memory": "_prompt_memory.md"}
KB_TITLE = {"instructions": "# Инструкции проекта (выполняй их в каждом ответе этого проекта)\n\n",
            "memory": "# Память проекта (факты, которые нужно помнить в этом проекте)\n\n"}


def _kb_dir(pid: str) -> Path:
    import project_context
    p = projects_store().get(pid)
    if not p:
        raise KeyError("Проект не найден")
    d, _ = project_context.project_folders(p)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _kb_read(d: Path, kind: str) -> str:
    try:
        t = (d / KB_TEXT[kind]).read_text(encoding="utf-8")
    except OSError:
        return ""
    return t[len(KB_TITLE[kind]):] if t.startswith(KB_TITLE[kind]) else t


class KbTextIn(BaseModel):
    id: str
    kind: str                      # instructions | memory
    text: str = ""


class KbFileIn(BaseModel):
    id: str
    name: str


@app.get("/api/projects/kb")
def projects_kb(id: str):
    import project_context
    try:
        d = _kb_dir(id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    files = []
    for f in sorted(d.iterdir(), key=lambda x: x.name.lower()):
        if not f.is_file() or f.name in KB_TEXT.values() or f.suffix in (".tmp",):
            continue
        st = f.stat()
        files.append({"name": f.name, "size": st.st_size, "updated": st.st_mtime,
                      "orig": (d / "_files" / f.stem).exists() if f.suffix == ".txt" else False})
    lim = project_context.project_limits(CONFIG)
    return {"instructions": _kb_read(d, "instructions"), "memory": _kb_read(d, "memory"), "files": files,
            "limits": {"per_file": lim["docs_per_file"], "total": lim["docs_total"], "files": lim["docs_files"]}}


@app.post("/api/projects/kb/text")
def projects_kb_text(body: KbTextIn):
    if body.kind not in KB_TEXT:
        return JSONResponse({"error": "неизвестный раздел"}, status_code=400)
    try:
        d = _kb_dir(body.id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    f = d / KB_TEXT[body.kind]
    text = (body.text or "").strip()
    if text:
        tmp = f.with_suffix(".tmp")
        tmp.write_text(KB_TITLE[body.kind] + text + "\n", encoding="utf-8")
        tmp.replace(f)
    elif f.exists():
        f.unlink()
    return {"ok": True}


@app.post("/api/projects/kb/upload")
async def projects_kb_upload(request: Request, id: str):
    """Файл в базу проекта: тело — сам файл, имя — в заголовке X-Filename. PDF/Word/Excel/PowerPoint
    превращаются в текст (<имя>.txt — его и читает Джарвис), оригинал — в _files/."""
    from urllib.parse import unquote
    try:
        d = _kb_dir(id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    name = Path(unquote(request.headers.get("x-filename") or "файл")).name
    name = re.sub(r'[\\/:*?"<>|]+', "_", name).strip(" .") or "файл"
    data = await request.body()
    if not data:
        return JSONResponse({"error": "пустой файл"}, status_code=400)
    if len(data) > 30 * 1024 * 1024:
        return JSONResponse({"error": "файл больше 30 МБ"}, status_code=413)
    ext = Path(name).suffix.lower()
    if ext in (".md", ".txt", ".markdown", ".csv", ".json", ".yaml", ".yml"):
        (d / name).write_bytes(data)
        return {"ok": True, "name": name, "chars": len(data)}
    orig = d / "_files" / name
    orig.parent.mkdir(parents=True, exist_ok=True)
    orig.write_bytes(data)
    text, note = "", ""
    if ext == ".pdf":
        text, pages = attachments._pdf_text(orig)
        if not text and pages:
            try:
                text = attachments._ocr(orig, "application/pdf", CONFIG, pages)
                note = " (скан — распознан)"
            except Exception as e:  # noqa: BLE001
                return JSONResponse({"error": f"PDF — скан без текста, распознать не вышло: {e}"}, status_code=400)
    elif ext in (".docx", ".xlsx", ".pptx", ".htm", ".html", ".xml", ".log", ".ini", ".tsv"):
        text = attachments.extract_text(orig)
    else:
        return JSONResponse({"error": "Такие файлы Джарвис не читает. Подойдут PDF, Word, Excel, PowerPoint, "
                                      "TXT, MD, CSV."}, status_code=400)
    text = (text or "").strip()
    if not text or text.startswith("(не удалось прочитать"):
        return JSONResponse({"error": text or "в файле не нашлось текста"}, status_code=400)
    out = d / (Path(name).stem + ".txt")
    out.write_text(f"Источник: {name}\n\n{text}\n", encoding="utf-8")
    return {"ok": True, "name": out.name, "chars": len(text), "note": note}


@app.post("/api/projects/kb/delete")
def projects_kb_delete(body: KbFileIn):
    try:
        d = _kb_dir(body.id)
    except KeyError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    f = d / Path(body.name).name
    if not f.is_file() or f.name in KB_TEXT.values():
        return JSONResponse({"error": "файл не найден"}, status_code=404)
    try:
        from win_utils import recycle            # в Корзину, если умеем
        if not recycle(f):
            f.unlink()
    except Exception:  # noqa: BLE001
        f.unlink(missing_ok=True)
    for o in (d / "_files").glob(f.stem + ".*") if f.suffix == ".txt" else []:
        try:
            o.unlink()
        except OSError:
            pass
    return {"ok": True}


class RenameIn(BaseModel):
    id: str
    title: str


@app.post("/api/conversations/rename")
def conversations_rename(body: RenameIn):
    title = " ".join((body.title or "").split())[:80]
    if not title:
        return JSONResponse({"error": "пустое название"}, status_code=400)
    if CONV.current and CONV.current.get("id") == body.id:
        with CONV.lock:
            CONV.current["title"] = title
            CONV._save()
        return {"ok": True}
    folder, c = CONV.find(body.id)
    if not c:
        return JSONResponse({"error": "Чат не найден"}, status_code=404)
    c["title"] = title
    f = folder / f"{body.id}.json"
    tmp = folder / f"{body.id}.tmp"
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    return {"ok": True}


@app.post("/api/projects/move")
def projects_move(body: ProjectIn):
    """Перенести разговор (body.description — id разговора) в другой проект."""
    cid = (body.description or "").strip()
    src, conv = CONV.find(cid)
    if not conv:
        return JSONResponse({"error": "Разговор не найден"}, status_code=404)
    store = projects_store()
    dst = CONV.dir if body.id in ("", "none") else store.dir_for(body.id)
    if body.id not in ("", "none") and not store.get(body.id):
        return JSONResponse({"error": "Проект не найден"}, status_code=404)
    conv["project"] = None if body.id in ("", "none") else body.id
    dst.mkdir(parents=True, exist_ok=True)
    try:
        safe_io.write_text(dst / f"{cid}.json", json.dumps(conv, ensure_ascii=False, indent=1), encoding="utf-8")
        if dst != src:
            (src / f"{cid}.json").unlink()
    except OSError as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    if CONV.current["id"] == cid:
        CONV.current_folder = dst
    return {"ok": True}


@app.post("/api/conversations/messages")
def conversation_messages(body: IdIn):
    """Все сообщения разговора (для окна текущего чата и предпросмотра импорта)."""
    _, c = CONV.find(body.id)
    if not c:
        return JSONResponse({"error": "Разговор не найден"}, status_code=404)
    return {"id": c["id"], "title": c.get("title", ""), "project": c.get("project"),
            "started": c.get("started"), "updated": c.get("updated"),
            "source": c.get("source"), "messages": c.get("messages", [])}


# ----------------------------- импорт истории из Claude
IMPORT_DIR = (ROOT / "data" / "uploads")
IMPORT_LIMIT = 800 * 1024 * 1024   # экспорт Claude бывает большим — до 800 МБ


@app.post("/api/import/claude")
async def import_claude_upload(request: Request):
    """Загрузка файла экспорта Claude (conversations.json или zip): сохраняем во временный файл."""
    from urllib.parse import unquote
    name = unquote(request.headers.get("x-filename") or "conversations.json")
    name = re.sub(r"[^\w.\- ]+", "_", name)[:120] or "conversations.json"
    data = await request.body()
    if not data:
        return JSONResponse({"error": "Пустой файл"}, status_code=400)
    if len(data) > IMPORT_LIMIT:
        return JSONResponse({"error": "Файл больше 800 МБ"}, status_code=413)
    IMPORT_DIR.mkdir(parents=True, exist_ok=True)
    dst = IMPORT_DIR / f"claude-import-{int(time.time())}-{name}"
    dst.write_bytes(data)
    return {"ok": True, "path": str(dst), "name": name, "size": len(data)}


class ImportIn(BaseModel):
    path: str = ""
    preview: bool = False
    clear: bool = False          # после импорта удалить загруженный файл


@app.post("/api/import/claude/run")
def import_claude_run(body: ImportIn):
    """Разбор экспорта: preview=true — только посчитать, что будет импортировано."""
    import projects_core
    path = (body.path or "").strip().strip('"')
    if not path:
        return JSONResponse({"error": "Не указан файл"}, status_code=400)
    if not os.path.isabs(path):
        path = str(ROOT / path)
    p = Path(path)
    if not p.is_file():
        return JSONResponse({"error": "Файл не найден: " + path}, status_code=404)
    try:
        if body.preview:
            return {"ok": True, "preview": projects_core.preview(p)}
        res = projects_core.import_export(p, projects_store())
    except Exception as e:  # noqa: BLE001
        print(f"[импорт Claude] ошибка: {e}")
        return JSONResponse({"error": str(e)}, status_code=400)
    if body.clear:
        try:
            p.unlink()
        except OSError:
            pass
    return {"ok": True, "result": res}


@app.get("/api/import/claude/local")
def import_claude_local():
    """Поиск готового экспорта Claude на этом компьютере (папки Загрузки и Рабочий стол)."""
    found = []
    seen = set()
    for folder in (Path.home() / "Downloads", Path.home() / "Desktop", Path.home() / "Рабочий стол",
                   Path.home() / "Documents"):
        try:
            files = sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
            files += sorted(folder.glob("*.zip"), key=lambda f: f.stat().st_mtime, reverse=True)
        except OSError:
            continue
        for f in files[:60]:
            low = f.name.lower()
            if low.endswith(".json") and "conversation" not in low:
                continue
            if low.endswith(".zip") and not any(k in low for k in ("claude", "export", "data", "conversation")):
                continue
            if str(f) in seen:
                continue
            seen.add(str(f))
            try:
                st = f.stat()
            except OSError:
                continue
            found.append({"path": str(f), "name": f.name, "size": st.st_size, "mtime": st.st_mtime})
    found.sort(key=lambda x: x["mtime"], reverse=True)
    return {"items": found[:12]}


@app.get("/api/import/claude/last")
def import_claude_last():
    import projects_core
    try:
        log = json.loads(projects_core.IMPORT_LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log = []
    return {"items": log if isinstance(log, list) else []}


@app.post("/api/conversations/resume")
def conversation_resume(body: IdIn):
    c = CONV.switch(body.id)
    if not c:
        return JSONResponse({"error": "not found"}, status_code=404)
    BRAIN.restore(c.get("session_id"), c.get("messages", []))
    BRAIN.warmup()
    print(f"[история] Продолжаю разговор: {c.get('title')}")
    return {"ok": True, "title": c.get("title"), "last": c["messages"][-2:]}


@app.post("/api/conversations/delete")
def conversation_delete(body: IdIn):
    was_current = CONV.current and CONV.current["id"] == body.id
    ok = CONV.delete(body.id)
    if ok and was_current:
        BRAIN.reset()
    return {"ok": ok}


@app.post("/api/tts")
def tts(body: TtsIn):
    if PROVIDER == "browser":
        return Response(status_code=204)
    voice_note(body.text)
    audio, who = synthesize(speakable(body.text), body.lang or "ru")
    if audio is None:
        return Response(status_code=204)  # браузер озвучит сам
    return Response(content=audio, media_type=voice_mime(who), headers={"X-Voice": who})


@app.get("/api/tts/stream")
def tts_stream(text: str, lang: str = "ru"):
    """Озвучка потоком: браузер начинает играть, как только пришли первые доли секунды звука.
    Если эта фраза уже озвучивается заранее — просто подключаемся к ней."""
    text = speakable(text)
    if PROVIDER == "browser" or not text.strip():
        return Response(status_code=204)
    voice_note(text)
    job = voice_job(text, lang)
    if not job.wait_first(timeout=HEDGE_GIVE_UP + 8):     # +время на запасной голос Яндекса
        return Response(status_code=204)   # голоса нет — браузер решит сам
    if job.done:
        return Response(content=b"".join(job.chunks), media_type=voice_mime(job.who),
                        headers={"X-Voice": job.who, "Cache-Control": "no-store"})
    return StreamingResponse(job.iter(), media_type=voice_mime(job.who),
                             headers={"X-Voice": job.who, "Cache-Control": "no-store"})
