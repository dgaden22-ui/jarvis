# ----------------------------------------------------------------- plugins
import voice_brief                              # вслух кратко, подробности на экране (31.12.2026)
import confirm_gate                             # «Верно?» перед записью, отправкой и удалением (28.12.2026)

_GATE = threading.local()                       # on — просьба из окна: важное переспрашиваем; ok — на это уже сказали «да»


PLUGIN_DIR = ROOT / "plugins"


def load_plugins(skip: set | None = None) -> dict:
    plugins = {}
    for f in sorted(PLUGIN_DIR.glob("*.py")):
        if f.name.startswith("_") or (skip and f.name in skip):
            continue  # файлы, начинающиеся с «_», — шаблоны, не загружаются
        try:
            spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{f.stem}", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            name = getattr(mod, "NAME", f.stem)
            if not hasattr(mod, "run"):
                print(f"[плагины] {f.name}: нет функции run(), пропускаю")
                continue
            plugins[name] = mod
        except Exception:  # noqa: BLE001
            print(f"[плагины] Ошибка в {f.name}:\n{traceback.format_exc()}")
    return plugins


PLUGINS = load_plugins()


try:
    import prompt_short                      # короткие описания действий — инструкция для Claude меньше, ответы быстрее
except Exception:  # noqa: BLE001
    prompt_short = None


def projects_store():
    """Проекты (панель слева в окне): один общий список на весь Джарвис."""
    obj = getattr(CORE, "projects", None)
    if obj is None:
        import projects_core
        obj = projects_core.Projects(CORE.conversations)
        CORE.projects = obj
    return obj


# 16.12.2026 (пункт 2): редкие действия с длинным описанием — в промпте одной строкой, полное описание по
# [[howto: имя]] (plugins/howto.py). Промпт мозга был 51 тыс. знаков, слабая модель теряла в нём главные правила.
COMPACT_ACTIONS = ("mcp", "skill", "stream_watch", "judo_cut", "judo_watch", "camera", "mood", "presence", "doc_scan",
                   "clinic_expenses", "agents", "translate", "tg_voice_card", "phone_routines", "focus_type", "tv_adb",
                   "meeting", "projects", "project", "call_digest", "study", "speech_fix", "memory_auto", "notes_tab")


def _first_sentence(desc: str, limit: int = 170) -> str:
    d = " ".join(str(desc or "").split())
    m = re.search(r"^(.{25,}?[.;:])\s", d + " ")
    d = m.group(1) if m else d
    return (d[:limit].rstrip(" ,;:") + "…") if len(d) > limit else d


def actions_help() -> str:
    lines = []
    compact = set((CONFIG.get("brain") or {}).get("compact_actions", COMPACT_ACTIONS))
    for name, mod in PLUGINS.items():
        desc = getattr(mod, "DESCRIPTION", "")
        example = getattr(mod, "EXAMPLE", "")
        if name in compact and "howto" in PLUGINS:
            lines.append(f"- {name}: {_first_sentence(desc)} Подробности и формат — [[howto: {name}]].")
            continue
        line = f"- {name}: {desc}"
        if example:
            line += f" Пример: {example}"
        if prompt_short and CONFIG.get("brain", {}).get("short_prompt", True):
            try:
                line = prompt_short.shorten(name, line)
            except Exception:  # noqa: BLE001
                pass
        lines.append(line)
    return "\n".join(lines) or "- (пока нет действий)"


TAG_RE = re.compile(r"\[\[\s*([A-Za-z0-9_]+)\s*(?::\s*(.*?))?\s*\]\]", re.S)
# <экран> … </экран> — подробный ответ: показывается в окне и на телефоне, но не озвучивается
SCREEN_RE = re.compile(r"<\s*экран\s*>(.*?)(?:<\s*/\s*экран\s*>|$)", re.S | re.I)
_SCREEN = threading.local()
# Номера и коды — глазам, а не ушам (31.12.2026)
CODES_HINT = ("Вслух не называй номера рейсов, броней, заказов, билетов, счетов, документов, места, адреса и ссылки, если "
              "пользователь не спросил именно их: они идут в <экран>.")
STEP_HINT = ("(Ответ прозвучит вслух: если пользователь не просил подробно, скажи только суть, одна-две короткие фразы, вместе до "
             "25 слов, без перечислений и без повтора уже сказанного; подробности — в блок <экран>. " + CODES_HINT + ")")
TYPED_HINT = ("\n(Это написано текстом, а не сказано голосом: если ответ развёрнутый или в нём перечисление, "
              "несколько цифр, имён или пунктов — дай его полностью в блоке <экран> с разметкой (списки, таблица, "
              "**жирный**), вслух — только суть, одна-две фразы, до 30 слов. Один факт — просто фразой, без блока. " + CODES_HINT + ")")
# Сказано голосом (05.12.2026): живая разговорная манера, как в голосовом режиме ChatGPT.
# Первая фраза — короткая: с неё начинается озвучка, пока ответ ещё пишется.
VOICE_HINT = (
    "\n(Сказано голосом — отвечай как в живом разговоре: вслух только суть, одна-две короткие фразы, вместе не больше "
    "25 слов; первая — сразу по делу, без вступлений вроде «Конечно, сэр» и без пересказа вопроса; без списков и "
    "перечислений. Всё, что длиннее, — в блок <экран>: пользователь скажет «подробнее», и он прозвучит целиком. "
    "Встречный вопрос — только если без ответа нельзя продолжить; не спрашивай «чем ещё помочь». Говори не ровно, а по "
    "смыслу, помечая отдельные фразы (пометка — внутри одного предложения): важное, цифры, сроки, предупреждения — "
    "{медленно}…{/}; хорошая новость, шутка, поздравление — {живо}…{/}; грустное или личное — {тихо}…{/}; {пауза} — перед "
    "главным. Обычные ответы — без пометок. " + CODES_HINT + ")")


# «Подробнее» (28.12.2026): вслух — всё, что в прошлом ответе ушло на экран
MORE_RE = re.compile(r"^\s*(?:джарвис[\s,]+)?(?:а\s+)?(?:(?:расскажи|давай|можно|скажи|ещ[её])\s+)?(?:по)?подробнее(?:\s+пожалуйста)?[\s.!?]*$"
                     r"|^\s*(?:джарвис[\s,]+)?(?:прочитай|прочти|озвучь)\s+(?:вс[её]|(?:вс[её]\s+)?(?:что\s+)?(?:с|на)\s+экран[ае]?)[\s.!?]*$", re.I)
LAST_SCREEN: dict = {}
_HEARD = threading.local()                      # как расслышана реплика: уверенность и другие варианты


def screen_speech(md: str) -> str:
    """Разметку экрана — в связный текст для голоса: таблицы и списки построчно, без кода."""
    md = re.sub(r"```.*?```", " ", md, flags=re.S)
    out = []
    for line in md.splitlines():
        t = line.strip()
        if not t or re.fullmatch(r"[|\s:—-]+", t):
            continue
        t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
        t = re.sub(r"^(?:[-*•+]|\d+[.)]|#+)\s+", "", t)
        t = ", ".join(c.strip() for c in t.strip("|").split("|") if c.strip())
        t = re.sub(r"[*_`#>]+", "", t).strip()
        if t:
            out.append(t if t[-1] in ".!?…:;," else t + ".")
    return speakable(" ".join(out))


def read_screen(text: str) -> str:
    """Просят подробностей, а они уже на экране (этот же чат, 15 минут) — вернуть их для голоса, иначе пусто."""
    if not MORE_RE.match(text) or time.time() - LAST_SCREEN.get("at", 0) > 900 or LAST_SCREEN.get("chat") != CONV.current.get("id"):
        return ""
    return screen_speech(LAST_SCREEN.pop("text", ""))


def night() -> bool:
    """Поздний вечер и ночь: говорим короче и тише. config.json: "evening": [22, 7]; false — выключить."""
    span = CONFIG.get("evening", [22, 7])
    if not (isinstance(span, list) and len(span) == 2):
        return False
    a, b, h = int(span[0]), int(span[1]), time.localtime().tm_hour
    return (h >= a or h < b) if a > b else a <= h < b


def voice_hint(text: str) -> str:
    if re.search(r"подробн|расскажи вс[её]|полностью|целиком|развернут|развёрнут", text, re.I):
        return "\n(Сказано голосом, просят подробно: расскажи вслух полно, связным рассказом простыми словами, без списков и таблиц.)"
    if night():
        return VOICE_HINT + "\n(Уже поздно, дома могут спать: одна спокойная фраза, до 12 слов, без {живо}.)"
    return VOICE_HINT


VOCAB_FILE = ROOT / "data" / "voice_words.json"  # имена и названия, которые распознавание путает: {"words": [...]}


def heard_hint(heard: dict | None) -> str:
    """Мозгу — что речь могла быть расслышана с ошибками: словарь имён, другие варианты, просьба переспросить."""
    words: list[str] = []
    try:
        words = [str(w) for w in json.loads(VOCAB_FILE.read_text(encoding="utf-8")).get("words", [])]
    except (OSError, ValueError, AttributeError):
        pass
    words += [w for w in FIXER.learned() if w not in words]
    out = ("\n(Текст распознан с голоса, слова и имена могут быть искажены. Бессмысленное слово замени на подходящее по "
           "смыслу и созвучию" + (": " + ", ".join(words[:120]) if words else "") + ". Если смысл остался неясен или от "
           "слова зависит действие (кому написать, что записать, удалить, оплатить) — не угадывай, переспроси одной фразой.")
    if heard and 0 < heard.get("conf", 0) < 0.6:
        out += " Эта реплика расслышана плохо."
        if heard.get("alts"):
            out += " Другие варианты: " + "; ".join(f"«{a}»" for a in heard["alts"]) + "."
    return out + ")"


# Запрос с телефона: Джарвис может управлять телефоном тегом [[phone: действие; параметр; …]] — тег не
# выполняется здесь, а уходит в ответ телефону (поле "phone"), и телефон выполняет его сам.
PHONE_HINT = """
[Это сказано в приложении на телефоне пользователя (Android). Телефоном ты управляешь тегом \
[[phone: действие; параметр; …]] — он выполнится на телефоне сразу после твоего ответа. Действия:
call; кому — позвонить (кому — как в контактах, в именительном падеже: «позвони маме» → мама; или номер)
Организации (клуб, магазин, клиника — не из контактов): сначала узнай номер поиском [[net: search | телефон <название> <город>]] и [[next]], \
а когда придёт результат — [[phone: call; +7…]] с номером. Не говори «звоню» и «соединяю», пока не поставил тег с номером.
callback — перезвонить последнему пропущенному · answer — ответить на входящий · hangup — сбросить \
· speaker; on|off — громкая связь
sms; кому; текст — отправить SMS сразу, без подтверждения (пользователь так разрешил)
tg_voice; кому — записать голосовое и отправить в Telegram (телефон сам скажет «говорите», запись до паузы)
whatsapp; кому; текст — открыть чат WhatsApp с готовым текстом
alarm; ЧЧ:ММ; подпись; дни (будни|выходные|пн,ср,пт — необязательно) · alarm_off; ЧЧ:ММ · alarms — показать список
timer; секунды; подпись
event; ГГГГ-ММ-ДД ЧЧ:ММ; минуты; название; место — добавить в календарь телефона
open; название приложения · navigate; адрес (или «дом», «клиника») · taxi; адрес
search; запрос · youtube; запрос · music; запрос (Яндекс Музыка) · web; ссылка
media; play|pause|next|prev · volume; up|down|mute|0-100 · ringer; normal|vibrate|silent · dnd; on|off
flashlight; on|off · brightness; 0-100 · panel; wifi|bluetooth|internet|nfc|volume (включает пользователь)
clip_to_pc — взять буфер телефона и положить в буфер компьютера · clip_from_pc — наоборот
Узнать (результат телефон пришлёт тебе следующим сообщением — тогда и ответь по существу): \
battery · storage · location · missed — пропущенные · notifications; от кого/приложение (можно пусто) \
· events; сегодня|завтра|ГГГГ-ММ-ДД — календарь телефона
Чтобы прислать на телефон файл с этого компьютера: [[sendfile: полный путь к файлу]].
Для действий «узнать» вслух скажи только «Сейчас посмотрю» и поставь тег. Для остальных — коротко подтверди.
Telegram-сообщение текстом: [[telegram: send | кому | текст]] — отправится сразу.]"""
_PHONE = threading.local()


def _phone_items() -> list:
    if not hasattr(_PHONE, "items"):
        _PHONE.items = []
    return _PHONE.items


def _screen_items() -> list:
    if not hasattr(_SCREEN, "items"):
        _SCREEN.items = []
    return _SCREEN.items


def plugin_ctx() -> dict:
    """Что получают умения: настройки, службы Джарвиса, другие умения и справку из интернета (BRAIN.lookup)."""
    return {"config": CONFIG, "root": ROOT, "core": CORE, "run_action": run_action, "speech_fixer": FIXER,
            "plugins": PLUGINS, "lookup": BRAIN.lookup, "brain": BRAIN, "ui_state": lambda: dict(UI_STATE),
            "handle_text": handle_text, "run_task": run_task, "reload_plugins": reload_plugins,
            "restart": restart_self,
            # 22.12: таблица или список к ответу умения — на экран, вслух не читается; typed — вопрос написан текстом
            "screen": lambda md: _screen_items().append(str(md)), "typed": bool(getattr(_SCREEN, "typed", False))}


def run_action(name: str, arg: str, done: list | None = None):
    """Выполнить одно действие (плагин). Возвращает текст для озвучки, None,
    или {"followup": данные} — тогда Claude ещё раз ответит по этим данным."""
    mod = PLUGINS.get(name)
    if not mod:
        print(f"[действие] Неизвестное действие: {name}")
        return None
    if getattr(mod, "POWER", False) and not agent.allowed()[0]:
        # умение меняет что-то на компьютере — только по просьбе самого пользователя (окно или его телефон)
        print(f"[действие] {name}: не из окна и не с телефона — не выполняю")
        return "Это умение работает только по вашей просьбе из окна Джарвиса или из приложения на телефоне."
    print(f"[действие] {name}: {arg}")
    ctx = plugin_ctx()
    stop = _slow_watch(name)
    try:
        params = len(inspect.signature(mod.run).parameters)
        out = mod.run(arg, ctx) if params >= 2 else mod.run(arg)
        if done is not None:
            done.append({"action": name, "arg": arg, "ok": True})
        if isinstance(out, dict):
            return out
        return humanize_error(str(out)) if out else None
    except Exception as e:  # noqa: BLE001
        print(f"[действие] Ошибка {name}: {e}")
        if done is not None:
            done.append({"action": name, "arg": arg, "ok": False})
        return f"Не получилось выполнить действие {name}: {_human_reason(str(e) + ' ' + type(e).__name__)}"
    finally:
        stop.set()


# ---------- долгие действия и понятные ошибки (16.12.2026, пункты 7 и 8)
SLOW_FIRST, SLOW_SECOND = 40, 150          # секунд: «ещё работаю» и «затянулось, могу передать агенту»
SLOW_SKIP = {"agent", "agents", "howto", "restart", "power", "wake", "pomodoro", "remind", "meeting", "dictation"}


def _slow_watch(name: str) -> threading.Event:
    """Пока умение работает: через 40 с — «ещё работаю», через 150 с — предложить передать задачу агенту."""
    stop = threading.Event()
    if name in SLOW_SKIP:
        return stop
    title = CONFIG.get("user_title", "сэр")
    talk = _cur_talk()                          # идёт разговор голосом — скажем в нём, а не после ответа

    def tell(text: str):
        if talk is not None and not talk.done and not talk.text_only:
            talk.filler(text)
        else:
            CORE.events.say(text)

    def watch():
        if stop.wait(SLOW_FIRST):
            return
        CORE.events.push({"type": "status", "text": f"Выполняю {name}… ({SLOW_FIRST} с)"})
        tell(f"Ещё работаю над этим, {title}.")
        if stop.wait(SLOW_SECOND - SLOW_FIRST):
            return
        CORE.events.push({"type": "status", "text": f"{name} идёт дольше {SLOW_SECOND // 60} мин"})
        tell(f"{title.capitalize()}, это затянулось. Если надоест ждать, скажите «передай агенту», "
             "и я поручу задачу агенту.")
        BRAIN.note(f"действие {name} шло дольше {SLOW_SECOND // 60} минут; если пользователь скажет «передай агенту» — "
                   "поручи ту же задачу агенту тегом [[agent: …]]")
    threading.Thread(target=watch, daemon=True, name=f"slow-{name}").start()
    return stop


ERR_HUMAN = [
    (r"getaddrinfo|11001|name or service not known|nodename|name resolution", "не нашёл сервер: похоже, нет интернета"),
    (r"10061|connection ?refused|actively refused|отверг запрос|ConnectError",
     "служба, к которой я обращаюсь, не отвечает. Обычно помогает перезапуск Джарвиса, а если нет — скажите «проверь себя»"),
    (r"10060|timed? ?out|timeout|время ожидания", "сервер не ответил вовремя, похоже, проблемы со связью"),
    (r"ssl|certificate|сертификат|unexpected_eof", "не получилось защищённое соединение, возможно, мешает VPN или прокси"),
    (r"\b401\b|unauthori[sz]ed|\b403\b|forbidden|invalid.{0,10}(?:key|token)",
     "сервис отказал в доступе: возможно, истёк вход или ключ"),
    (r"\b429\b|rate.?limit|quota|resource_exhausted|лимит", "превышен лимит запросов, нужно немного подождать"),
    (r"\b50[0234]\b|bad gateway|service unavailable|internal server error", "сервис сейчас сам неисправен"),
    (r"\b404\b|not found", "нужный адрес или объект не найден"),
    (r"filenotfound|no such file|cannot find the (?:file|path)|не удается найти", "нужный файл не найден"),
    (r"permissionerror|access is denied|отказано в доступе|winerror 5\b", "не хватает прав доступа"),
]
TECH_RE = re.compile(r"\[WinError \d+\]|\[Errno -?\d+\]|Traceback|HTTPStatusError|httpx\.|requests\.|urllib3|"
                     r"Max retries exceeded|Exception:|Error:|\w+Error\b|\w*Timeout\b|Техническая ошибка", re.I)


def _human_reason(raw: str) -> str:
    low = (raw or "").lower()
    for pat, human in ERR_HUMAN:
        if re.search(pat, low, re.I):
            return human + "."
    return "внутренняя ошибка в умении, подробности в журнале."


def humanize_error(text: str) -> str:
    """Технический текст ошибки (WinError, Traceback, httpx…) вслух не читаем: человеческая причина и что делать."""
    if not text or not TECH_RE.search(text):
        return text
    m = TECH_RE.search(text)
    head = text[:m.start()].rstrip(" :—-(\n")
    head = re.sub(r"(?:Техническая ошибка|Ошибка|ошибка)\s*[:—-]?\s*$", "", head).rstrip(" :—-(")
    print(f"[действие] ошибка (как есть): {text[:500]}")
    reason = _human_reason(text)
    if head and not head.endswith((".", "!", "?", "…")):
        head += "."
    return (f"{head} Не вышло: {reason}" if head else f"Не вышло: {reason}").strip()


# Пометки голоса (05.12.2026): {пауза}, {медленно}…{/}, {быстро}…{/}, {тихо}…{/}. Их понимает только Silero
# (переводит в SSML); на экране, в чате и для других голосов — убираются.
MARK_RE = re.compile(r"\{\s*(?:пауза|медленно|быстро|тихо|громко|живо|/)\s*\}", re.I)


def strip_marks(text: str) -> str:
    if not text or "{" not in text:
        return text
    t = MARK_RE.sub(" ", text)
    return re.sub(r"\s+([,.!?:;…])", r"\1", re.sub(r"[ \t]{2,}", " ", t)).strip()


def clean_text(reply: str) -> str:
    clean = TAG_RE.sub("", reply)
    clean = re.sub(r"[*_#`>]+", "", clean)          # остатки markdown
    return re.sub(r"\s{2,}", " ", clean).strip()


URL_RE = re.compile(r"(?:(?:https?://|www\.)|\b[\w-]+(?:\.[\w-]+)+/)[^\s«»\"'<>()\[\]]*", re.I)


def fix_tags(reply: str) -> str:
    """ИИ иногда закрывает тег одной скобкой или не закрывает вовсе: «[[agent: …]» — чиним, чтобы действие
    выполнилось, а не прозвучало вслух."""
    i = reply.rfind("[[")
    if i >= 0 and "]]" not in reply[i:] and re.match(r"\[\[\s*[A-Za-z0-9_]+\s*(?::|\]|$)", reply[i:]):
        reply = reply[:i] + reply[i:].rstrip().rstrip("]").rstrip() + "]]"
    return reply


PATH_RE = re.compile(r"(?<![\w])(?:[A-Za-z]:\\|\\\\)[^\s«»\"']*")


def speakable(text: str) -> str:
    """Убрать из озвучки ссылки, адреса, пути к файлам и служебные теги (на экране текст остаётся как есть)."""
    if not text:
        return text
    if "[[" in text or "<экран" in text.lower():
        text = re.sub(r"\[\[.*?(?:\]\]|$)", " ", fix_tags(text), flags=re.S)       # тег не озвучиваем
        text = re.sub(r"<\s*/?\s*экран\s*>", " ", text, flags=re.I)
    if ":\\" in text or "\\\\" in text:
        text = PATH_RE.sub(lambda m: re.search(r"[.,!?;:)]*$", m.group(0)).group(0), text)   # C:\Users\… — не читаем
    if "/" not in text and "www." not in text.lower():
        text = re.sub(r"\(\s*\)", "", text)
        return re.sub(r"\s+([,.!?:;…])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()
    # ссылку убираем, а точку или запятую после неё оставляем
    t = URL_RE.sub(lambda m: re.search(r"[.,!?;:]*$", m.group(0)).group(0), text)
    t = re.sub(r"«\s*»|\(\s*\)|\[\s*\]", "", t)
    t = re.sub(r"\s+([,.!?:;…])", r"\1", t)
    t = re.sub(r"([:,;])\s*([.!?])", r"\2", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" :;,-—")
    if t and t[-1].isalnum() and text.rstrip()[-1:] in ".!?»":
        t += "."
    return t if re.search(r"\w", t) else lang_mode.tr("Готово.")


def _blocked_unattended(name: str, arg: str) -> bool:
    """Без пользователя (поручения по расписанию) — никаких действий, требующих его «да»."""
    head = arg.split("|", 1)[0].strip().lower()
    return name in UNSAFE_SCHEDULED or "confirm" in head or name in ("skills", "routines")


def run_actions(reply: str, unattended: bool = False):
    """Находит теги [[имя: аргумент]], выполняет плагины.
    Возвращает: чистый текст, фразы для озвучки, выполненные действия,
    данные для следующего шага Claude (followup), фразы на других языках (say) и нужен ли ещё шаг ([[next]])."""
    outputs, done, followups, extra = [], [], [], []
    cont = False
    reply = fix_tags(reply)

    # Сначала прячем теги: текст тега может содержать «<экран>» (например, в задаче агенту «не ломать блок <экран>»),
    # и тогда SCREEN_RE разрезал тег пополам — действие не запускалось, а хвост тега попадал на экран (27.11).
    held: list[str] = []

    def _hold(m):
        held.append(m.group(0))
        return f"\x00T{len(held) - 1}\x00"
    reply = TAG_RE.sub(_hold, reply)
    put_back = lambda t: re.sub(r"\x00T(\d+)\x00", lambda x: held[int(x.group(1))], t)  # noqa: E731
    moved: list[str] = []

    def _grab(m):
        md = m.group(1)
        moved.extend(held[int(i)] for i in re.findall(r"\x00T(\d+)\x00", md))  # тег внутри <экран> — тоже выполнить
        md = re.sub(r"\x00T\d+\x00", "", md).strip()
        if md:
            _screen_items().append(md)
        return " "
    reply = SCREEN_RE.sub(_grab, reply)
    reply = put_back(reply) + ("".join(" " + t for t in moved))
    saved: list = []                                # что ответили записи в календарь и задачи: вслух — одной фразой
    ask: list = []                                  # важные действия, которые ждут «да»
    for m in TAG_RE.finditer(reply):
        name, arg = m.group(1), (m.group(2) or "").strip()
        if name == "next":
            cont = True
            continue
        if name == "phone":                         # выполнит телефон
            parts = [x.strip() for x in arg.split(";")]
            if parts and parts[0]:
                _phone_items().append({"action": parts[0].lower(), "args": parts[1:]})
                done.append({"action": "phone", "arg": arg, "ok": True})
            continue
        if name == "sendfile":                      # файл с компьютера → на телефон
            outputs.append(_send_file_to_phone(arg))
            continue
        if unattended and _blocked_unattended(name, arg):
            print(f"[агент] {name}: без пользователя не выполняю")
            outputs.append(f"(действие {name} без пользователя не выполняется)")
            continue
        if getattr(_GATE, "on", False) and not unattended and (name, arg) not in getattr(_GATE, "ok", ()):
            if name == "telegram" and re.match(r"send\s*\|", arg, re.I):      # из окна — через черновик: он назовёт адресата
                out = run_action(name, "draft" + arg[4:], done)
                if isinstance(out, str) and out.endswith("Отправить?"):
                    ask.append((name, "confirm", out))
                elif out:
                    outputs.append(str(out))
                continue
            q = confirm_gate.question(name, arg) if name in PLUGINS else ""
            if q:
                ask.append((name, arg, q))
                continue
        out = run_action(name, arg, done)
        if isinstance(out, dict):
            if "followup" in out:
                followups.append((name, str(out["followup"])))
            if "say" in out:
                extra.append({"text": str(out["say"]), "lang": out.get("lang", "ru")})
        elif out and lang_mode.for_brain(str(out)):    # умение ответило по-русски, а разговор английский
            followups.append((name, str(out)))
        elif out and not unattended and name in ("calendar", "yougile") and re.match(r"(?:add|move)\s*\|", arg, re.I):
            saved.append(str(out))
        elif out:
            brief = "" if unattended or name != "mail" else voice_brief.draft(str(out))
            if brief:                               # длинное письмо — на экран, вслух кому и начало
                _screen_items().append(str(out))
            outputs.append(lang_mode.tr(brief or str(out)))
    if saved:
        said, full = voice_brief.report(saved)
        outputs.append(said)
        if full:
            _screen_items().append(full)
    if ask:                                         # спрашиваем последним и дальше не идём, пока не ответят
        said, full = confirm_gate.hold(ask, CONV.current.get("id"))
        outputs.append(said)
        if full:
            _screen_items().append(full)
        return clean_text(reply), outputs, done, [], extra, False
    return clean_text(reply), outputs, done, followups, extra, cont


def agent_steps(brain, raw: str, unattended: bool = False, status=None):
    """Выполнить ответ Claude и, если нужно, следующие шаги: результаты действий уходят обратно Claude,
    он вставляет новые теги — и так до agent_steps (6) шагов. Возвращает фразы для ответа, действия, say."""
    clean, outputs, done, followups, extra, cont = run_actions(raw, unattended)
    parts = [clean]
    last = ""
    step, limit = 1, int(CONFIG.get("agent_steps", 6))
    while (followups or cont) and step < limit:
        step += 1
        data = "\n\n".join([f"[Результат действия {n}]\n{d}" for n, d in followups] +
                            [f"[Результат действия]\n{o}" for o in outputs])
        if status:
            status(f"Шаг {step}…")
        print(f"[агент] шаг {step}")
        if not unattended:
            data = (data or "(действия выполнены, данных нет)") + "\n\n" + STEP_HINT
        nxt = brain.followup("шаг", data or "(действия выполнены, данных нет)")
        clean, outputs, d2, followups, e2, cont = run_actions(nxt, unattended)
        done += d2
        extra += e2
        last = clean                          # промежуточные «теперь делаю…» не повторяем — только первое и итог
    if step > 1:
        parts.append(last)
    if followups or cont:
        print("[агент] достигнут предел шагов")
        parts.append("Не успел закончить за отведённые шаги — скажите, продолжить ли.")
    return [p for p in parts if p] + outputs, done, extra
