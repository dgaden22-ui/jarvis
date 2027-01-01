# ----------------------------------------------------------------- команда агентов (agent.py, tools/team_mcp.py)
class DelegateIn(BaseModel):
    agent: str
    task: str
    browser: bool = False
    job: str = ""


class ConsultIn(BaseModel):
    question: str
    agents: list[str] = []


@app.post("/api/agent/delegate")
def agent_delegate(body: DelegateIn, request: Request):
    """Главный агент (Claude) поручает подзадачу DeepSeek или Gemini — ждём отчёт. Только с этого компьютера."""
    if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost"):
        return JSONResponse({"error": "только локально"}, status_code=403)
    if not body.task.strip():
        return {"error": "пустая задача"}
    try:
        return agent.run_sub(body.agent.strip().lower(), body.task, BRAIN, CONFIG, browser=body.browser, parent_id=body.job)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:400]}


@app.post("/api/agent/consult")
def agent_consult(body: ConsultIn):
    """Второе мнение помощников для главного агента."""
    try:
        return {"answers": agent.consult(body.question, [a.lower() for a in body.agents], CONFIG)}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:400]}


class TellIn(BaseModel):
    text: str
    job: str = ""                       # номер задачи агента: их может идти несколько (23.12.2026)


class AskIn(BaseModel):
    question: str
    options: list[str] = []
    recommended: int = 1
    minutes: float = 10
    job: str = ""


def _local_only(request: Request) -> bool:
    return not (request.client and request.client.host not in ("127.0.0.1", "::1", "localhost"))


@app.post("/api/agent/tell")
def agent_tell(body: TellIn, request: Request):
    """Агент пишет пользователю в чат по ходу работы (agent_talk.py, 19.12.2026). Только с этого компьютера."""
    if not _local_only(request):
        return JSONResponse({"error": "только локально"}, status_code=403)
    import agent_talk
    import agent
    return {"text": agent_talk.tell(body.text, body.job) + agent.plan_reminder(body.job)}


class PlanIn(BaseModel):
    steps: list[dict] = []
    job: str = ""


@app.post("/api/agent/plan")
def agent_plan(body: PlanIn, request: Request):
    """Этапы работы от агента ChatGPT (инструмент progress_plan в tools/team_mcp.py, 29.12.2026)."""
    if not _local_only(request):
        return JSONResponse({"error": "только локально"}, status_code=403)
    import agent
    return agent.plan_from_tool(body.job, body.steps)


@app.post("/api/agent/ask")
def agent_ask(body: AskIn, request: Request):
    """Агент спрашивает пользователя и ждёт ответа (до body.minutes минут)."""
    if not _local_only(request):
        return JSONResponse({"error": "только локально"}, status_code=403)
    import agent_talk
    return agent_talk.ask(body.question, body.options, body.recommended, body.minutes, body.job)


class FileIn(BaseModel):
    path: str
    note: str = ""
    job: str = ""


@app.post("/api/agent/file")
def agent_file(body: FileIn, request: Request):
    """Агент присылает пользователю готовый файл: копия в data/uploads/from_agent, ссылка в чате (19.12.2026)."""
    if not _local_only(request):
        return JSONResponse({"error": "только локально"}, status_code=403)
    import shutil
    import urllib.parse
    import agent_talk
    p = Path(body.path.strip().strip('"«»'))
    if not p.is_file():
        return {"error": f"Файл не найден: {p}"}
    if p.stat().st_size > 300 * 1024 * 1024:
        return {"error": "Файл больше 300 МБ — пришли путь к нему текстом."}
    dst = attachments.UPLOADS / "from_agent" / time.strftime("%Y-%m-%d")
    dst.mkdir(parents=True, exist_ok=True)
    target = dst / p.name
    if target.exists() and target.resolve() != p.resolve():
        target = dst / f"{p.stem}_{time.strftime('%H%M%S')}{p.suffix}"
    if target.resolve() != p.resolve():
        shutil.copy2(p, target)
    url = f"http://localhost:{CONFIG.get('port', 8765)}/api/agent/files/{urllib.parse.quote(attachments.token(target))}"
    note = body.note.strip()
    import agent_threads
    tid = (agent.root_of(body.job) or {}).get("thread") or 0
    n = agent_threads.add_file(tid, p, note) or agent_threads.add_file(tid, target, note)
    if n:                                          # щелчок в чате откроет файл в просмотре рядом с тредом
        url += f"?t={tid}&n={n}"
    agent_talk.tell(f"📎 [{p.name}]({url})" + (f" — {note}" if note else ""), body.job, thread_msg=not n)
    return {"text": "Файл показан пользователю в чате ссылкой (открывается в окне Джарвиса на ПК). "
                    "На телефон его можно прислать по просьбе пользователя «пришли на телефон»."}


@app.get("/api/agent/files/{tok:path}")
def agent_file_get(tok: str):
    p = attachments.resolve(tok)
    if not p or not p.is_file() or not tok.startswith("from_agent/"):
        return JSONResponse({"error": "нет такого файла"}, status_code=404)
    return FileResponse(p, filename=p.name, content_disposition_type="inline")


# ----------------------------------------------------------------- панель «Работа агента» (20.12.2026)
# Окно (static/agentwork_v1.js) показывает этапы задачи агента вместо панели «Сегодня».
def _from_window(request: Request) -> bool:
    """Запрос из самого окна Джарвиса (та же страница), а не с чужого сайта."""
    sfs = request.headers.get("sec-fetch-site", "")
    if sfs and sfs not in ("same-origin", "none"):
        return False
    origin = request.headers.get("origin", "")
    if origin:
        host = request.headers.get("host", "")
        return origin.split("://", 1)[-1] == host
    return _local_only(request)


@app.get("/api/agent/live")
def agent_live():
    try:
        return agent.live()
    except Exception as e:  # noqa: BLE001
        return {"running": False, "error": str(e)[:300]}


class AgentStopIn(BaseModel):
    id: str = ""


@app.post("/api/agent/stop")
def agent_stop_btn(body: AgentStopIn, request: Request):
    """Кнопка «Остановить» в панели «Работа агента»."""
    if not _from_window(request):
        return JSONResponse({"error": "только из окна Джарвиса"}, status_code=403)
    return {"ok": agent.stop(body.id or None)}      # вопрос этой задачи снимет сам stop()


class AgentAnswerIn(BaseModel):
    text: str
    job: str = ""


@app.post("/api/agent/answer")
def agent_answer_btn(body: AgentAnswerIn, request: Request):
    """Ответ на вопрос агента кнопкой в панели «Работа агента»."""
    if not _from_window(request):
        return JSONResponse({"error": "только из окна Джарвиса"}, status_code=403)
    import agent_talk
    return {"ok": agent_talk.answer(body.text, body.job or None)}


# ----------------------------------------------------------------- треды агента (23.12.2026): agent_threads.py
class LeaseIn(BaseModel):
    job: str = ""


@app.post("/api/agent/screen_lease")
def agent_screen_lease(body: LeaseIn, request: Request):
    """tools/screen_mcp.py перед действием на экране: экран один на всех агентов."""
    if not _local_only(request):
        return JSONResponse({"error": "только локально"}, status_code=403)
    ok, who = agent.screen_lease(body.job)
    return {"ok": ok, "who": who}


class ThreadIn(BaseModel):
    text: str = ""
    file: int = 0                       # какой файл сейчас открыт в просмотре: правки относятся к нему
    files: list[str] = []               # вложения (токены /api/upload)
    engine: str = ""
    quiet: bool = False                 # проверка: без чата, голоса и списка тредов
    archived: bool = True


def _agent_cfg() -> dict:
    cfg = dict(CONFIG)
    cfg["_conversations"] = CORE.conversations
    return cfg


def _only_window():
    return JSONResponse({"error": "только из окна Джарвиса"}, status_code=403)


@app.post("/api/agent/threads")
def agent_thread_new(body: ThreadIn, request: Request):
    """Новый тред из панели: задача сразу агенту, основной чат свободен."""
    if not _from_window(request):
        return _only_window()
    text = body.text.strip()
    if not text:
        return JSONResponse({"error": "пустая задача"}, status_code=400)
    paths = [p for p in (attachments.resolve(f) for f in body.files[:10]) if p]
    task = text + "".join(f"\n[Приложен файл: {p}]" for p in paths)
    try:
        if body.quiet or body.engine:
            eng, _, model = body.engine.partition(":")          # «движок» или «движок:модель»
            job = agent.start(task, BRAIN, _agent_cfg(), source="тред", queue=True, engine=eng or None, model=model or None,
                              request=text, quiet=body.quiet)
        else:
            import agent_schemes
            agent.note_request(text, paths)
            job = agent_schemes.launch(task, BRAIN, _agent_cfg(), source="тред")
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)[:300]}, status_code=409)
    return {"ok": True, "thread": job.get("thread"), "status": job.get("status")}


@app.get("/api/agent/threads/{tid}")
def agent_thread_get(tid: int, request: Request):
    if not _from_window(request):
        return _only_window()
    import agent_threads
    t = agent_threads.get(tid)
    if not t or t.get("deleted"):
        return JSONResponse({"error": "Этой задачи нет в списке. Возможно, она в корзине."}, status_code=404)
    if t.get("unread"):
        agent_threads.update(tid, unread=False)
    for f in t["files"]:
        p = agent_threads.file_path(tid, f["n"])
        f["v"] = int(p.stat().st_mtime) if p else 0       # 0 — файла уже нет; меняется — окно обновит просмотр
        f.pop("path", None)
        f.pop("mark", None)
        f["vers"] = [{k: v[k] for k in ("k", "t", "label")} for v in f.get("vers") or []]
    t.pop("sessions", None)
    for m in t["msgs"]:
        m.pop("task", None)
    import agent_quality
    rules = {x["id"]: x for x in agent_quality.lessons()}
    for m in t["msgs"]:                            # предложенное правило: ждёт решения, принято или нет
        if m.get("rule"):
            x = rules.get(m["rule"]) or {}
            m["rule"] = {"id": m["rule"], "text": x.get("text", ""), "state": x.get("state", "off")}
    t["engines"] = _agent_choices()
    t["names"] = agent.ENGINE_NAMES
    job = next((j for j in agent.roots() if j.get("thread") == tid), None)
    t["job"] = agent._job_view(job) if job else None
    import agent_talk
    t["question"] = next((q for q in agent_talk.all_pending() if q.get("thread") == tid), None)
    return t


@app.post("/api/agent/threads/{tid}/reply")
def agent_thread_reply(tid: int, body: ThreadIn, request: Request):
    if not _from_window(request):
        return _only_window()
    paths = [p for p in (attachments.resolve(f) for f in body.files[:10]) if p]
    try:
        r = agent.reply(tid, body.text, BRAIN, _agent_cfg(), file_n=body.file, paths=paths)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)[:300]}, status_code=409)
    return {"ok": True, "status": r.get("status"), "why": r.get("why", "")}


def _agent_choices() -> list[dict]:
    """На какой нейросети можно повторить задачу: только подключённые."""
    import agent_schemes
    st = agent.settings(CONFIG, BRAIN)
    ready = {"claude_sub": st["sub_ready"], "chatgpt_sub": st["chatgpt_ready"], "deepseek": st["deepseek_ready"],
             "gemini": st["gemini_ready"]}
    return [{"id": k, "title": v} for k, v in agent_schemes.ENGINE_CHOICES.items() if ready.get(k.partition(":")[0], True)]


class ThreadRetryIn(BaseModel):
    n: int
    text: str = ""
    engine: str = ""                    # «движок» или «движок:модель», пусто — как сейчас


@app.post("/api/agent/threads/{tid}/retry")
def agent_thread_retry(tid: int, body: ThreadRetryIn, request: Request):
    """«Исправить и повторить»: новая попытка с этого сообщения (29.12.2026)."""
    if not _from_window(request):
        return _only_window()
    try:
        r = agent.retry(tid, body.n, body.text, BRAIN, _agent_cfg(), body.engine)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)[:300]}, status_code=409)
    return {"ok": True, "status": r.get("status"), "why": r.get("why", "")}


# ----------------------------------------------------------------- память агента (29.12.2026): agent_quality.py
@app.get("/api/agent/memory")
def agent_memory_get(request: Request):
    if not _from_window(request):
        return _only_window()
    import agent_quality
    import tastes
    return {"rules": [x for x in agent_quality.lessons() if x["state"] != "off"], "recipes": agent_quality.recipes(),
            "tastes": tastes.rules()}


class AgentMemoryIn(BaseModel):
    op: str                             # rule_yes | rule_no | rule_add | rule_del | recipe_del
    id: int = 0
    text: str = ""


@app.post("/api/agent/memory")
def agent_memory_set(body: AgentMemoryIn, request: Request):
    if not _from_window(request):
        return _only_window()
    import agent_quality as q
    try:
        if body.op in ("rule_yes", "rule_no"):
            ok = q.decide(body.id, body.op == "rule_yes", body.text)
        elif body.op == "rule_add":
            ok = q.add_lesson(body.text)
        elif body.op == "rule_del":
            ok = q.drop_lesson(body.id)
        elif body.op == "taste_del":
            import tastes
            ok = tastes.drop(body.id)
        elif body.op == "recipe_del":
            ok = q.drop_recipe(body.id)
        else:
            return JSONResponse({"error": "нет такого действия"}, status_code=400)
    except (ValueError, OSError) as e:
        return JSONResponse({"error": str(e)[:300]}, status_code=409)
    return {"ok": True} if ok else JSONResponse({"error": "Такой записи уже нет."}, status_code=404)


@app.post("/api/agent/threads/{tid}/archive")
def agent_thread_archive(tid: int, body: ThreadIn, request: Request):
    """Убрать тред из списка (или вернуть). Ничего не удаляет."""
    if not _from_window(request):
        return _only_window()
    import agent_threads
    agent_threads.update(tid, archived=body.archived)
    return {"ok": True}


class ThreadSetIn(BaseModel):
    title: str | None = None
    pinned: bool | None = None


@app.post("/api/agent/threads/{tid}/set")
def agent_thread_set(tid: int, body: ThreadSetIn, request: Request):
    """Меню правой кнопки: переименовать, закрепить."""
    if not _from_window(request):
        return _only_window()
    import agent_threads
    kw = {}
    if body.title is not None:
        kw["title"] = " ".join(body.title.split())[:80]
        if not kw["title"]:
            return JSONResponse({"error": "пустое название"}, status_code=400)
    if body.pinned is not None:
        kw["pinned"] = body.pinned
    agent_threads.update(tid, **kw)
    return {"ok": True}


@app.post("/api/agent/threads/{tid}/delete")
def agent_thread_delete(tid: int, request: Request):
    if not _from_window(request):
        return _only_window()
    import agent_threads
    try:
        return {"ok": agent_threads.delete(tid)}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=409)


@app.get("/api/agent/threads/{tid}/files/{n}")
def agent_thread_file(tid: int, n: int, request: Request, ver: int = 0):
    """Сам файл. HTML отдаём в «песочнице»: страница агента не может обращаться к Джарвису."""
    if not _local_only(request):
        return JSONResponse({"error": "только на этом компьютере"}, status_code=403)
    import agent_threads
    p = agent_threads.version_path(tid, n, ver) if ver else agent_threads.file_path(tid, n)
    if not p:
        return JSONResponse({"error": "файла уже нет"}, status_code=404)
    head = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
    if p.suffix.lower() in (".html", ".htm", ".svg", ".xml"):
        head["Content-Security-Policy"] = "sandbox allow-scripts"
    return FileResponse(p, filename=p.name, content_disposition_type="inline", headers=head)


@app.get("/api/agent/threads/{tid}/files/{n}/text")
def agent_thread_file_text(tid: int, n: int, request: Request, ver: int = 0):
    """Текст документа для просмотра (Word, Excel, PowerPoint, код)."""
    if not _from_window(request):
        return _only_window()
    import agent_threads
    p = agent_threads.version_path(tid, n, ver) if ver else agent_threads.file_path(tid, n)
    if not p:
        return JSONResponse({"error": "файла уже нет"}, status_code=404)
    try:
        return {"text": attachments.extract_text(p)[:400_000]}
    except Exception as e:  # noqa: BLE001
        return {"text": "", "error": str(e)[:200]}


@app.post("/api/agent/threads/{tid}/files/{n}/restore")
def agent_thread_file_restore(tid: int, n: int, request: Request, ver: int = 0):
    """«Вернуть как было»: ver — номер версии, 0 — предыдущая. Нынешняя версия тоже сохраняется."""
    if not _from_window(request):
        return _only_window()
    import agent_threads
    try:
        return {"ok": True, **agent_threads.restore(tid, n, ver)}
    except (ValueError, OSError) as e:
        return JSONResponse({"error": str(e)[:300]}, status_code=409)


@app.post("/api/agent/threads/{tid}/files/{n}/open")
def agent_thread_file_open(tid: int, n: int, request: Request):
    """«Открыть в программе»: Word, Excel, просмотр фото. Программы и скрипты не запускаем, показываем в папке."""
    if not _from_window(request) or os.name != "nt":
        return _only_window()
    import subprocess
    import agent_threads
    p = agent_threads.file_path(tid, n)
    if not p:
        return JSONResponse({"error": "файла уже нет"}, status_code=404)
    if p.suffix.lower() in (".py", ".js", ".html", ".htm", ".svg", ".xml", ".apk", ".zip"):
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        os.startfile(str(p))                       # noqa: S606 — файл из треда, тип из белого списка
    return {"ok": True}


@app.post("/api/agent/team")
def agent_team():
    return {"помощники": agent.workers_status(CONFIG, BRAIN), "главный": agent.settings(CONFIG, BRAIN)["engine"]}


class YaPlayIn(BaseModel):
    what: str = "likes"          # likes | wave
    id: str = ""                 # с какого любимого трека начать
    shuffle: bool = False


@app.get("/api/yamusic/likes")
def yamusic_likes(refresh: bool = False):
    """Любимые треки Яндекс Музыки для панели «Музыка» в окне (static/yamusic_v1.js)."""
    try:
        import yamusic
    except Exception as e:  # noqa: BLE001
        return {"connected": False, "tracks": [], "error": str(e)}
    if not yamusic.has_token():
        return {"connected": False, "tracks": []}
    try:
        return {"connected": True, "tracks": yamusic.likes_list(refresh)}
    except Exception as e:  # noqa: BLE001
        return {"connected": True, "tracks": [], "error": str(e)}


@app.get("/api/yamusic/state")
def yamusic_state():
    try:
        import yamusic
        st = yamusic.PLAYER.status()
        return {"connected": yamusic.has_token(), "on": st["on"], "playing": st["playing"],
                "current": yamusic.PLAYER.current(), "error": yamusic.PLAYER.error}
    except Exception as e:  # noqa: BLE001
        return {"connected": False, "on": False, "error": str(e)}


@app.post("/api/yamusic/play")
def yamusic_play(body: YaPlayIn):
    try:
        import yamusic
        say = yamusic.play("моя волна") if body.what == "wave" else yamusic.play_likes(body.id, body.shuffle)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "say": f"Яндекс Музыка: {e}"}
    if CORE.player.get("on"):                  # в окне играл YouTube — выключаем, чтобы не играло два
        CORE.events.push({"type": "music", "cmd": "stop"})
    return {"ok": True, "say": say}


@app.get("/api/music/radio")
def music_radio(id: str = ""):
    mod = PLUGINS.get("music")
    if not mod or not re.fullmatch(r"[\w-]{11}", id):
        return {"queue": []}
    return {"queue": mod.radio(id)[1:]}


# Настройки, которые можно менять прямо в окне: ключ → (путь в config.json, проверка)
SETTINGS_SPEC = {
    "user_title": (("user_title",), lambda v: isinstance(v, str) and 0 < len(v) <= 30),
    "weather_city": (("weather_city",), lambda v: isinstance(v, str) and len(v) <= 60),
    "voice_rate": (("voice", "microsoft_rate"), lambda v: isinstance(v, str) and re.fullmatch(r"[+-]\d{1,2}%", v)),
    "voice_pitch": (("voice", "microsoft_pitch"), lambda v: isinstance(v, str) and re.fullmatch(r"[+-]\d{1,2}Hz", v)),
    "follow_up": (("follow_up",), lambda v: v in ("always", "question", "off")),
    "follow_up_sec": (("follow_up_sec",), lambda v: isinstance(v, int) and 2 <= v <= 30),
    "mini_orb": (("mini_orb", "show"), lambda v: v in ("auto", "minimized", "always", "off")),
    "model": (("brain", "cli_model"), lambda v: v in ("auto", "haiku", "sonnet")),
    "web": (("brain", "web"), lambda v: isinstance(v, bool)),
    "music_player": (("music", "player"), lambda v: v in ("embedded", "window")),
    "face_greet": (("face_greet", "enabled"), lambda v: isinstance(v, bool)),
    "face_greet_min": (("face_greet", "gap_min"), lambda v: isinstance(v, int) and not isinstance(v, bool) and 5 <= v <= 1440),
}
# Голоса, которые можно выбрать в настройках окна: «сервис:голос» → (подпись, группа)
VOICE_CHOICES = {
    "silero:eugene": "Евгений (Silero) — без интернета, мужской, живой",
    "silero:aidar": "Айдар (Silero) — без интернета, мужской",
    "silero:xenia": "Ксения (Silero) — без интернета, женский",
    "silero:kseniya": "Ксения-2 (Silero) — без интернета, женский",
    "silero:baya": "Бая (Silero) — без интернета, женский",
    "yandex:filipp": "Филипп — спокойный, мужской",
    "yandex:ermil": "Ермил — бодрый, мужской",
    "yandex:zahar": "Захар — низкий, мужской",
    "yandex:madirus": "Мадирус — бархатный, мужской",
    "yandex:alexander": "Александр — мужской",
    "yandex:kirill": "Кирилл — мужской",
    "yandex:anton": "Антон — мужской",
    "yandex:alena": "Алёна — женский",
    "yandex:jane": "Джейн — женский",
    "yandex:dasha": "Даша — женский",
    "yandex:marina": "Марина — женский",
    "microsoft:ru-RU-DmitryNeural": "Дмитрий — Microsoft, бесплатный (бывает недоступен)",
    "microsoft:ru-RU-SvetlanaNeural": "Светлана — Microsoft, бесплатный (бывает недоступен)",
    "piper:dmitri": "Дмитрий (Piper) — без интернета, на этом компьютере",
    "piper:denis": "Денис (Piper) — без интернета",
    "piper:ruslan": "Руслан (Piper) — без интернета",
    "piper:irina": "Ирина (Piper) — без интернета, женский",
    "browser": "Голос Windows — без интернета, роботизированный",
}


def _voice_choice() -> str:
    p = VOICE.get("provider", "auto")
    if p == "yandex":
        return f"yandex:{VOICE.get('yandex_voice') or 'filipp'}"
    if p == "piper":
        return f"piper:{_piper_voice()}"
    if p == "silero":
        return f"silero:{_silero_voice()}"
    if p in ("microsoft", "auto"):
        return f"microsoft:{VOICE.get('microsoft_voice') or 'ru-RU-DmitryNeural'}"
    return "browser" if p == "browser" else p


def _apply_voice_choice(choice: str) -> bool:
    global PROVIDER
    if choice not in VOICE_CHOICES or choice == _voice_choice():
        return False
    if choice == "browser":
        VOICE["provider"] = "browser"
    else:
        svc, name = choice.split(":", 1)
        VOICE["provider"] = svc
        VOICE[{"yandex": "yandex_voice", "piper": "piper_voice", "silero": "silero_voice"}
              .get(svc, "microsoft_voice")] = name
        if svc == "piper" and not piper_ready(name):
            threading.Thread(target=piper_install, args=(name,), daemon=True).start()
        if svc == "silero" and not silero_tts.ready():
            threading.Thread(target=silero_tts.install, daemon=True).start()
    CONFIG["voice"] = VOICE
    PROVIDER = VOICE["provider"]
    return True


LAYOUT_FILE = ROOT / "data" / "layout.json"


def layout_read() -> dict:
    """Раскладка главного экрана (порядок и ширина панелей) — общая для всех окон Джарвиса."""
    try:
        data = json.loads(LAYOUT_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:  # noqa: BLE001
        print(f"[раскладка] Не смог прочитать {LAYOUT_FILE.name}: {e}")
        return {}


def layout_write(layout: dict) -> None:
    """Сохранить раскладку в data/layout.json (со страховочной копией .bak)."""
    LAYOUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LAYOUT_FILE.exists():
        try:
            LAYOUT_FILE.with_suffix(".json.bak").write_text(LAYOUT_FILE.read_text(encoding="utf-8"),
                                                            encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    tmp = LAYOUT_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(LAYOUT_FILE)


class LayoutIn(BaseModel):
    layout: dict = {}


@app.get("/api/layout")
def layout_get():
    return {"layout": layout_read()}


@app.post("/api/layout")
def layout_set(body: LayoutIn):
    """Окно прислало раскладку панелей — запоминаем и отдаём всем остальным окнам при загрузке."""
    data = body.layout if isinstance(body.layout, dict) else {}
    if len(json.dumps(data, ensure_ascii=False)) > 20000:      # защита от мусора
        return JSONResponse({"ok": False, "error": "слишком большая раскладка"}, status_code=400)
    try:
        layout_write(data)
    except Exception as e:  # noqa: BLE001
        print(f"[раскладка] Не смог сохранить: {e}")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return {"ok": True}


DEFAULTS = {"web": True, "follow_up": "always", "follow_up_sec": 5, "mini_orb": "auto", "model": "auto",
            "face_greet": True, "face_greet_min": 60, "music_player": "embedded", "voice_rate": "+0%", "voice_pitch": "+0Hz"}


def _get_setting(key):
    cur = CONFIG
    for k in SETTINGS_SPEC[key][0]:
        cur = cur.get(k) if isinstance(cur, dict) else None
        if cur is None:
            return DEFAULTS.get(key, "")
    return cur


@app.get("/api/settings")
def settings_get():
    out = {k: _get_setting(k) for k in SETTINGS_SPEC}
    out["voice_choice"] = _voice_choice()
    out["voice_choices"] = VOICE_CHOICES
    out["silero_status"] = silero_tts.status_text()
    return out


@app.post("/api/voice/preview")
def voice_preview():
    """Прослушать выбранный голос."""
    if PROVIDER == "silero" and not silero_tts.ready():
        global _silero_kick_at
        if silero_tts.STATE["status"] == "error":
            _silero_kick_at = 0.0                      # «Прослушать» — повторить установку сразу
        silero_stream_kick()
        return JSONResponse({"error": "silero", "msg": silero_tts.status_text()}, status_code=503)
    h = time.localtime().tm_hour
    hello = "Доброе утро" if 5 <= h < 12 else "Добрый день" if 12 <= h < 18 else "Добрый вечер" if h < 23 else "Доброй ночи"
    audio, who = synthesize(f"{hello}, {CONFIG.get('user_title', 'сэр')}. Так я теперь звучу. "
                            "Выручка сегодня — 48 500 ₽, записей — 21, первая в 9:30.", "ru")
    if not audio:
        return JSONResponse({"error": "голос не ответил", "who": who}, status_code=503)
    return Response(content=audio, media_type=voice_mime(who))


@app.post("/api/settings")
def settings_set(body: dict):
    changed = []
    if _apply_voice_choice(str((body or {}).get("voice_choice") or "")):
        changed.append("voice_choice")
    for key, val in (body or {}).items():
        spec = SETTINGS_SPEC.get(key)
        if not spec or not spec[1](val):
            continue
        cur = CONFIG
        for k in spec[0][:-1]:
            cur = cur.setdefault(k, {})
        if cur.get(spec[0][-1]) != val:
            cur[spec[0][-1]] = val
            changed.append(key)
    if changed:
        p = ROOT / "config.json"
        try:
            backup = p.with_suffix(".json.bak")
            backup.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            safe_io.write_text(p, json.dumps(CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            return {"ok": False, "error": str(e)}
    restart = [k for k in changed if k in ("mini_orb", "model", "web")]
    return {"ok": True, "changed": changed, "restart": restart}


@app.get("/api/conversation/current")
def conversation_current(id: str = ""):
    n = int((CONFIG.get("brain") or {}).get("feed_messages", 50) or 50)
    if id and id != CONV.current["id"]:            # окно показывает чат, в который сейчас уйдёт реплика (01.01.2027)
        c = CONV.find(id)[1] or (_LEFT.get(id) or {}).get("chat")
        if c:
            hide = bool((_LEFT.get(id) or {}).get("private"))
            return {"id": id, "messages": [] if hide else c.get("messages", [])[-n:], "private": hide,
                    "title": c.get("title", ""), "project": c.get("project"), "previous": False}
    msgs = [] if CONV.private else CONV.current.get("messages", [])[-n:]
    title, previous = CONV.current.get("title", ""), False
    # 18.12: если пустой чат открыт кнопкой «Новый чат» (или проект открыт заново) — экран пустой, как в Claude
    if not msgs and not CONV.private and getattr(CONV, "blank_id", None) != CONV.current.get("id"):
        # текущий разговор пуст и начат заново автоматически — показываем ленту последнего прошлого
        for it in CONV.list(2):
            if it["id"] != CONV.current["id"]:
                old = CONV.load(it["id"])
                if old and old.get("messages"):
                    msgs, title, previous = old["messages"][-n:], old.get("title", ""), True
                break
    return {"id": CONV.current["id"], "messages": msgs, "private": CONV.private, "title": title, "project": CONV.current.get("project"),
            "previous": previous}


class ControlIn(BaseModel):
    action: str
    arg: str = ""


# Кнопки окна могут делать только это (без подтверждений и без Claude)
CONTROLS = {"media": {"prev", "pause", "play", "next"}, "volume": None, "music": {"play", "stop", "window"},
            "tv": {"on", "off", "volume", "mute", "key", "app", "channel", "input"},
            "smart_home": {"on", "off", "scenario", "brightness"},
            "scene": {"run"},   # сцены — для камеры (face_unlock: узнал владельца → «работа»)
            "camera": {"stop", "control", "control_window", "face", "mesh", "hands", "qr", "status"}}


@app.post("/api/control")
def control(body: ControlIn):
    a, arg = body.action.strip(), body.arg.strip()
    agent.allow(True, "окно")        # кнопки окна нажимает сам пользователь; без этого разрешение бралось случайное
    if a == "cancel_reminder":
        r = next((x for x in CORE.reminders.items if str(x["id"]) == arg), None)
        if not r:
            return {"ok": False}
        if r.get("wake") and "wake" in PLUGINS:
            run_action("wake", f"cancel {arg}")
        else:
            CORE.reminders.cancel(arg)
        return {"ok": True}
    if a == "refresh":
        SLOW.kick(arg if arg in SLOW.data else "")
        return {"ok": True}
    if a == "brain":                          # кнопки «ИИ: Авто · Claude · Яндекс · DeepSeek…» в окне
        ok = BRAIN.set_pref(arg)
        return {"ok": ok, "say": "" if ok else ("ChatGPT по подписке ещё не подключён — запустите «Подключить ChatGPT по подписке.bat»."
                                                if arg == "chatgpt_sub" else
                                                "Этот резервный ИИ не подключён (нет ключа) — запустите «Подключить резервный ИИ»."),
                "brain": BRAIN.state()}
    if a in ("agent_engine", "agent_model"):  # главный экран: какой агент (Claude по подписке / Claude по API / DeepSeek) и модель Claude
        ok = agent.set_settings(CONFIG, engine=arg if a == "agent_engine" else None,
                                model=arg if a == "agent_model" else None, brain=BRAIN)
        why = ("Claude по подписке ещё не подключён — запустите в папке Джарвиса «Подключить Claude по подписке.bat»."
               if arg == "claude_sub" else
               "ChatGPT по подписке ещё не подключён — запустите в папке Джарвиса «Подключить ChatGPT по подписке.bat»."
               if arg == "chatgpt_sub" else
               "Агент Gemini не подключён (нет ключа GEMINI_API_KEY) — «Подключить резервный ИИ.bat» → 3."
               if arg == "gemini" else "Агент DeepSeek не подключён (нет ключа DEEPSEEK_API_KEY в keys.env).")
        return {"ok": ok, "say": "" if ok else why, "agent": agent.settings(CONFIG, BRAIN)}
    if a in ("agent_scheme", "agent_scheme_role"):   # «Схема» в окне: как работают агенты (16.12.2026)
        import agent_schemes
        ok = agent_schemes.set_scheme(arg) if a == "agent_scheme" else agent_schemes.set_role(arg)
        return {"ok": ok, "schemes": agent_schemes.state()}
    if a == "note_add":
        if arg:
            run_action("notes", f"add | {arg[:500]}")
        return {"ok": bool(arg)}
    if a == "note_del" and arg.isdigit():
        try:
            lines = [ln for ln in NOTES_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
            i = int(arg)
            if 0 <= i < len(lines):
                del lines[i]
                NOTES_FILE.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
                return {"ok": True}
        except OSError:
            pass
        return {"ok": False}
    if a in ("yougile_done", "yougile_add") and "yougile" in PLUGINS:
        mod = PLUGINS["yougile"]
        try:
            if a == "yougile_done":
                mod._req("PUT", f"tasks/{arg}", {"completed": True})
                say = "Готово."
            else:
                say = run_action("yougile", f"add | {arg[:300]}") or "Задача добавлена."
            SLOW.kick("yougile")
            return {"ok": True, "say": say if isinstance(say, str) else ""}
        except Exception as e:  # noqa: BLE001
            print(f"[окно] yougile: {e}")
            return {"ok": False, "say": "YouGile ответил ошибкой."}
    if a not in CONTROLS:
        return JSONResponse({"ok": False, "error": "нельзя"}, status_code=400)
    allowed = CONTROLS[a]
    if a == "volume":
        if not (arg.isdigit() or arg in ("up", "down", "mute")):
            return JSONResponse({"ok": False}, status_code=400)
    elif arg.split(" ")[0] not in allowed:
        return JSONResponse({"ok": False}, status_code=400)
    out = run_action(a, arg)
    if a == "smart_home":
        SLOW.kick("home")
    BRAIN.note(f"кнопка в окне: {a} {arg}".strip())
    return {"ok": True, "say": out if isinstance(out, str) else ""}
