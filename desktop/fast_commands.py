"""
Мгновенные команды: простые просьбы Джарвис выполняет сам, не спрашивая Claude, — за доли секунды.
Если команда не распознана или умение не справилось — фраза уходит к Claude как обычно.

Включается/выключается в config.json: "fast_commands": true/false.
"""
from __future__ import annotations

import random
import re
import time
from datetime import datetime
from pathlib import Path

TV_CONFIGURED = Path(__file__).resolve().parent / "data" / "tv.json"
CAL_CONFIGURED = Path(__file__).resolve().parent / "data" / "google_token.json"
TV = r"(?:телевизор\w*|телек\w*|телик\w*|теле\w*визор\w*|тв|tv|ти ви)"
ON = r"(?:включи|включить|включай|вруби|запусти)"
OFF = r"(?:выключи|выключить|выключай|отключи|отключить|выруби|погаси)"

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]

NUM_WORDS = {
    "одну": 1, "одна": 1, "один": 1, "минуту": 1, "две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5,
    "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "пятнадцать": 15, "двадцать": 20,
    "тридцать": 30, "сорок": 40, "пятьдесят": 50, "полчаса": 30,
}

SITES = {
    "ютуб": "youtube.com", "youtube": "youtube.com", "ютьюб": "youtube.com", "вк": "vk.com",
    "вконтакте": "vk.com", "почту": "mail.google.com", "gmail": "mail.google.com", "гугл": "google.com",
    "яндекс": "ya.ru", "кинопоиск": "kinopoisk.ru", "википедию": "ru.wikipedia.org",
}

# «открой …» с этими словами — не программа, пусть разбирается Claude
NOT_APPS = ("чат", "переписк", "заметк", "истори", "сценари", "режим", "файл", "отчёт", "отчет",
            "документ ", "папку ", "сайт", "страниц", "задач", "напоминан")


def _norm(text: str) -> str:
    t = text.lower().replace("ё", "е").strip()
    t = re.sub(r"[.!?,]+$", "", t)
    t = re.sub(r"^(пожалуйста|будь добр|слушай)[, ]+", "", t)
    t = re.sub(r"[, ]+(пожалуйста|плиз)$", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _ok(title: str) -> str:
    return random.choice([f"Готово, {title}.", "Сделано.", f"Да, {title}.", "Готово."])


def _number(word: str) -> int | None:
    if word.isdigit():
        return int(word)
    return NUM_WORDS.get(word)


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def PLUGIN_FLIGHT_NUM(t: str) -> str | None:
    """Номер рейса из фразы («су 1405», «SU1405», «эс 7 1234») — тем же разбором, что и в умении рейсов."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("jarvis_fc_flights", Path(__file__).resolve().parent / "plugins" / "flights.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.flight_number(t)
    except Exception:  # noqa: BLE001
        return None


# «покажи, где кнопка записать в 1с», «где тут поле поиска», «куда нажать сохранить в ворде» (18.12)
POINT_RE = re.compile(r"(?:(?:покажи|подскажи|покажи мне|покажи стрелкой)(?: мне)?,? )?(?:где|куда)(?: тут| здесь| у меня)?"
                      r"(?: находится| находятся)?"
                      r" (?:(?:нажать|жать|тыкать|кликнуть)(?: на)?(?: кнопк\w*)?|кнопк\w*|пол[еяю]|пункт\w*(?: меню)?|вкладк\w*|"
                      r"меню|ссылк\w*|значок|иконк\w*)"
                      r" (.+?)(?: (?:в|во) (?:окне |программе |приложении )?([^ ].{0,30}))?")


# «нажми на неё», «нажми её», «нажми эту кнопку», «жми» — то, что только что показали (18.12)
PRESS_V = r"(?:нажми|нажимай|жми|кликни|щелкни|ткни|тыкни)"
PRESS_IT_RE = re.compile(PRESS_V + r"(?: на)?(?: (?:нее|нее|ее|неё|её|него|это|эту|туда|сюда|ту|эту|показанн\w*))*"
                         r"(?: (?:кнопк\w*|пункт|вкладк\w*|ссылк\w*|значок))?")
# «нажми (на) кнопку входящие (в почте)» — по названию
PRESS_RE = re.compile(PRESS_V + r"(?: на)? (?:кнопк\w*|пункт\w*(?: меню)?|вкладк\w*|ссылк\w*|значок) "
                      r"(.+?)(?: (?:в|во) (?:окне |программе |приложении )?([^ ].{0,30}))?")


YT_WAIT = {"t": 0.0}       # Джарвис спросил «что набрать в поиске YouTube?» — следующая фраза и есть запрос
YT = r"(?:ютуб\w*|ютьюб\w*|ютюб\w*|youtube|you tube)"


def _cfg(key: str) -> str:
    """Значение из config.json (например, parking_phone — номер, на который звонить по «открой паркинг»)."""
    try:
        import json
        return str(json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8-sig")).get(key) or "")
    except Exception:  # noqa: BLE001
        return ""


def try_fast(text: str, run_action, title: str = "сэр") -> str | None:
    """Вернуть фразу для озвучки, если команда выполнена мгновенно, иначе None."""
    t = _norm(text)
    if not t:
        return None

    def act(name, arg="", say=None, fallthrough_prefixes=()):
        out = run_action(name, arg)
        if isinstance(out, str) and out.startswith(fallthrough_prefixes or ("\x00",)):
            return None
        if isinstance(out, dict):
            return None
        return out or say or _ok(title)

    # ---------- ответ на «Что набрать в поиске YouTube?» (минута на ответ)
    if YT_WAIT["t"] and time.time() - YT_WAIT["t"] < 60:
        YT_WAIT["t"] = 0.0
        q = re.sub(r"^(?:джарвис|дарвис|жарвис|джервис)[, ]+", "", t)
        if re.fullmatch(r"(?:отмена|отмени|не надо|ничего|неважно|забудь|стоп)", q):
            return "Хорошо, " + title + "."
        if len(q) <= 80:
            return act("youtube", q, f"Ищу на YouTube: «{q}».")

    # ---------- «останови наблюдение»: сразу, без ИИ — мозг 28.11 отвечал «остановил», не выполнив (j62)
    # j63: и внутри фразы («спасибо. останови наблюдение»), но не вопрос, не «не останавливай» и не «наблюдение 2»
    if (re.search(r"(?:^|[\s,.!;:—-])(?:останови|остановить|выключи|выключить|прекрати|прекратить|хватит|отмени|"
                  r"заверши|стоп)(?: все| всё)? (?:наблюдени\w*|слежк\w*|следить|отслеживани\w*)\b(?!\s*\d)", t)
            and "?" not in text and not re.search(r"\bне (?:останавлива|выключа|прекраща)", t)):
        return act("stream_watch", "stopall", "Остановил наблюдение.")

    # ---------- «открой паркинг»: сразу звоним на номер паркинга (без ИИ и интернета)
    if re.fullmatch(r"(?:джарвис[, ]+)?(?:открой|открыть|открывай) (?:паркинг|парковку)", t):
        out = run_action("phonecall", _cfg("parking_phone"))
        if isinstance(out, str) and out.startswith(("Не удалось", "Звонок через телефон работает")):
            return out
        return f"Открываю паркинг, {title}"

    # ---------- «что в Телеграме?» — сводка непрочитанного (18.12.2026, tg_features.digest; прочитанным не помечает)
    if re.fullmatch(r"(?:джарвис[, ]+)?(?:(?:а |ну )?(?:что|че|чё|что там)(?: у меня)?(?: нового| новенького| пишут)?"
                    r"(?: у меня)? (?:в|по) (?:телеграм\w*|телеге|телегр\w*)|(?:сводк\w*|непрочитанн\w*) (?:в |по )?"
                    r"(?:телеграм\w*|телеге))", t):
        return act("telegram", "digest", fallthrough_prefixes=("Не получилось", "Не удалось"))

    # ---------- рейсы (фраза может быть длинной: «скажи, не перенесли ли мой рейс су 1405 из Екатеринбурга»)
    if len(t) < 160 and re.search(r"\bрейс", t) and re.search(
            r"статус|провер|что с|как там|перенес|задерж|отмен|вылета|по расписанию|мой рейс|мои рейсы|ближайш|во сколько", t):
        fl = PLUGIN_FLIGHT_NUM(text)
        if fl:
            return act("flights", "check | " + fl)
        return act("flights", "all" if re.search(r"рейсы\b|рейсов\b|рейсами\b|рейсах\b", t) else "next")

    if len(t) > 60:
        return None

    # ---------- громкость
    if re.fullmatch(r"(сделай )?(погромче|громче|прибавь( звук)?)", t):
        return act("volume", "up", "Громче.")
    if re.fullmatch(r"(сделай )?(потише|тише|убавь( звук)?)", t):
        return act("volume", "down", "Тише.")
    if re.fullmatch(r"(выключи|отключи) звук|без звука|включи звук", t):
        return act("volume", "mute", "Хорошо.")
    m = re.fullmatch(r"(поставь |сделай )?громкость (на )?(\d{1,3})( процентов)?", t)
    if m:
        return act("volume", m.group(3), f"Громкость {m.group(3)}.")

    # ---------- музыка
    if re.fullmatch(r"(пауза|стоп|поставь на паузу|останови (музыку|видео)|стоп музыка|продолжи( музыку)?|сними с паузы)", t):
        return act("media", "pause", "Хорошо.")
    if re.fullmatch(r"(следующ\w+ (трек|песн\w+|видео)|переключи (трек|песню)|дальше трек)", t):
        return act("media", "next", "Следующий.")
    if re.fullmatch(r"(предыдущ\w+ (трек|песн\w+|видео)|верни (трек|песню))", t):
        return act("media", "prev", "Предыдущий.")

    # ---------- музыка на колонке Алисы: сценарии «Музыка на кухне», «Стоп на кухне» в «Доме с Алисой»
    m = re.fullmatch(r"(включи|поставь|выключи|останови) музыку (на|в|во) (?!ютуб|youtube|you tube|яндекс|yandex)(.+)", t)
    if m:
        place = f"{m.group(2)} {m.group(3)}"
        scen = ("музыка " if m.group(1) in ("включи", "поставь") else "стоп ") + place
        return act("smart_home", f"scenario | {scen}", "Хорошо.",
                   fallthrough_prefixes=("Не нашёл сценарий", "Умный дом ещё не подключён", "Доступ к умному дому"))

    # ---------- YouTube Music: «включи музыку», «включи песню …», «поставь … в ютуб музыке»
    if re.fullmatch(r"(выключи|закрой|убери) (музыку|музыка|ютуб музыку|youtube music)", t):
        return act("music", "stop", "Музыку выключил.")
    if re.fullmatch(r"(что (сейчас )?(играет|за песня|за трек)|какая (сейчас )?(песня|музыка) играет)", t):
        return act("music", "now")
    YTM = r"(?:в|на|из) (?:ютуб|ютьюб|ютюб|youtube|you tube) ?(?:музык\w*|мьюзик|music)"
    YT_ANY = r"(?:в|на|из) (?:ютуб\w*|ютьюб\w*|ютюб\w*|youtube|you tube)(?: ?(?:музык\w*|мьюзик|music))?"
    YAM = r"(?:в|на|из) (?:яндекс|yandex) ?(?:музык\w*|music)"
    if re.fullmatch(r"(?:лайкни|поставь лайк|лайк)(?: (?:этому )?(?:треку|песне|этот трек|эту песню))?"
                    r"|(?:добавь|сохрани) (?:этот трек|эту песню|трек|песню) в (?:любимые|избранное|мне нравится|лайки)", t):
        return act("music", "like")
    if re.fullmatch(r"(?:включи|поставь|запусти)(?: мне)? (?:мою |свою )?волну(?: " + YAM + r")?|моя волна", t):
        return act("music", "play моя волна")
    if re.fullmatch(r"(?:включи|поставь|запусти)(?: мне)? (?:мои |свои )?(?:лайки|лайкнутые|понравившиеся(?: треки| песни)?)"
                    r"(?: " + YAM + r")?", t):
        return act("music", "play мои лайки")
    if re.fullmatch(r"(?:включи|поставь|запусти)(?: мне)? (?:мою |мои )?(?:любимую музыку|любимое|любимые песни|любимую песню)", t):
        return act("music", "play")
    if re.fullmatch(r"(?:включи|поставь|запусти)(?: мне)? (?:музыку|музычку|что-нибудь послушать|какую-нибудь музыку)"
                    r"(?: " + YAM + r")?|(?:включи|запусти|открой) яндекс музыку", t):
        return act("music", "play")
    if re.fullmatch(r"(?:включи|поставь|запусти)(?: мне)? (?:музыку|музычку|что-нибудь|какую-нибудь музыку) " + YT_ANY
                    + r"|(?:включи|запусти) (?:ютуб|youtube) (?:музыку|мьюзик|music)", t):
        return act("music", "youtube")
    m = re.fullmatch(r"(?:включи|поставь|запусти|сыграй)(?: мне)? (.+?) " + YTM, t)
    if m:
        return act("music", "ytmusic " + m.group(1))
    # «включи (оригинальную) песню X на ютубе» и «включи на ютубе песню X» — сразу играет во встроенном браузере (31.12)
    SONG = r"(?:(?:эту|оригинальн\w+) )*(?:песню|песни|трек|композицию)"
    m = (re.fullmatch(r"(?:включи|поставь|запусти|сыграй)(?: мне)? " + SONG + r" (.+?) (?:в|на|из) " + YT, t)
         or re.fullmatch(r"(?:включи|поставь|запусти|сыграй)(?: мне)? (?:в|на|из) " + YT + " " + SONG + r" (.+)", t))
    if m:
        return act("music", "youtube " + m.group(1))
    m = re.fullmatch(r"(?:включи|поставь|запусти|сыграй)(?: мне)? (.+?) " + YAM, t)
    if m:
        return act("music", "play " + m.group(1))
    m = re.fullmatch(r"(?:включи|поставь|запусти|сыграй)(?: мне)? (?:(плейлист) |(?:(?:эту|оригинальную) )?(?:песню|песни|трек|треки|группу|"
                     r"исполнителя|альбом|музыку) )(.+)", t)
    if m:
        return act("music", "play " + ("плейлист " if m.group(1) else "") + m.group(2))

    # ---------- поиск видео на YouTube: «набери в поиске ютуба X», «найди на ютубе X», «найди X на ютубе»
    tt = re.sub(r"^(?:джарвис|дарвис|жарвис|джервис)[, ]+", "", t)
    m = (re.fullmatch(r"(?:набери|найди|поищи|ищи|вбей|введи|покажи)(?: мне)?(?: в поиске| в поиск)? (?:в |на |во )?" + YT
                      + r"(?: в поиске| поиск\w*)? (.+)", tt)
         or re.fullmatch(r"(?:набери|найди|поищи|вбей|введи|покажи)(?: мне)? (.+?) (?:в|на) " + YT + r"(?: в поиске)?", tt))
    if m and not re.search(r"музык|песн|трек", m.group(1)):
        YT_WAIT["t"] = 0.0
        return act("youtube", m.group(1), f"Ищу на YouTube: «{m.group(1)}».")
    if re.fullmatch(r"(?:набери|найди|поищи|вбей|введи)(?: что-нибудь)?(?: в поиске| в поиск)? (?:в |на )?" + YT
                    + r"(?: в поиске| поиск\w*)?", tt):
        YT_WAIT["t"] = time.time()
        return "Что набрать в поиске YouTube, " + title + "?"

    # ---------- камера: жесты и лицо (plugins/camera.py)
    if re.fullmatch(r"(?:включи|запусти)(?: управление)? жест\w*(?: рук\w*)?|(?:включи|запусти) управление жестами", t):
        return act("camera", "control")
    if re.fullmatch(r"(?:включи|запусти|открой|покажи)(?: мне)? (?:веб-?)?камеру", t):
        return act("camera", "control_window")
    if re.fullmatch(r"(?:покажи|открой) (?:моё |мое )?лицо(?: (?:в|на|с) камер\w*)?|кто (?:я|перед камерой)", t):
        return act("camera", "face")
    if re.fullmatch(r"(?:выключи|останови|отключи) (?:управление )?(?:жест\w*|камеру)", t):
        return act("camera", "stop")
    if re.fullmatch(r"(?:сделай|пришли|скинь|отправь|покажи)(?: мне)? (?:снимок|кадр|фото\w*|скриншот) (?:с|из|с веб-?) ?камер\w*", t):
        return act("camera", "snapshot")
    if re.fullmatch(r"(?:узнай меня|посмотри на меня|включи узнавание лица)", t):
        return act("camera", "unlock")

    # ---------- Google Календарь
    if CAL_CONFIGURED.exists() or CAL_CONFIGURED.with_name("google_script.json").exists():
        if re.fullmatch(r"(?:что у меня|какие (?:у меня )?планы|что (?:в|по) календар\w*|какие встречи|расписание)"
                        r"(?: (?:на )?(сегодня|завтра|неделю|эту неделю))?(?: в календаре)?", t):
            w = re.search(r"(сегодня|завтра|недел)", t)
            cmd = {"сегодня": "today", "завтра": "tomorrow", "недел": "week"}.get(w.group(1) if w else "сегодня", "today")
            return act("calendar", cmd, fallthrough_prefixes=("Google Календарь ещё не подключён",))
        if re.fullmatch(r"(?:какая |когда )?(?:следующая|ближайшая) (?:встреча|запись|событие)", t):
            return act("calendar", "next", fallthrough_prefixes=("Google Календарь ещё не подключён",))
        if re.fullmatch(r"(?:когда )?(?:я )?(?:свобод\w+|окно|окна)(?: (?:у меня )?(?:сегодня|завтра))?|(?:есть )?свободн\w+ (?:время|окн\w+)(?: (?:сегодня|завтра))?", t):
            from datetime import date as _d, timedelta as _td
            d = _d.today() + _td(days=1 if "завтра" in t else 0)
            return act("calendar", f"free | {d.isoformat()}", fallthrough_prefixes=("Google Календарь ещё не подключён",))

    # ---------- погода в другом месте: «какая погода в Швейцарии», «погода завтра в Цюрихе»
    m = re.fullmatch(r"(?:какая|что с|что по|скажи|расскажи)? ?погод\w*(?: (сейчас|сегодня|завтра))? (?:в|во|на) "
                     r"([а-яёa-z][а-яёa-z\- ]{1,40}?)(?: (сейчас|сегодня|завтра))?", t)
    if m:
        out = run_action("weather", f"{m.group(2)} | {m.group(1) or m.group(3) or 'сейчас'}")
        return out if isinstance(out, str) and out else None

    # ---------- погода (город — из настроек)
    m = re.fullmatch(r"(?:какая|что с|что по|скажи|расскажи)? ?погод\w*(?: на улице)?(?: (сейчас|сегодня|завтра))?(?: на улице)?", t)
    if m:
        out = run_action("weather", " | " + (m.group(1) or "сейчас"))
        return out if isinstance(out, str) and out else None

    # ---------- 1С клиники
    NO1C = ()          # если 1С не настроена — умение само скажет, что не так (а не Claude «нет доступа»)
    m = re.fullmatch(r"(?:сколько (?:у нас )?записей|какие записи|записи|кто записан|сколько пациентов)(?: в клинике)? (?:на )?(сегодня|завтра)(?: в клинике)?", t)
    if m:
        return act("onec", "today" if m.group(1) == "сегодня" else "tomorrow", fallthrough_prefixes=NO1C)
    m = re.fullmatch(r"(?:какая |сколько )?выручк\w*(?: в клинике)?(?: за)? ?(сегодня|вчера|эту неделю|неделю|прошлую неделю|этот месяц|месяц|прошлый месяц)?", t)
    if m:
        per = {None: "today", "сегодня": "today", "вчера": "yesterday", "эту неделю": "week", "неделю": "week",
               "прошлую неделю": "last_week", "этот месяц": "month", "месяц": "month", "прошлый месяц": "last_month"}[m.group(1)]
        return act("onec", "revenue | " + per, fallthrough_prefixes=NO1C)
    if re.fullmatch(r"(?:какие )?долги (?:у )?пациентов|кто (?:нам )?должен|должники|(?:сколько )?(?:нам )?должны пациенты", t):
        return act("onec", "debts", fallthrough_prefixes=NO1C)
    m = re.fullmatch(r"(?:сделай |покажи |открой |пришли |отправь )?отч[её]т (?:за )?(день|вчера|неделю|прошлую неделю|месяц|прошлый месяц)( в телеграм)?", t)
    if m:
        kind = {"день": "daily", "вчера": "daily", "неделю": "weekly", "прошлую неделю": "weekly", "месяц": "monthly",
                "прошлый месяц": "monthly"}[m.group(1)]
        return act("onec", f"report | {kind}" + (" | telegram" if m.group(2) else ""), fallthrough_prefixes=NO1C)

    # ---------- протокол встречи
    if re.fullmatch(r"(?:начни |включи |веди |запиши |записывай |сделай )(?:запись |протокол )?(?:встреч\w*|совещани\w*|разговор\w*|планерк\w*|протокол)", t):
        return act("meeting", "start")
    if re.fullmatch(r"(?:стоп|останови|закончи|заверши|прекрати) (?:запис\w*|протокол\w*|встреч\w*)(?: встречи)?|запись стоп", t):
        return act("meeting", "stop")
    if re.fullmatch(r"(?:добавь |отправь |перенеси )?задачи (?:из протокола|со встречи|с совещания)(?: в (?:ю ?гил|yougile|югайл|юджил|доску))?", t):
        return act("meeting", "tasks")

    # ---------- остаток на счёте клиники в СберБизнесе (банк, не баланс ИИ-сервисов)
    if re.fullmatch(r"(?:джарвис\w*[,\s]+)?(?:(?:какой|сколько|скажи|покажи)\s+)?(?:(?:у нас|сейчас)\s+)?"
                    r"(?:(?:остат\w*|денег|баланс\w*)\s+)?(?:на|в)\s+(?:расч[её]тн\w*\s+)?(?:сч[её]т\w*|сбер\w*|банк\w*)"
                    r"(?:\s+(?:клиники|в\s+сбер\w*|в\s+банк\w*|сбер\w*|банк\w*|сч[её]т\w*))*", t):
        return act("bank_balance", "")

    # ---------- расходы
    m = re.fullmatch(r"(?:я )?(?:потратил|потратила|заплатил|заплатила|оплатил|оплатила|отдал|отдала|купил|купила)\s+(.+)", t)
    if m and re.search(r"\d", m.group(1)):
        rest = m.group(1)
        am = re.search(r"\d[\d ]*(?:[.,]\d+)?\s*(?:тысяч\w*|тыс\.?|к\b|млн|миллион\w*)?(?:\s*(?:рублей|рубля|рубль|руб\.?|р\.?|₽))?", rest)
        what = (rest[:am.start()] + " " + rest[am.end():]) if am else rest
        what = re.sub(r"^\s*(?:на|за)\s+|\s+(?:на|за)\s*$", " ", what)
        what = re.sub(r"\s+(?:на|за)\s+", " ", " " + what + " ").strip()
        return act("expenses", f"add | {am.group(0) if am else rest} | | {what}")
    m = re.fullmatch(r"сколько (?:я )?(?:потратил|потратила|ушло|потрачено)(?: денег)?(?: на (.+?))?(?: (?:за|в|на) (сегодня|эту неделю|неделю|прошлую неделю|этом месяце|месяц|прошлом месяце|прошлый месяц|этом году|год))?", t)
    if m:
        per = {None: "month", "сегодня": "today", "эту неделю": "week", "неделю": "week", "прошлую неделю": "last_week",
               "этом месяце": "month", "месяц": "month", "прошлом месяце": "last_month", "прошлый месяц": "last_month",
               "этом году": "year", "год": "year"}[m.group(2)]
        return act("expenses", f"report | {per} | {m.group(1) or ''}")
    if re.fullmatch(r"(?:отмени|удали|убери) последн\w+ (?:расход|трат\w*|запись расход\w*)", t):
        return act("expenses", "undo")
    if re.fullmatch(r"(?:открой|покажи) (?:таблицу )?расход\w*", t):
        return act("expenses", "open", "Открываю.")

    # ---------- кто пользователь в 1С («запиши ко мне»)
    m = re.fullmatch(r"я в (?:1 ?с|1c|один ?эс|одинэс|1 эс)\s*[—–:,-]?\s*(?:это |значусь как |записан как )?([а-яa-z-]+(?: [а-яa-z.-]+){0,2})", t)
    if m:
        return act("booking", "me | " + m.group(1))

    # ---------- звонки администраторов
    if re.fullmatch(r"(?:как (?:сегодня )?отработали |отч[её]т по |итоги по |что со |покажи |разбор )?звонк\w*(?: (?:за )?(?:сегодня|день))?(?: администратор\w*)?", t) \
            or re.fullmatch(r"как (?:сегодня )?(?:отработали|работали) администратор\w*(?: сегодня)?", t):
        return act("calls", "report")
    if re.fullmatch(r"(?:проверь|диагностика) (?:разбор|анализ)\w* звонк\w*|почему не (?:разбираются|анализируются) звонки", t):
        return act("calls", "check")
    if re.fullmatch(r"(?:какие )?пропущенн\w+ звонк\w*(?: сегодня)?|кому не перезвонили\w*", t):
        return act("calls", "missed")

    # ---------- отзывы о клинике
    if re.fullmatch(r"(?:проверь |посмотри |какие |есть )?(?:новые )?отзыв\w*(?: о клинике| о нас| на клинику)?(?: есть)?", t):
        return act("reviews", "check")
    if re.fullmatch(r"(?:какой )?рейтинг (?:клиники|у клиники|у нас)", t):
        return act("reviews", "last")

    # ---------- поручения и свои умения
    if re.fullmatch(r"(?:какие (?:у меня |у тебя )?|мои |список |покажи )?поручени\w*(?: по расписанию)?", t):
        return act("routines", "list")
    if re.fullmatch(r"(?:какие |каким )?умени\w* ты (?:сделал|написал|научился)\w*|(?:список )?(?:твоих|своих) умений", t):
        return act("skills", "list")

    # ---------- основной / резервный «мозг»
    if re.fullmatch(r"(?:переключись|перейди|переключи(?:сь)?(?: мозг)?) на (?:резервн\w+|запасн\w+)(?: мозг| ии| ai)?", t):
        return act("brainswitch", "backup")
    if re.fullmatch(r"(?:вернись|переключись|перейди) (?:на|обратно на) (?:claude|клод\w*|основн\w+(?: мозг)?)|вернись обратно", t):
        return act("brainswitch", "main")
    if re.fullmatch(r"(?:какой|кто) (?:сейчас )?(?:мозг|ии|ai)(?: сейчас)?(?: работает| отвечает)?|кто (?:сейчас )?отвечает", t):
        return act("brainswitch", "status")

    # ---------- самодиагностика
    if re.fullmatch(r"(?:что (?:у тебя )?не работает|проверь себя|(?:сделай |запусти )?(?:само)?диагностик\w*|"
                    r"вс[её] ли (?:у тебя )?(?:работает|в порядке)|ты в порядке)", t):
        return act("diagnose", "")

    # ---------- поиск файлов на компьютере
    m = re.fullmatch(r"(?:найди|поищи|где)(?: мне)? (?:на компьютере )?(?:файл\w*|документ\w*)(?: на компьютере)? (.+)", t)
    if m:
        return act("files", "find | " + m.group(1))

    # ---------- время и дата
    if re.fullmatch(r"(который час|сколько (сейчас )?времени|какое (сейчас )?время|сколько время)", t):
        n = datetime.now()
        return f"Сейчас {n:%H:%M}, {title}."
    if re.fullmatch(r"(какое (сегодня )?число|какой сегодня день|какая сегодня дата|какое сегодня число)", t):
        n = datetime.now()
        return f"Сегодня {WEEKDAYS[n.weekday()]}, {n.day} {MONTHS[n.month - 1]}."

    # ---------- окна (13.12): «разверни своё окно», «сверни телеграм», «переключись на хром», «1С на весь экран».
    # Не нашлось или не вышло — плагин вернёт данные для мозга, и команда уйдёт мозгу (тот попробует другой путь).
    wt = re.sub(r"^(?:джарвис|дарвис|жарвис|джервис)[, ]+", "", t)
    if "?" not in text and len(wt.split()) <= 8:
        SELF = r"(?:(?:сво[её]|тво[её]|главн\w+|основн\w+)(?: (?:главн\w+|основн\w+))?(?: окно| окошко)?|окно (?:для )?(?:сво[её]|тво[её]|главн\w+|основн\w+)(?: (?:главн\w+|основн\w+))?|себя|джарвиса)"
        m = re.fullmatch(r"(откройся|развернись|покажись|поднимись|появись|раскройся|свернись|спрячься)(?: обратно| снова)?", wt)
        if m:
            hide = m.group(1) in ("свернись", "спрячься")
            return act("window", "minimize | себя" if hide else "show | себя",
                       ("Сворачиваюсь, " if hide else "Я здесь, ") + title + ".")
        m = re.fullmatch(r"(открой|разверни|покажи|подними|выведи|верни|восстанови|вытащи|достань|раскрой|сверни|спрячь|убери)"
                         r"(?: мне)? " + SELF + r"(?: обратно| снова)?( на весь экран)?", wt)
        if m:
            if m.group(1) in ("сверни", "спрячь", "убери"):
                return act("window", "minimize | себя", "Сворачиваюсь, " + title + ".")
            return act("window", ("maximize" if m.group(2) else "show") + " | себя", "Разворачиваю, " + title + ".")
        m = re.fullmatch(r"(сверни|разверни|переключись на|переключи на|перейди в|перейди на|вернись в|покажи окно|открой окно)"
                         r" (.+?)( на весь экран)?", wt)
        if m and not re.fullmatch(r"все(?: окна)?|окно|окна|окошко|экран", m.group(2)):
            verb, target = m.group(1), m.group(2)
            target = re.sub(r"^(?:окно|окошко|программу|приложение) ", "", target)
            cmd = "minimize" if verb == "сверни" else ("maximize" if m.group(3) else "show")
            return act("window", f"{cmd} | {target}", "Готово, " + title + ".")
        if re.fullmatch(r"(?:сверни|сверни это|сверни текущее) (?:окно|окошко)", wt):
            return act("window", "minimize", "Свернул.")
        if re.fullmatch(r"(?:разверни|разверни это) (?:окно|окошко)(?: на весь экран)?", wt):
            return act("window", "maximize", "Развернул.")

    # ---------- показать на экране, где кнопка (18.12): рамка и стрелка поверх программы — plugins/pointer.py.
    # Не нашлось — умение вернёт данные мозгу, и фраза уйдёт мозгу как обычно.
    m = POINT_RE.fullmatch(re.sub(r"^(?:джарвис|дарвис|жарвис|джервис)[, ]+", "", t))
    if m and "чтобы" not in m.group(1) and len(m.group(1).split()) <= 5:
        arg = m.group(1).strip(" «»\"'")
        if m.group(2):
            arg += " | " + m.group(2).strip(" «»\"'")
        return act("point", arg, "Показываю, " + title + ".")
    # «нажми на неё» после «покажи…», «нажми кнопку входящие (в почте)» (18.12) — нажимает то, что показали
    pt = re.sub(r"^(?:джарвис|дарвис|жарвис|джервис)[, ]+", "", t)
    if PRESS_IT_RE.fullmatch(pt):
        return act("point", "press")
    m = PRESS_RE.fullmatch(pt)
    if m and "чтобы" not in m.group(1) and len(m.group(1).split()) <= 5:
        arg = "press | " + m.group(1).strip(" «»\"'")
        if m.group(2):
            arg += " | " + m.group(2).strip(" «»\"'")
        return act("point", arg)

    # ---------- окна и компьютер
    if re.fullmatch(r"(сверни все( окна)?|покажи рабочий стол|убери все)", t):
        return act("window", "desktop", "Готово.")
    if re.fullmatch(r"заблокируй (компьютер|экран|пк|комп)", t):
        return act("lock_pc", "", "Блокирую.")
    if re.fullmatch(r"(сделай )?(скриншот|снимок экрана)", t):
        return act("screenshot", "", "Скриншот сохранён.")

    # ---------- таймер
    m = re.fullmatch(r"(поставь |заведи )?таймер на (\d+|\w+) ?(секунд\w*|минут\w*|час\w*)?", t)
    if m:
        n = _number(m.group(2))
        unit = m.group(3) or ("минут" if m.group(2) != "полчаса" else "минут")
        if n:
            if unit.startswith("сек"):
                secs, label = n, f"{n} {_plural(n, 'секунду', 'секунды', 'секунд')}"
            elif unit.startswith("час"):
                secs, label = n * 3600, f"{n} {_plural(n, 'час', 'часа', 'часов')}"
            else:
                secs, label = n * 60, f"{n} {_plural(n, 'минуту', 'минуты', 'минут')}"
            out = run_action("remind", f"+{secs} | таймер на {label} истёк")
            if out:
                return None
            return f"Таймер на {label}."

    # ---------- телевизор по сети (если подключён «Подключить телевизор.bat»); комната — необязательно:
    #            «включи телевизор в спальне», «выключи все телевизоры», «ютуб на телевизоре в гостиной»
    if TV_CONFIGURED.exists():
        TVW = r"(?:все |всех )?" + TV + r"(?: (?:в|во|на) ([а-яё]+))?"

        def where(m, gi):
            loc = m.group(gi) or ""
            if re.match(r"(все|всех) ", m.group(0).split(" ", 1)[-1]) or re.search(r"\bвсе телевизор", m.group(0)):
                loc = "все"
            return f" | {loc}" if loc else ""

        m = re.fullmatch(r"(" + ON + "|" + OFF + r") " + TVW, t)
        if m:
            return act("tv", ("on" if re.fullmatch(ON, m.group(1)) else "off") + where(m, 2), _ok(title),
                       fallthrough_prefixes=("Телевизор ещё не подключён", "Не знаю такой телевизор"))
        # «включи на нём ютуб», «открой там кинопоиск», «включи ютуб на нём» — «он» здесь телевизор
        HIM = r"(?:на нем|на нём|там|на него|на телеке|на ящике)"
        TVAPP = (r"(ютуб\w*|youtube|you tube|кинопоиск\w*|окко|okko|иви|ivi|винк|wink|кион|kion|"
                 r"вк видео|vk видео|нетфликс|netflix|плеер|hdmi|эйч ди эм ай)")
        m = re.fullmatch(r"(?:включи|открой|запусти|поставь|переключи на) (?:" + HIM + r" )?" + TVAPP + r"(?: " + HIM + r")?", t)
        if m and (HIM.strip("()?:") and re.search(HIM, t)):
            app = "input" if re.match(r"(hdmi|эйч)", m.group(1)) else "app " + m.group(1)
            return act("tv", app, "Открываю.", fallthrough_prefixes=("Не знаю приложение", "Не знаю такой телевизор"))
        m = re.fullmatch(r"(?:включи|открой|запусти|поставь) (.+?) (?:на|в) " + TVW, t)
        if m and not re.fullmatch(r"(звук|громкость)", m.group(1)):
            return act("tv", "app " + m.group(1) + where(m, 2), "Открываю.",
                       fallthrough_prefixes=("Не знаю приложение", "Не знаю такой телевизор"))
        m = re.fullmatch(r"(?:сделай )?(?:на )?" + TVW + r" (?:по)?(громче|тише)", t) or \
            re.fullmatch(r"(?:по)?(громче|тише) на " + TVW, t)
        if m:
            loud = "громче" in m.group(0).split(" ")[-1] or m.group(0).startswith(("громче", "погромче"))
            gi = 1 if m.re.pattern.startswith("(?:сделай") else 2
            return act("tv", ("volume up" if loud else "volume down") + where(m, gi), "Громче." if loud else "Тише.",
                       fallthrough_prefixes=("Не знаю такой телевизор",))
        m = re.fullmatch(r"(?:громкость|звук) (?:на )?" + TVW + r" (?:на )?(\d{1,3})", t)
        if m:
            return act("tv", "volume " + m.group(2) + where(m, 1), f"Громкость {m.group(2)}.")
        m = re.fullmatch(r"(?:выключи|включи) звук (?:на )?" + TVW, t)
        if m:
            return act("tv", "mute" + where(m, 1), "Хорошо.")
        m = re.fullmatch(r"(?:пауза|продолжи|стоп) (?:на )?" + TVW, t)
        if m:
            return act("tv", "key pause" + where(m, 1), "Хорошо.")
        if re.fullmatch(r"(?:следующий канал|переключи канал)", t):
            return act("tv", "channel up", "Следующий канал.")
        if re.fullmatch(r"предыдущий канал", t):
            return act("tv", "channel down", "Предыдущий канал.")

    # ---------- телевизор, когда он НЕ подключён напрямую: пробуем умный дом, иначе подскажем, как подключить
    m = re.fullmatch(r"(" + ON + "|" + OFF + r") " + TV + r"(?: .*)?", t)
    if m and not TV_CONFIGURED.exists():
        out = run_action("smart_home", ("on" if re.fullmatch(ON, m.group(1)) else "off") + " | телевизор")
        if isinstance(out, str) and out.startswith(("Не нашёл", "Умный дом ещё не подключён")):
            return ("Телевизор пока не подключён к Джарвису. Запустите в папке Джарвиса файл "
                    "«Подключить телевизор» — это займёт пару минут.")
        return out or _ok(title)

    # ---------- свет и устройства умного дома
    m = re.fullmatch(r"(включи|выключи) (свет|люстру|лампу|ночник|торшер|гирлянду|телевизор|кондиционер|розетку|увлажнител\w*|очистител\w*)( .*)?", t)
    if m:
        what = (m.group(2) + (m.group(3) or "")).strip()
        cmd = "on" if m.group(1) == "включи" else "off"
        return act("smart_home", f"{cmd} | {what}", _ok(title),
                   fallthrough_prefixes=("Умный дом ещё не подключён", "Не нашёл", "Доступ к умному дому"))

    # ---------- увлажнитель (умный дом Яндекса): влажность, режим, состояние — 06.12
    SH_SKIP = ("Умный дом ещё не подключён", "Не нашёл", "Доступ к умному дому")
    PLACE = r"(?: (?:в|во|на) ([а-яa-z]+))?"
    m = (re.fullmatch(r"(?:поставь|установи|сделай|выстави|держи) (?:целевую )?влажность" + PLACE +
                      r" (?:на |в )?(\d{2}|[а-я]+)(?: процент\w*| %|%)?" + PLACE, t)
         or re.fullmatch(r"(?:поставь |установи |настрой )?увлажнител\w*" + PLACE +
                         r" на (\d{2}|[а-я]+)(?: процент\w*| %|%)" + PLACE, t))
    if m:
        n = _number(m.group(2))
        if n:
            room = m.group(1) or m.group(3) or ""
            return act("smart_home", f"humidity | увлажнитель {room}".rstrip() + f" | {n}", fallthrough_prefixes=SH_SKIP)
    m1 = re.fullmatch(r"(?:поставь|включи|переключи|сделай|установи) (?:на )?([а-я]+) режим(?: на| у| для)? увлажнител\w*" + PLACE, t)
    m2 = re.fullmatch(r"(?:поставь|переключи|включи) увлажнител\w*" + PLACE + r" (?:в|на) ([а-я]+) режим", t)
    if m1 or m2:
        mode, room = (m1.group(1), m1.group(2)) if m1 else (m2.group(2), m2.group(1))
        return act("smart_home", f"mode | увлажнитель {room or ''}".rstrip() + f" | {mode}", fallthrough_prefixes=SH_SKIP)
    m = (re.fullmatch(r"(?:поставь|включи|сделай|переключи)(?: на)? (\w+) скорост\w*(?: на| у| для)? увлажнител\w*" + PLACE, t)
         or re.fullmatch(r"(?:поставь |включи |сделай )?скорост\w* (\w+)(?: на| у| для)? увлажнител\w*" + PLACE, t))
    if m:
        return act("smart_home", f"mode | увлажнитель {m.group(2) or ''}".rstrip() + f" | {m.group(1)}", fallthrough_prefixes=SH_SKIP)
    m = re.fullmatch(r"(включи|выключи|отключи) (подсветку|ионизацию|ионизатор|теплый пар|подогрев|звук)(?: на| у| в)? увлажнител\w*" + PLACE, t)
    if m:
        return act("smart_home", f"toggle | увлажнитель {m.group(3) or ''}".rstrip() + f" | {m.group(2)} | "
                   + ("on" if m.group(1) == "включи" else "off"), fallthrough_prefixes=SH_SKIP)
    m = (re.fullmatch(r"(?:какая|сколько)(?: сейчас)? влажность(?: сейчас)?(?: (?:дома|в доме|в квартире))?" + PLACE + r"(?: сейчас)?", t)
         or re.fullmatch(r"(?:что|как)(?: там)? (?:с )?увлажнител\w*" + PLACE, t)
         or re.fullmatch(r"увлажнител\w*" + PLACE + r" (?:включен\w*|работает)", t))
    if m and "улиц" not in t:
        room = m.group(1) or ""
        if room in ("доме", "квартире"):
            room = ""
        return act("smart_home", f"state | увлажнитель {room}".rstrip(), fallthrough_prefixes=SH_SKIP)

    # ---------- открыть сайт или программу
    m = re.fullmatch(r"(открой|запусти|включи) (.+)", t)
    if m:
        target = m.group(2).strip()
        if any(w in target + " " for w in NOT_APPS) or len(target.split()) > 3:
            return None
        if target in SITES:
            return act("open_site", SITES[target], "Открываю.")
        if m.group(1) == "включи":
            return None   # «включи музыку», «включи новости» — пусть решает Claude
        return act("open_app", target, "Открываю.", fallthrough_prefixes=("Не нашёл",))

    return None
