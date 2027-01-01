# ----------------------------------------------------------------- brain
BRAIN = Brain(CONFIG, actions_help(), memory=CORE.memory.all)
import face_greet                                  # «[Камера: кто перед компьютером]» после перерыва, 03.12.2026
face_greet.init(CONFIG)
BRAIN.cam_hint = face_greet.pending_note
import chat_store
BRAIN.chat_ctx = chat_store.ChatContext(CORE.conversations, CONFIG)   # контекст — только текущий chat_id (+проект)

# ---------------------------------------------------------------- поручения без пользователя
BG_BRAIN: Brain | None = None
BG_LOCK = threading.Lock()
UNATTENDED_NOTE = (
    "[ПОРУЧЕНИЕ ПО РАСПИСАНИЮ «{title}». Пользователя рядом нет: не задавай вопросов; действия, требующие "
    "подтверждения, недоступны. Выполни поручение — можно в несколько шагов (теги действий и [[next]]) — и в конце "
    "коротко сообщи результат, обращаясь к пользователю. Если это проверка условия и сообщать нечего, ответь ровно "
    "одним словом SILENT. Если для поручения нужен агент (работа с файлами, программами, долгая задача) — поставь "
    "[[agent: …]]: он получит текст поручения пользователя и сам пришлёт итог; тогда больше ничего не пиши.]\n"
)


def run_task(task: str, title: str = "Поручение") -> str:
    """Выполнить поручение отдельным «мозгом» (не вмешиваясь в текущий разговор). Пустая строка — сообщать нечего."""
    global BG_BRAIN
    with BG_LOCK:
        if BG_BRAIN is None:
            cfg = json.loads(json.dumps(CONFIG))
            b = cfg.setdefault("brain", {})
            b["live"] = False
            if str(b.get("cli_model", "auto")) in ("auto", "haiku"):
                b["cli_model"] = "sonnet"            # поручения — всегда модель поумнее
            BG_BRAIN = Brain(cfg, actions_help(), memory=CORE.memory.all)
        BG_BRAIN.reset()
        BG_BRAIN.pref, BG_BRAIN.backup_until = BRAIN.pref, BRAIN.backup_until   # тот же выбор ИИ, что в окне
        raw = BG_BRAIN.ask(UNATTENDED_NOTE.format(title=title) + task)
        parts, _, _ = agent_steps(BG_BRAIN, raw, unattended=True)
        text = speakable(" ".join(p for p in parts if p).strip())
        print(f"[поручение] {title}: {text[:200]}")
        if not text or "SILENT" in text and len(text.replace("SILENT", "").strip(" .,!")) < 3:
            return ""
        return text.replace("SILENT", "").strip()


def reload_plugins() -> list[str]:
    """Перечитать умения (Джарвис научился новому) и обновить список действий у «мозга»."""
    global BG_BRAIN
    before = set(PLUGINS)
    for n in [n for n, m in PLUGINS.items() if not Path(getattr(m, "__file__", "") or "x").exists()]:
        PLUGINS.pop(n)                        # файл умения убрали — убираем и умение
    known = {Path(getattr(m, "__file__", "") or "").name for m in PLUGINS.values()}
    PLUGINS.update(load_plugins(skip=known))  # загружаем только новые файлы, работающие умения не трогаем
    BRAIN.rebuild(actions_help())
    BG_BRAIN = None
    added = [n for n in PLUGINS if n not in before]
    for n in added:
        if hasattr(PLUGINS[n], "start"):
            try:
                PLUGINS[n].start(plugin_ctx())
            except Exception as e:  # noqa: BLE001
                print(f"[умения] {n}: start не удался: {e}")
    return added
CORE.reminders.action_runner = lambda n, a: run_action(n, a, [])
try:
    from win_utils import wake_screen
    CORE.reminders.on_wake = wake_screen
except Exception:  # noqa: BLE001
    pass
CONV = CORE.conversations
import chat_sync                                   # событие «новое сообщение в чате» → websocket /ws/chats
chat_sync.install(CONV)

# ---------- режим сна: «я спать» — до утра без уведомлений и без отклика на слово «Джарвис»
import sleep_mode
sleep_mode.init()
CORE.events.gate = sleep_mode.hold_say


def _sleep_ended(summary: str, n: int):
    title = CONFIG.get("user_title", "сэр")
    text = f"Доброе утро, {title}. " + (summary if summary else "Ночь прошла спокойно — уведомлений не было.")
    CONV.add("assistant", text)
    if summary:
        BRAIN.note(f"Пока пользователь спал, пришли уведомления: {summary[:1500]}")
        tg = PLUGINS.get("tgbot") if "PLUGINS" in globals() else None
        if tg and getattr(tg, "configured", lambda: False)():
            try:
                tg.send("🌅 " + text, urgent=True)
            except TypeError:
                tg.send("🌅 " + text)
    CORE.events.push({"type": "sleep", "until": 0, "text": text})


sleep_mode.HOOKS["on_end"] = _sleep_ended


def _sleep_command(text: str) -> str | None:
    """«Иду спать» / «доброе утро» → ответ, или None — это не про сон."""
    title = CONFIG.get("user_title", "сэр")
    if sleep_mode.STOP_RE.match(text):
        if not sleep_mode.active():
            return None                                  # обычное «доброе утро» — пусть ответит мозг
        sleep_mode.stop()
        return f"Доброе утро, {title}. Режим сна выключен — сводка за ночь в чате."
    m = sleep_mode.START_RE.match(text)
    if not m:
        return None
    rest = m.group("rest") or ""
    until = sleep_mode.parse_until(rest, str((CONFIG.get("sleep") or {}).get("until") or "08:00"))
    sleep_mode.start(until)
    hhmm = time.strftime("%H:%M", time.localtime(until))
    extra = ""
    if re.search(r"разбуди|буди|будильник", rest, re.I):
        CORE.reminders.add(until, "[сон] доброе утро! Пора вставать.")
        extra = f" В {hhmm} разбужу."
    CORE.events.push({"type": "sleep", "until": until})
    return (f"Спокойной ночи, {title}. До {hhmm} молчу: уведомления придержу до утра, на «Джарвис» не отзываюсь."
            f"{extra}")



# Автоматический новый разговор: длинная история замедляет каждый ответ Claude.
# config.json → "brain": {"new_conversation_days": 3} (0 — выключить). Факты из «запомни» сохраняются.
NEW_CONV_DAYS = float((CONFIG.get("brain") or {}).get("new_conversation_days", 3) or 0)
NEW_CONV_IDLE_MIN = 60   # начинаем новый, только если с вами не говорили хотя бы час


def _conv_started(c: dict) -> float:
    if c.get("started"):
        return float(c["started"])
    try:
        from datetime import datetime as _dt
        return _dt.strptime(c["id"], "%Y%m%d-%H%M%S").timestamp()
    except Exception:  # noqa: BLE001
        return time.time()


def auto_new_conversation(startup: bool = False) -> bool:
    """Если разговору больше NEW_CONV_DAYS суток и сейчас пауза — начать новый."""
    c = CONV.current
    if NEW_CONV_DAYS <= 0 or not c or not c.get("messages"):
        return False
    age_days = (time.time() - _conv_started(c)) / 86400
    if age_days < NEW_CONV_DAYS:
        return False
    if not startup and (time.time() - float(c.get("updated", 0)) < NEW_CONV_IDLE_MIN * 60 or BRAIN.lock.locked()):
        return False                          # идёт разговор или Claude сейчас думает — подождём
    print(f"[разговор] Разговору {age_days:.1f} сут. — начинаю новый, чтобы Claude отвечал быстрее.")
    BRAIN.reset()
    CONV.new()
    if not startup:
        CORE.events.push({"type": "chat"})    # окно узнаёт новый чат, иначе писало бы в старый
        BRAIN.warmup()
    return True


def _auto_new_loop():
    while True:
        time.sleep(600)
        try:
            auto_new_conversation()
        except Exception as e:  # noqa: BLE001
            print(f"[разговор] автоновый разговор: {e}")


auto_new_conversation(startup=True)
# Продолжаем последний разговор с того места, где остановились
BRAIN.restore(CONV.current.get("session_id"), CONV.current.get("messages", []))
