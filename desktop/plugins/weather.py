"""Погода: сейчас, сегодня и завтра.

Почему был сбой: погодные сервисы запрашивались одним httpx.get с таймаутом 10 секунд.
Трафик на компьютере идёт через локальный VPN-туннель (Hiddify / SotaVPN / FlClash,
интерфейс sing-tun «tun0»), и рукопожатие TLS иногда не успевает за 10 секунд — в логе
Джарвиса это видно как
    [окно] weather: _ssl.c:1126: The handshake operation timed out
    [погода] Open-Meteo не ответил: _ssl.c:1126: The handshake operation timed out
API самих сервисов не менялись и не блокируются (проверено: ответ 200), страдали только
короткие таймауты и отсутствие повторов.

Что изменено:
  • все запросы идут через _get(): несколько попыток, увеличенный таймаут, trust_env=False
    (настройки HTTP-прокси из окружения не нужны — VPN работает на уровне сети);
  • сервисы перебираются по цепочке: Open-Meteo → MET Norway (met.no) → wttr.in;
  • геокодинг с повтором и запасным вариантом через Nominatim (OpenStreetMap);
  • «сегодня/завтра» теперь умеет и резервный сервис, а не только «сейчас».
"""
import urllib.parse

import httpx

import lang

NAME = "weather"
DESCRIPTION = ("погода в ЛЮБОМ городе или стране мира (сейчас, сегодня, завтра) — для погоды всегда используй это "
               "действие, а не поиск в интернете. Аргумент: место по-русски в именительном падеже (Москва, Цюрих, "
               "Швейцария — для страны возьмётся её главный город) — можно пустым, тогда город из настроек; через «|» "
               "когда: сейчас (по умолчанию), сегодня или завтра. Результат будет произнесён сам.")
EXAMPLE = "[[weather: Екатеринбург | завтра]]"

UA = {"User-Agent": "Jarvis/1.0"}

# Через VPN-туннель короткие таймауты давали handshake timeout — увеличили и добавили повторы.
TIMEOUT = 20        # секунд на попытку
TRIES = 3           # попыток на каждый адрес
RETRY_PAUSE = 0.8   # пауза между попытками

# Коды погоды WMO → по-русски
WMO = {
    0: "ясно", 1: "в основном ясно", 2: "переменная облачность", 3: "пасмурно",
    45: "туман", 48: "туман с изморозью",
    51: "слабая морось", 53: "морось", 55: "сильная морось", 56: "ледяная морось", 57: "сильная ледяная морось",
    61: "небольшой дождь", 63: "дождь", 65: "сильный дождь", 66: "ледяной дождь", 67: "сильный ледяной дождь",
    71: "небольшой снег", 73: "снег", 75: "сильный снег", 77: "снежная крупа",
    80: "кратковременный дождь", 81: "ливень", 82: "сильный ливень",
    85: "снегопад", 86: "сильный снегопад",
    95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом",
}

# Обозначения MET Norway → ближайший код WMO, чтобы описание бралось из одной таблицы
METNO_TO_WMO = {
    "clearsky": 0, "fair": 1, "partlycloudy": 2, "cloudy": 3, "fog": 45,
    "lightrain": 61, "rain": 63, "heavyrain": 65, "lightrainshowers": 80,
    "rainshowers": 81, "heavyrainshowers": 82, "lightsleet": 66, "sleet": 66,
    "lightsnow": 71, "snow": 73, "heavysnow": 75, "lightsnowshowers": 85,
    "snowshowers": 86, "rainandthunder": 95, "sleetandthunder": 96, "snowandthunder": 99,
}


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _deg(n) -> str:
    n = round(n)
    sign = "плюс " if n > 0 else ("минус " if n < 0 else "")
    return f"{sign}{abs(n)} {_plural(n, 'градус', 'градуса', 'градусов')}"


def _deg_from(n) -> str:
    """«от минус 4 градусов до плюс 1 градуса» — после «от/до» нужен родительный падеж."""
    n = round(n)
    sign = "плюс " if n > 0 else ("минус " if n < 0 else "")
    word = "градуса" if abs(n) % 10 == 1 and abs(n) % 100 != 11 else "градусов"
    return f"{sign}{abs(n)} {word}"


def _wind(ms) -> str:
    w = round(ms)
    return f"ветер {w} {_plural(w, 'метр', 'метра', 'метров')} в секунду"


# ------------------------------------------------------------------ сеть
def _get(url: str, params: dict | None = None, headers: dict | None = None, timeout: int = TIMEOUT):
    """GET с повторами: через VPN рукопожатие TLS иногда не успевает с первого раза.

    trust_env=False — переменные прокси окружения игнорируем: VPN работает на уровне сети,
    а устаревший HTTP_PROXY (от закрытого VPN-клиента) как раз и рвёт запросы.
    """
    last = None
    for attempt in range(TRIES):
        try:
            with httpx.Client(timeout=timeout, trust_env=False,
                              headers={**UA, **(headers or {})}, follow_redirects=True) as c:
                r = c.get(url, params=params)
                r.raise_for_status()
                return r
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < TRIES - 1:
                print(f"[погода] попытка {attempt + 1} не удалась ({type(e).__name__}), повторяю…")
    raise last


# ------------------------------------------------------------------ где мы
# Страна → город, по которому говорим погоду (геокодер на страну даёт её «центр», а не город)
COUNTRY_CITY = {
    "швейцария": "Цюрих", "германия": "Берлин", "франция": "Париж", "италия": "Рим", "испания": "Мадрид",
    "австрия": "Вена", "чехия": "Прага", "польша": "Варшава", "нидерланды": "Амстердам", "голландия": "Амстердам",
    "бельгия": "Брюссель", "великобритания": "Лондон", "англия": "Лондон", "португалия": "Лиссабон",
    "греция": "Афины", "турция": "Стамбул", "сербия": "Белград", "черногория": "Тиват", "хорватия": "Загреб",
    "венгрия": "Будапешт", "финляндия": "Хельсинки", "швеция": "Стокгольм", "норвегия": "Осло", "дания": "Копенгаген",
    "оаэ": "Дубай", "эмираты": "Дубай", "египет": "Хургада", "таиланд": "Бангкок", "тайланд": "Бангкок",
    "китай": "Пекин", "япония": "Токио", "корея": "Сеул", "индия": "Нью-Дели", "вьетнам": "Ханой",
    "казахстан": "Астана", "узбекистан": "Ташкент", "грузия": "Тбилиси", "армения": "Ереван", "азербайджан": "Баку",
    "беларусь": "Минск", "белоруссия": "Минск", "россия": "Москва", "сша": "Нью-Йорк", "америка": "Нью-Йорк",
    "канада": "Торонто", "мальдивы": "Мале", "кипр": "Лимасол", "израиль": "Тель-Авив", "шри-ланка": "Коломбо",
    "индонезия": "Денпасар", "бали": "Денпасар", "мексика": "Канкун", "бразилия": "Рио-де-Жанейро",
}


def _variants(place: str) -> list[str]:
    """«в Швейцарии» → Швейцария, «в Цюрихе» → Цюрих, «в Казани» → Казань: пробуем вероятные начальные формы."""
    place = place.strip()
    place = place[0].upper() + place[1:] if place else place
    head, _, last = place.rpartition(" ")
    pre = head + " " if head else ""
    out = [place]
    lw = last.lower()
    if lw.endswith("ии"):
        out.append(pre + last[:-2] + "ия")
    if lw.endswith("е"):
        out += [pre + last[:-1], pre + last[:-1] + "а", pre + last[:-1] + "я", pre + last[:-1] + "ь"]
    if lw.endswith("и"):
        out += [pre + last[:-1] + "ь", pre + last[:-1] + "а", pre + last[:-1] + "я"]
    if lw.endswith("у") or lw.endswith("ю"):
        out += [pre + last[:-1] + "а", pre + last[:-1] + "я"]
    seen, res = set(), []
    for v in out:
        if v.lower() not in seen:
            seen.add(v.lower())
            res.append(v)
    return res


def _geocode_one(name: str):
    r = _get("https://geocoding-api.open-meteo.com/v1/search",
             params={"name": name, "count": 1, "language": "en" if lang.EN else "ru", "format": "json"}, timeout=15)
    res = (r.json().get("results") or [])
    return res[0] if res else None


def _geocode(city: str):
    for v in _variants(city):
        if v.lower() in COUNTRY_CITY:
            v = COUNTRY_CITY[v.lower()]
        p = _geocode_one(v)
        if not p:
            continue
        if str(p.get("feature_code", "")).startswith("PCL"):      # нашлась страна — берём её столицу
            cap = COUNTRY_CITY.get((p.get("name") or "").lower())
            q = _geocode_one(cap) if cap else None
            if q:
                p = q
        return p["latitude"], p["longitude"], p.get("name") or v
    return None


def _geocode_osm(city: str):
    """Запасной геокодер на случай, если геокодер Open-Meteo недоступен: Nominatim (OpenStreetMap)."""
    for v in _variants(city):
        try:
            r = _get("https://nominatim.openstreetmap.org/search",
                     params={"q": v, "format": "json", "limit": 1, "accept-language": "en" if lang.EN else "ru"},
                     headers={"User-Agent": "JarvisWeather/1.0"}, timeout=15)
            d = r.json()
            if d:
                return float(d[0]["lat"]), float(d[0]["lon"]), v
        except Exception as e:  # noqa: BLE001
            print(f"[погода] запасной геокодер не ответил: {e}")
            break
    return None


def _by_ip():
    """Город по интернет-адресу (если в настройках город не указан). С включённым VPN может ошибаться."""
    for url, keys in (("https://ipwho.is/?lang=ru", ("latitude", "longitude", "city")),
                      ("http://ip-api.com/json/?lang=ru", ("lat", "lon", "city"))):
        try:
            d = _get(url, timeout=12).json()
            if d.get(keys[0]) is not None:
                return d[keys[0]], d[keys[1]], d.get(keys[2]) or ""
        except Exception as e:  # noqa: BLE001
            print(f"[погода] определение города по IP не удалось: {e}")
            continue
    return None


def _locate(city: str):
    if city:
        return _geocode(city) or _geocode_osm(city)
    return _by_ip()


# ------------------------------------------------------------------ 1. Open-Meteo (основной)
WMO_EN = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "heavy freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "heavy freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
    82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "a thunderstorm",
    96: "a thunderstorm with hail", 99: "a severe thunderstorm with hail",
}


def _say_en(d: dict, name: str, when: str) -> str:
    """Ответ Open-Meteo по-английски. Остальные источники отвечают по-русски, их перескажет мозг."""
    place = f" in {name}" if name else ""
    deg = lambda x: f"{'minus ' if round(x) < 0 else ''}{abs(round(x))}"  # noqa: E731
    if when in ("сегодня", "завтра"):
        i, day = int(when == "завтра"), d["daily"]
        text = (f"{'Tomorrow' if i else 'Today'}{place}: {WMO_EN.get(day['weather_code'][i], 'mixed weather')}, from "
                f"{deg(day['temperature_2m_min'][i])} to {deg(day['temperature_2m_max'][i])} degrees")
        rain = day.get("precipitation_probability_max", [None, None])[i]
        if rain is not None and rain >= 30:
            text += f", {rain} percent chance of rain or snow"
        return text + f", wind up to {round(day['wind_speed_10m_max'][i])} metres per second."
    cur = d["current"]
    temp, feels = deg(cur["temperature_2m"]), deg(cur["apparent_temperature"])
    return (f"It's {temp} degrees{place}, {WMO_EN.get(cur['weather_code'], 'mixed weather')}"
            + (f", feels like {feels}" if feels != temp else "") + f". Wind {round(cur['wind_speed_10m'])} metres per second.")


def _open_meteo(place, when: str) -> str:
    lat, lon, name = place
    r = _get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": lat, "longitude": lon, "timezone": "auto", "wind_speed_unit": "ms", "forecast_days": 2,
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
    })
    d = r.json()
    if lang.EN:
        return _say_en(d, name, when)
    where = f"В городе {name}" if name else ""

    if when in ("сегодня", "завтра"):
        i = 0 if when == "сегодня" else 1
        day = d["daily"]
        desc = WMO.get(day["weather_code"][i], "")
        tmin, tmax = day["temperature_2m_min"][i], day["temperature_2m_max"][i]
        text = f"{when.capitalize()}{' в городе ' + name if name else ''} {desc}, от {_deg_from(tmin)} до {_deg_from(tmax)}"
        rain = day.get("precipitation_probability_max", [None, None])[i]
        if rain is not None and rain >= 30:
            text += f", вероятность осадков {rain} {_plural(rain, 'процент', 'процента', 'процентов')}"
        return text + f", {_wind(day['wind_speed_10m_max'][i])}."

    cur = d["current"]
    temp, feels = round(cur["temperature_2m"]), round(cur["apparent_temperature"])
    text = f"{where + ' сейчас' if where else 'Сейчас'} {_deg(temp)}, {WMO.get(cur['weather_code'], '')}"
    if feels != temp:
        text += f", ощущается как {_deg(feels)}"
    return text + f". {_wind(cur['wind_speed_10m']).capitalize()}."


# ------------------------------------------------------------------ 2. MET Norway (резервный, без ключа)
def _metno(place, when: str) -> str:
    lat, lon, name = place
    r = _get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
             params={"lat": round(lat, 4), "lon": round(lon, 4)},
             headers={"User-Agent": "JarvisWeather/1.0"}, timeout=20)
    times = ((r.json().get("properties") or {}).get("timeseries") or [])
    if not times:
        raise RuntimeError("met.no вернул пустой прогноз")

    def at(date_prefix: str, prefer_hour: int = 12):
        """Ближайший к нужному часу шаг прогноза на указанную дату."""
        cand = [t for t in times if t["time"].startswith(date_prefix)]
        if not cand:
            return None
        return min(cand, key=lambda t: abs(int(t["time"][11:13]) - prefer_hour))

    def desc_of(step):
        det = step["data"]["instant"]["details"]
        sym = ""
        for block in step["data"].get("next_1_hours", {}).values():
            pass
        sym = (step["data"].get("next_1_hours", {}).get("summary", {}).get("symbol_code")
               or step["data"].get("next_6_hours", {}).get("summary", {}).get("symbol_code") or "")
        base = sym.split("_")[0]
        return det, WMO.get(METNO_TO_WMO.get(base, 0), "")

    if when in ("сегодня", "завтра"):
        day = times[0]["time"][:10] if when == "сегодня" else None
        if day is None:
            dates = sorted({t["time"][:10] for t in times})
            day = dates[1] if len(dates) > 1 else dates[0]
        steps = [t for t in times if t["time"].startswith(day)]
        temps = [t["data"]["instant"]["details"]["air_temperature"] for t in steps]
        mid = at(day) or steps[0]
        wind = max((t["data"]["instant"]["details"].get("wind_speed", 0) for t in steps), default=0)
        _, desc = desc_of(mid)
        return (f"{when.capitalize()}{' в городе ' + name if name else ''} {desc}, "
                f"от {_deg_from(min(temps))} до {_deg_from(max(temps))}, {_wind(wind)}.")

    cur = times[0]["data"]["instant"]["details"]
    temp = cur["air_temperature"]
    feels = cur.get("air_temperature_percentile_10", temp)
    _, desc = desc_of(times[0])
    text = f"{'В городе ' + name + ' сейчас' if name else 'Сейчас'} {_deg(temp)}, {desc}"
    return text + f". {_wind(cur.get('wind_speed', 0)).capitalize()}."


# ------------------------------------------------------------------ 3. wttr.in (последний резерв)
def _wttr(place, when: str) -> str:
    name = place[2] if place else ""
    q = urllib.parse.quote(name or "")
    r = _get("https://wttr.in/" + q, params={"format": "j1", "lang": "ru"},
             headers={"User-Agent": "curl/8"}, timeout=20)
    data = r.json()
    place_name = name or data.get("nearest_area", [{}])[0].get("areaName", [{"value": ""}])[0]["value"]
    prefix = f"в городе {place_name}" if place_name else ""

    if when in ("сегодня", "завтра"):
        days = data.get("weather") or []
        if not days:
            raise RuntimeError("wttr.in вернул пустой прогноз")
        day = days[0] if when == "сегодня" else (days[1] if len(days) > 1 else days[0])
        tmin = min(int(h["tempC"]) for h in day["hourly"])
        tmax = max(int(h["tempC"]) for h in day["hourly"])
        noon = day["hourly"][4] if len(day["hourly"]) > 4 else day["hourly"][0]
        desc = (noon.get("lang_ru") or noon.get("weatherDesc") or [{"value": ""}])[0]["value"].lower()
        wind = max(int(h["windspeedKmph"]) for h in day["hourly"]) / 3.6
        return (f"{when.capitalize()}{' ' + prefix if prefix else ''} {desc}, "
                f"от {_deg_from(tmin)} до {_deg_from(tmax)}, {_wind(wind)}.")

    cur = data["current_condition"][0]
    desc = (cur.get("lang_ru") or cur.get("weatherDesc") or [{"value": ""}])[0]["value"].lower()
    temp, feels = int(cur["temp_C"]), int(cur["FeelsLikeC"])
    text = f"{'В городе ' + place_name + ' сейчас' if place_name else 'Сейчас'} {_deg(temp)}, {desc}"
    if feels != temp:
        text += f", ощущается как {_deg(feels)}"
    return text + f". {_wind(int(cur['windspeedKmph']) / 3.6).capitalize()}."


# ------------------------------------------------------------------ для окна Джарвиса
def brief(cfg: dict) -> dict | None:
    """Коротко для окна Джарвиса: {"temp": 3, "desc": "дождь", "code": 61, "city": "…"}."""
    city = cfg.get("weather_city", "")
    place = _locate(city)
    if not place:
        return None
    lat, lon, name = place
    try:
        r = _get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon, "timezone": "auto",
            "current": "temperature_2m,weather_code"}, timeout=15)
        cur = r.json()["current"]
        return {"temp": round(cur["temperature_2m"]), "code": cur["weather_code"],
                "desc": WMO.get(cur["weather_code"], ""), "city": name}
    except Exception as e:  # noqa: BLE001
        print(f"[погода] окно: Open-Meteo не ответил: {e}")
    try:  # резерв для строки в окне
        cur = _metno(place, "сейчас")
        return {"temp": None, "code": 0, "desc": cur, "city": name}
    except Exception as e:  # noqa: BLE001
        print(f"[погода] окно: met.no не ответил: {e}")
    return None


SOURCES = (("Open-Meteo", _open_meteo), ("met.no", _metno), ("wttr.in", _wttr))


def run(arg: str, ctx: dict):
    city, _, when = (s.strip() for s in arg.partition("|"))
    when = when.lower()
    if when not in ("сегодня", "завтра"):
        when = "сейчас"
    city = city or ctx["config"].get("weather_city", "")

    place = _locate(city)
    if not place:
        if city:
            return f"Не нашёл город {city}."
        place = (None, None, "")

    errors = []
    for title, fn in SOURCES:
        try:
            text = fn(place, when)
            if text:
                if errors:
                    print(f"[погода] ответил резервный сервис: {title}")
                return text
        except Exception as e:  # noqa: BLE001
            print(f"[погода] {title} не ответил: {e}")
            errors.append(f"{title}: {type(e).__name__}")

    # все сервисы не ответили: если города не было в настройках — пробуем ещё раз через город по IP
    if not city:
        place = _by_ip()
        if place:
            for title, fn in SOURCES:
                try:
                    text = fn(place, when)
                    if text:
                        return text
                except Exception as e:  # noqa: BLE001
                    print(f"[погода] {title} (по IP) не ответил: {e}")

    return ("Не удалось получить погоду: все сервисы погоды молчат "
            f"({'; '.join(errors)}). Похоже, включённый VPN рвёт соединение — "
            "попробуйте переключить или отключить его.")
