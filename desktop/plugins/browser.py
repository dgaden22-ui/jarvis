"""Встроенный браузер в окне Джарвиса (browser_core.py). Окно само переходит в режим «Браузер».

Простые команды выполняются сразу; «что на странице / перескажи / о чём видео» — текст страницы или расшифровка
видео уходит мозгу (followup); многошаговое — агенту браузера (выбран в окне браузера: DeepSeek или Claude).
"""
from __future__ import annotations

NAME = "browser"
DESCRIPTION = (
    "встроенный браузер в окне Джарвиса (пользователь его видит; окно само переходит в режим браузера). Аргумент через «|»: "
    "open | адрес или поисковый запрос — открыть; new | адрес — в новой вкладке; back; forward; reload; "
    "read — текст открытой страницы (чтобы пересказать, ответить на вопрос по ней); video — расшифровка открытого видео YouTube "
    "(пересказ, тезисы, «на какой минуте…»); close — выйти из режима браузера; "
    "task | задача — поручить агенту браузера многошаговую работу: найти и сравнить, пройти по ссылкам, заполнить форму, "
    "скачать файл, разобрать видео по кадрам. Аргумент task — полная самостоятельная формулировка (агент разговора не видит); "
    "«эта страница» = открытая сейчас. Если пользователь говорит «открой …» в режиме браузера — открывай здесь, а не open_site. "
    "chrome | задача — то же, но в НАСТОЯЩЕМ Chrome пользователя (расширение «Джарвис»: там он вошёл в почту, кабинеты "
    "поставщиков и т.д.) — когда он говорит «в хроме», «в моём браузере», «на сайте, где я вошёл», «отправь письмо через сайт»; "
    "chrome_read — текст страницы, открытой у него в Chrome сейчас (пересказать, ответить по ней). "
    "Реклама во встроенном браузере: adblock | on / off / status; adblock | allow | сайт — не резать рекламу на этом сайте "
    "(«эта страница» = открытая сейчас, можно без адреса); adblock | block | сайт — снова резать. "
    "passwords — перенести пароли из Chrome (файл .csv в «Загрузках», пользователь выгружает сам) в зашифрованное хранилище "
    "Джарвиса; файл потом удаляется. Вставляет их только кнопка 🔑 в окне браузера по нажатию человека; агент пароли не видит и не вводит."
)
EXAMPLE = "[[browser: open | youtube.com]]"


def run(arg: str, ctx: dict):
    import browser_core as bc
    br = bc.BR
    parts = [p.strip() for p in (arg or "").split("|", 1)]
    cmd = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    if cmd in ("chrome", "chrome_read", "хром"):
        return _chrome(cmd, rest, ctx)
    if cmd in ("adblock", "реклама"):
        return _adblock(rest)
    if cmd in ("passwords", "пароли"):
        try:
            return br.call(br.import_passwords(), 60)
        except Exception as e:  # noqa: BLE001
            return f"Импорт паролей: {str(e)[:200]}"
    if cmd not in ("open", "new", "back", "forward", "reload", "read", "video", "close", "task", "show") and not rest:
        cmd, rest = "open", arg or ""            # «[[browser: ya.ru]]»
    try:
        if cmd == "close":
            br.visible = False
            return None
        br.visible = True
        if cmd == "show":
            br.call(br.ensure(), 90)
            return None
        if cmd in ("open", "new"):
            msg = br.call(br.open(rest, new_tab=(cmd == "new")), 90)
            return None if msg.startswith("Открыто") else msg
        if cmd in ("back", "forward", "reload"):
            br.call(br.simple(cmd), 30)
            return None
        if cmd == "read":
            r = bc.tool_sync("browser_read", {"max_chars": 25000}, agent=False, timeout=60)
            return {"followup": r.get("text", "")}
        if cmd == "video":
            r = bc.tool_sync("browser_youtube_transcript", {}, agent=False, timeout=90)
            return {"followup": r.get("text", "")}
        if cmd == "task":
            import agent
            task = rest.strip()
            if not task:
                return "Не понял, что сделать в браузере."
            ok, source = agent.allowed()
            if not ok:
                return "Задания браузеру можно давать только из окна Джарвиса или из приложения на телефоне."
            config = dict(ctx.get("config") or {})
            core = ctx.get("core")
            if core is not None:
                config["_conversations"] = core.conversations
            eng = bc.settings()["engine"]
            try:
                import chrome_bridge
                chrome_bridge.job_chrome(False)       # обычное задание — во встроенном браузере
            except ImportError:
                pass
            br.call(br.ensure(), 90)
            agent.start(task, ctx.get("brain"), config, source=source or "окно", engine=eng, browser=True)
            return f"Поручил браузеру ({bc.ENGINE_NAMES.get(eng, eng)}). Ход видно в окне."
    except Exception as e:  # noqa: BLE001
        return f"Браузер: {str(e).splitlines()[0][:200]}"
    return "Не понял, что сделать в браузере."


def _adblock(rest: str) -> str:
    """Блокировка рекламы во встроенном браузере (adblock.py)."""
    import browser_core as bc
    a = [x.strip() for x in (rest or "status").split("|")]
    what, site = a[0].lower(), (a[1] if len(a) > 1 else "")
    if what in ("allow", "block", "unallow") and not site:
        try:
            site = bc.BR.page.url if bc.BR.page else ""
        except Exception:  # noqa: BLE001
            site = ""
    if what in ("on", "вкл", "включи"):
        r = bc.adblock_set(True)
    elif what in ("off", "выкл", "выключи"):
        r = bc.adblock_set(False)
    elif what == "allow":
        r = bc.adblock_set(allow=site)
    elif what in ("block", "unallow"):
        r = bc.adblock_set(unallow=site)
    else:
        r = bc.adblock_set()
    s = ("Блокировка рекламы включена" if r["on"] else "Блокировка рекламы выключена") + f" ({r['domains']} рекламных доменов)."
    if r["allow"]:
        s += " Без блокировки: " + ", ".join(r["allow"]) + "."
    if r.get("gpu"):
        s += " Браузер рисует: " + r["gpu"] + "."
    else:
        s += " Браузер ещё не запущен — чем он рисует (видеокарта или процессор), скажу после его запуска."
    return s


def _chrome(cmd: str, rest: str, ctx: dict):
    """Настоящий Chrome пользователя через расширение (chrome_bridge.py)."""
    import chrome_bridge as cb
    if not cb.CH.connected:
        return ("Chrome с расширением «Джарвис» не подключён. Откройте Chrome; если расширения ещё нет — "
                "запустите «Установить расширение Chrome.bat».")
    if cmd == "chrome_read":
        r = cb.CH.call("browser_read", {"max_chars": 25000, "active": True}, timeout=60)
        return {"followup": r.get("text", "")}
    import agent
    import browser_core as bc
    task = rest.strip()
    if not task:
        return "Не понял, что сделать в Chrome."
    ok, source = agent.allowed()
    if not ok:
        return "Задания браузеру можно давать только из окна Джарвиса или из приложения на телефоне."
    if agent.busy():
        return "Агент сейчас занят другим заданием — дождитесь или остановите его."
    config = dict(ctx.get("config") or {})
    core = ctx.get("core")
    if core is not None:
        config["_conversations"] = core.conversations
    eng = bc.settings()["engine"]
    cb.job_chrome(True)
    try:
        agent.start(task, ctx.get("brain"), config, source=source or "окно", engine=eng, browser=True)
    except Exception:
        cb.job_chrome(False)
        raise
    return f"Поручил Chrome ({bc.ENGINE_NAMES.get(eng, eng)}). Ход видно в Chrome, в группе вкладок «Джарвис»."
