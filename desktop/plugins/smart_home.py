"""Умный дом Яндекса (устройства из приложения «Дом с Алисой»).

Подключается один раз файлом «Подключить умный дом.bat» (нужен OAuth-токен Яндекса).
API: https://api.iot.yandex.net/v1.0 — user/info, devices/actions, groups/{id}/actions, scenarios/{id}/actions.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import time
from difflib import SequenceMatcher
from pathlib import Path

import httpx

NAME = "smart_home"
DESCRIPTION = (
    "умный дом Яндекса (лампы, розетки, кондиционеры, датчики, колонки-сценарии из «Дома с Алисой»). "
    "Для ТЕЛЕВИЗОРА используй умение tv (оно подключено напрямую), сюда — только если tv ответило, что не подключено. Аргумент: "
    "on | что — включить; off | что — выключить («что» — название устройства, комнаты, группы или «всё»); "
    "brightness | что | 0-100 — яркость; color | что | цвет — цвет света (красный, синий, зелёный, жёлтый, "
    "фиолетовый, розовый, оранжевый, белый, тёплый, холодный, дневной); temperature | что | градусы — для "
    "кондиционера или обогревателя; mode | что | режим — например cool, heat, auto, dry, fan_only; "
    "scenario | название — запустить сценарий из приложения; list — что есть в доме и что включено; "
    "sensors | что — показания датчиков (температура, влажность). list и sensors придут следующим сообщением, ответишь по ним. "
    "humidity | что | 30-80 — целевая влажность увлажнителя; state | что — состояние устройства одной фразой "
    "(вкл/выкл, режим, влажность, вода), её сразу произнесут. "
    "Увлажнители: «увлажнитель» без комнаты — все увлажнители, «увлажнитель в детской» — только в этой комнате; "
    "rename | что | новое название | комната — переименовать устройство или перенести в комнату только для Джарвиса; "
    "toggle | что | подсветка/ионизация/тёплый пар/звук | on/off — переключатели устройства; "
    "режимы называй по-русски (авто, ночной, тихий, низкий, средний, высокий, турбо) — умение само подберёт."
)
EXAMPLE = "[[smart_home: on | свет в спальне]]"

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.iot.yandex.net/v1.0"
NOT_SETUP = "Умный дом ещё не подключён. Запустите в папке Джарвиса файл «Подключить умный дом.bat»."

_cache: dict = {"ts": 0.0, "info": None}

COLORS = {  # rgb в виде числа 0xRRGGBB
    "красный": 0xFF0000, "зеленый": 0x00FF00, "синий": 0x0000FF, "голубой": 0x00BFFF,
    "желтый": 0xFFD000, "оранжевый": 0xFF7A00, "фиолетовый": 0x8A00FF, "розовый": 0xFF4FA0,
    "бирюзовый": 0x00E5C0, "малиновый": 0xD0105A, "сиреневый": 0xC080FF, "лиловый": 0xB060FF,
}
WHITE_K = {"теплый": 2700, "белый": 4500, "нейтральный": 4500, "дневной": 5600, "холодный": 6500}
ALL_WORDS = {"все", "всё", "весь дом", "все устройства", "всё в доме", "дом", "all"}
INFO_DUMP = ROOT / "data" / "smart_home_info.json"
LOCAL_NAMES = ROOT / "data" / "smart_home_names.json"   # свои названия/комнаты устройств только для Джарвиса   # последний ответ user/info (без токена) — для разбора

# слово в команде → тип устройства Яндекса (все устройства этого типа, комната уточняет)
TYPE_WORDS = {
    "увлажнител": "devices.types.humidifier", "очистител": "devices.types.purifier",
    "кондиционер": "devices.types.thermostat.ac", "обогревател": "devices.types.thermostat",
    "розетк": "devices.types.socket", "пылесос": "devices.types.vacuum_cleaner",
    "чайник": "devices.types.cooking.kettle",
}
FILLER = {"в", "во", "на", "у", "для", "мой", "мою", "моем", "все", "всё", "оба", "обе", "этот", "эту"}

# русское название режима → значения режимов Яндекса по порядку предпочтения
MODE_RU = {
    "авто": ["auto", "smart"], "автомат": ["auto", "smart"], "умн": ["smart", "auto"],
    "ноч": ["night", "sleep", "quiet", "min", "low", "one"], "сон": ["sleep", "night", "quiet", "min", "one"],
    "сна": ["sleep", "night", "quiet", "min", "one"], "тих": ["quiet", "night", "sleep", "min", "low", "one"],
    "бесшум": ["quiet", "night", "min"],
    "мин": ["min", "low", "one"], "низк": ["low", "min", "one"], "слаб": ["low", "min", "one"],
    "сред": ["medium", "normal", "two"], "нормал": ["normal", "medium", "two"], "обычн": ["normal", "medium", "two"],
    "высок": ["high", "max", "three"], "сильн": ["high", "max", "turbo", "three"], "макс": ["max", "high", "turbo", "three"],
    "турбо": ["turbo", "max", "high", "three"], "быстр": ["fast", "turbo", "high", "three"], "медлен": ["slow", "low", "one"],
    "1": ["one", "low", "min"], "2": ["two", "medium"], "3": ["three", "high", "max"],
    "перв": ["one", "low", "min"], "единиц": ["one"], "двойк": ["two"], "тройк": ["three"], "эко": ["eco", "quiet", "low", "one"],
    "эконом": ["eco", "quiet", "low", "one"],
    "первы": ["one", "low", "min"], "один": ["one", "low"], "второ": ["two", "medium"], "два": ["two", "medium"],
    "трет": ["three", "high"], "три": ["three", "high"],
}
MODE_NAMES = {
    "auto": "авто", "smart": "умный", "night": "ночной", "sleep": "сон", "quiet": "тихий", "eco": "эко",
    "min": "минимальный", "low": "низкий", "medium": "средний", "normal": "обычный", "high": "высокий",
    "max": "максимальный", "turbo": "турбо", "fast": "быстрый", "slow": "медленный",
    "one": "первый", "two": "второй", "three": "третий", "four": "четвёртый", "five": "пятый",
}
SPEED_INSTANCES = ("fan_speed", "work_speed")   # у Tuvio режимы one/two/three — это скорость
SPEED_NAMES = {"one": "скорость 1", "two": "скорость 2", "three": "скорость 3", "four": "скорость 4", "five": "скорость 5"}
TOGGLE_RU = {"backlight": "подсветка", "ionization": "ионизация", "keep_warm": "тёплый пар", "mute": "без звука",
             "controls_locked": "блокировка", "oscillation": "поворот", "pause": "пауза"}
TOGGLE_WORDS = {"подсвет": "backlight", "свет": "backlight", "ионизац": "ionization", "ионизатор": "ionization",
                "тепл": "keep_warm", "подогрев": "keep_warm", "звук": "mute", "блокир": "controls_locked"}
ACTION_ERRORS = {
    "DEVICE_UNREACHABLE": "не в сети", "DEVICE_OFF": "выключен", "DEVICE_BUSY": "занят",
    "DEVICE_NOT_FOUND": "не найден у производителя", "INVALID_ACTION": "не умеет такое",
    "INVALID_VALUE": "не принимает такое значение", "NOT_SUPPORTED_IN_CURRENT_MODE": "не может в этом режиме",
    "INTERNAL_ERROR": "ошибка у производителя",
}
_last_errors: list[str] = []


def _mode_name(instance: str, value: str) -> str:
    if instance in SPEED_INSTANCES and value in SPEED_NAMES:
        return SPEED_NAMES[value]
    return "режим " + MODE_NAMES.get(value, value)


def _age(d: dict) -> str:
    """Если Яндекс давно не получал данных от устройства — сказать об этом."""
    ts = max([c.get("last_updated") or 0 for c in d.get("capabilities", []) + d.get("properties", [])] or [0])
    if not ts:
        return ""
    days = (time.time() - ts) / 86400
    if days < 1:
        return ""
    import datetime as _dt
    return f"данные устарели, последние от {_dt.datetime.fromtimestamp(ts).strftime('%d.%m.%Y')}"
INSTANCE_RU = {
    "humidity": ("влажность", "процентов"), "water_level": ("вода", "процентов"),
    "temperature": ("температура", "градусов"), "co2_level": ("углекислый газ", "ppm"),
    "pm2.5_density": ("пыль PM2.5", ""), "battery_level": ("заряд", "процентов"),
    "brightness": ("яркость", "процентов"), "power": ("мощность", "ватт"),
}


class NotSetup(Exception):
    pass


# ------------------------------------------------------------------ запросы
def _token() -> str:
    from dotenv import dotenv_values
    t = (dotenv_values(ROOT / "keys.env").get("YANDEX_IOT_TOKEN") or "").strip()
    if len(t) < 20:
        raise NotSetup
    return t


def _req(method: str, path: str, body: dict | None = None) -> dict:
    r = httpx.request(method, f"{API}/{path}", json=body, timeout=15,
                      headers={"Authorization": f"Bearer {_token()}"})
    if r.status_code in (401, 403):
        raise PermissionError("token")
    data = r.json() if r.content else {}
    if r.status_code >= 400 or data.get("status") == "error":
        print(f"[умный дом] {method} {path} → {r.status_code}: {r.text[:300]}")
        raise RuntimeError(data.get("message") or f"код {r.status_code}")
    return data


def _info(fresh: bool = False) -> dict:
    if fresh or not _cache["info"] or time.time() - _cache["ts"] > 60:
        _cache["info"] = _req("GET", "user/info")
        _cache["ts"] = time.time()
        try:   # для разбора: какие у устройств умения и режимы (секретов в ответе нет)
            import json
            INFO_DUMP.parent.mkdir(exist_ok=True)
            safe_io.write_text(INFO_DUMP, json.dumps(_cache["info"], ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        _apply_local_names(_cache["info"])
    return _cache["info"]


def _load_names() -> dict:
    import json
    try:
        return json.loads(LOCAL_NAMES.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _apply_local_names(info: dict):
    """Свои названия и комнаты для Джарвиса (data/smart_home_names.json): {id: {"name": ..., "room": ...}}.
    В Яндексе ничего не меняется — API умного дома переименовывать не умеет."""
    names = _load_names()
    if not names:
        return
    rooms = info.setdefault("rooms", [])
    for d in info.get("devices", []):
        o = names.get(d.get("id"))
        if not o:
            continue
        if o.get("name"):
            if not isinstance(d.get("aliases"), list):   # Яндекс иногда отдаёт aliases: null
                d["aliases"] = []
            d["aliases"].append(d.get("name", ""))
            d["name"] = o["name"]
        if o.get("room"):
            room = next((r for r in rooms if _norm(r["name"]) == _norm(o["room"])), None)
            if not room:
                room = {"id": "local:" + o["room"], "name": o["room"], "devices": []}
                rooms.append(room)
            for r in rooms:
                if d["id"] in r.get("devices", []):
                    r["devices"].remove(d["id"])
            room["devices"].append(d["id"])
            d["room"] = room["id"]


def _rename(what: str, new_name: str, room: str) -> str:
    import json
    found = _find(what)
    if isinstance(found, str):
        return found
    devs = found[1]
    if len(devs) != 1:
        return "Уточните, какое именно устройство переименовать: " + ", ".join(d["name"] for d in devs[:5]) + "."
    d = devs[0]
    names = _load_names()
    entry = names.get(d["id"], {})
    if new_name:
        entry["name"] = new_name
    if room:
        entry["room"] = room
    names[d["id"]] = entry
    LOCAL_NAMES.parent.mkdir(exist_ok=True)
    safe_io.write_text(LOCAL_NAMES, json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
    _cache["ts"] = 0
    label = (entry.get("name") or d["name"]) + (f" в комнате «{entry['room']}»" if entry.get("room") else "")
    return f"Готово, для Джарвиса это теперь {label}. В приложении «Дом с Алисой» название останется прежним."


# ------------------------------------------------------------------ поиск устройств
def _norm(s: str) -> str:
    return " ".join(s.lower().replace("ё", "е").split())


def _score(query: str, name: str) -> float:
    q, n = _norm(query), _norm(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    stem = lambda w: w[:max(3, len(w) - 2)]   # «спальне» → «спаль», «люстру» → «люст»: ловим падежи
    qw = [w for w in q.split() if w not in ("в", "на", "во", "у", "свет")] or q.split()
    nw = n.split()
    hits = sum(any(x.startswith(stem(w)) or w.startswith(stem(x)) for x in nw) for w in qw)
    if hits == len(qw):
        return 0.9 - 0.02 * abs(len(nw) - len(qw))
    if hits:
        return 0.55 + 0.1 * hits / len(qw)
    return SequenceMatcher(None, q, n).ratio() * 0.8


def _find_by_type(w: str, devices: list[dict], rooms: dict, has):
    words = w.split()
    tw = next(((i, t) for i, x in enumerate(words) for stem, t in TYPE_WORDS.items() if x.startswith(stem)), None)
    if not tw:
        return None
    i, dtype = tw
    devs = [d for d in devices if d.get("type", "") == dtype or d.get("type", "").startswith(dtype + ".")]
    if not devs:
        return None   # такого типа нет — пусть ищут по названию
    rest = " ".join(x for j, x in enumerate(words) if j != i and x not in FILLER)
    label = words[i]
    if rest:
        room_hit = [r for r in rooms.values() if _score(rest, r["name"]) >= 0.6]
        name_hit = [d for d in devs if _score(rest, d.get("name", "")) >= 0.6
                    or any(_score(rest, a) >= 0.6 for a in d.get("aliases", []))]
        if room_hit:
            best = max(room_hit, key=lambda r: _score(rest, r["name"]))
            devs = [d for d in devs if d.get("room") == best["id"]]
            label = f"{words[i]} ({best['name']})"
            if not devs:
                return f"В комнате «{best['name']}» нет такого устройства."
        elif name_hit:
            devs = name_hit
            label = name_hit[0].get("name", label)
        else:
            return None   # не поняли уточнение — обычный поиск по названию
    devs2 = [d for d in devs if has(d)]
    if not devs2:
        return f"«{devs[0].get('name', label)}» так не умеет."
    return label, devs2, None


def _find(what: str, need: str | None = None) -> tuple[str, list[dict], dict | None] | str:
    """Вернуть (описание, устройства, группа) или текст ошибки.
    need — тип умения, который должен быть у устройства (on_off, range, color_setting, mode)."""
    info = _info()
    devices = info.get("devices", [])
    rooms = {r["id"]: r for r in info.get("rooms", [])}
    has = lambda d: need is None or any(c["type"].endswith(need) for c in d.get("capabilities", []))
    w = _norm(what)

    if w in ALL_WORDS:
        devs = [d for d in devices if has(d)]
        return ("все устройства", devs, None) if devs else "Не нашёл подходящих устройств."

    # «увлажнитель», «увлажнитель в детской», «увлажнители» — по типу устройства (+ комната, если названа)
    by_type = _find_by_type(w, devices, rooms, has)
    if by_type is not None:
        return by_type

    # «свет» без уточнения — все лампы
    if w in ("свет", "лампы", "освещение", "весь свет"):
        devs = [d for d in devices if d.get("type", "").startswith("devices.types.light") and has(d)]
        if devs:
            return "весь свет", devs, None

    best: list[tuple[float, str, object]] = []
    for d in devices:
        names = [d.get("name", "")] + d.get("aliases", [])
        s = max(_score(what, n) for n in names if n) if any(names) else 0
        room = rooms.get(d.get("room"), {}).get("name", "")
        # «свет в спальне» = название устройства + комната
        if room and _score(what, f"{d.get('name', '')} {room}") > s:
            s = _score(what, f"{d.get('name', '')} {room}")
        best.append((s, "device", d))
    for r in rooms.values():
        best.append((_score(what, r["name"]) - 0.01, "room", r))
    for g in info.get("groups", []):
        best.append((_score(what, g["name"]), "group", g))
    best.sort(key=lambda x: x[0], reverse=True)

    if not best or best[0][0] < 0.6:
        return f"Не нашёл в умном доме «{what}»."
    score, kind, obj = best[0]
    if kind == "device":
        if not has(obj):
            return f"«{obj['name']}» так не умеет."
        return obj["name"], [obj], None
    if kind == "group":
        devs = [d for d in devices if d["id"] in obj.get("devices", []) and has(d)]
        return obj["name"], devs, obj
    # комната: если просят свет — только лампы, иначе всё, что умеет нужное
    devs = [d for d in devices if d["id"] in obj.get("devices", []) and has(d)]
    if "свет" in w or "ламп" in w:
        lights = [d for d in devs if d.get("type", "").startswith("devices.types.light")]
        devs = lights or devs
    if not devs:
        return f"В комнате «{obj['name']}» нет подходящих устройств."
    return f"комната «{obj['name']}»", devs, None


def _act(devs: list[dict], action: dict, group: dict | None = None) -> int:
    """Отправить действие; вернуть, сколько устройств выполнили."""
    if group:
        _req("POST", f"groups/{group['id']}/actions", {"actions": [action]})
        return len(devs)
    res = _req("POST", "devices/actions",
               {"devices": [{"id": d["id"], "actions": [action]} for d in devs]})
    ok = 0
    names = {d["id"]: d.get("name", "") for d in devs}
    _last_errors.clear()
    for d in res.get("devices", []):
        results = [c.get("state", {}).get("action_result", {}) for c in d.get("capabilities", [])]
        if results and all(r.get("status") == "DONE" for r in results):
            ok += 1
            continue
        bad = next((r for r in results if r.get("status") != "DONE"), {}) or {}
        code = bad.get("error_code") or d.get("error_code") or "нет ответа"
        print(f"[умный дом] {names.get(d.get('id'), d.get('id'))}: {code} {bad.get('error_message') or d.get('error_message') or ''}")
        _last_errors.append(f"{names.get(d.get('id'), 'устройство')} — {ACTION_ERRORS.get(code, code)}")
    return ok


# ------------------------------------------------------------------ команды
def _on_off(what: str, value: bool) -> str | None:
    found = _find(what, "on_off")
    if isinstance(found, str):
        return found
    label, devs, group = found
    ok = _act(devs, {"type": "devices.capabilities.on_off", "state": {"instance": "on", "value": value}}, group)
    _cache["ts"] = 0
    why = "; ".join(_last_errors)
    if ok == 0:
        return (f"Не получилось: {why}." if why else f"Устройства не ответили: {label}.") + \
            (" Проверьте в приложении Tuvio, что увлажнитель онлайн." if "не в сети" in why else "")
    if ok < len(devs):
        return f"Сработало {ok} из {len(devs)}. Не получилось: {why}."
    return None


def _range(what: str, instance: str, value: str) -> str | None:
    try:
        num = float(value.replace(",", ".").rstrip("%°"))
    except ValueError:
        return "Не понял значение."
    found = _find(what, "range")
    if isinstance(found, str):
        return found
    label, devs, group = found
    devs = [d for d in devs if any(c["type"].endswith("range") and c.get("parameters", {}).get("instance") == instance
                                   for c in d.get("capabilities", []))]
    if not devs:
        what_ru = {"brightness": "яркость", "temperature": "температуру", "humidity": "влажность"}.get(instance, instance)
        return f"У «{label}» нельзя задать {what_ru}."
    for d in devs:   # подгоняем под допустимый диапазон устройства
        for c in d["capabilities"]:
            p = c.get("parameters", {})
            if c["type"].endswith("range") and p.get("instance") == instance and p.get("range"):
                num = max(p["range"].get("min", num), min(p["range"].get("max", num), num))
    ok = _act(devs, {"type": "devices.capabilities.range", "state": {"instance": instance, "value": num}},
              group if len(devs) == len(found[1]) else None)
    _cache["ts"] = 0
    if not ok:
        return "Не получилось: " + ("; ".join(_last_errors) or "устройство не ответило") + "."
    if instance == "humidity":
        return f"Поставил влажность {num:g} процентов."
    return None


def _color(what: str, color: str) -> str | None:
    c = _norm(color)
    found = _find(what, "color_setting")
    if isinstance(found, str):
        return found
    label, devs, group = found
    k = next((v for name, v in WHITE_K.items() if c.startswith(name[:5])), None)
    if k:
        state = {"instance": "temperature_k", "value": k}
    else:
        rgb = next((v for name, v in COLORS.items() if c.startswith(name[:5])), None)
        if rgb is None:
            return f"Не знаю цвет «{color}»."
        state = {"instance": "rgb", "value": rgb}
    ok = _act(devs, {"type": "devices.capabilities.color_setting", "state": state}, group)
    return None if ok else "Лампа не ответила или не умеет такой цвет."


def _mode_candidates(mode: str) -> list[str]:
    m = _norm(mode).replace("режим", "").strip()
    if not m:
        return []
    cands = [m]
    for w in m.split():
        for stem, vals in MODE_RU.items():
            if w.startswith(stem):
                cands += vals
    return cands


def _mode(what: str, mode: str) -> str | None:
    found = _find(what, "mode")
    if isinstance(found, str):
        return found
    label, devs, _ = found
    cands = _mode_candidates(mode)
    sent, chosen, offered, errs = 0, "", set(), []
    for d in devs:
        done = False
        for cap in d["capabilities"]:
            if cap["type"].endswith("mode"):
                offered.update(x.get("value") for x in cap.get("parameters", {}).get("modes", []))
        for cand in cands:
            for cap in d["capabilities"]:
                if not cap["type"].endswith("mode"):
                    continue
                p = cap.get("parameters", {})
                allowed = [x.get("value") for x in p.get("modes", [])]
                if cand in allowed:
                    sent += _act([d], {"type": "devices.capabilities.mode",
                                       "state": {"instance": p.get("instance"), "value": cand}})
                    errs += _last_errors
                    chosen, done = cand, True
                    break
            if done:
                break
    _cache["ts"] = 0
    if sent:
        inst = next((c.get("parameters", {}).get("instance") for d in devs for c in d["capabilities"]
                     if c["type"].endswith("mode")), "")
        return _mode_name(inst, chosen).capitalize() + "."
    if errs:
        return "Не получилось: " + "; ".join(errs) + "."
    have = ", ".join(SPEED_NAMES.get(v, MODE_NAMES.get(v, v)) for v in sorted(offered)) if offered else ""
    return f"У «{label}» нет режима «{mode}»." + (f" Есть: {have}." if have else "")


def _toggle(what: str, which: str, value: str) -> str | None:
    w = _norm(which)
    inst = next((v for k, v in TOGGLE_WORDS.items() if w.startswith(k) or k in w), w)
    on = _norm(value) in ("on", "1", "да", "вкл", "включи", "true")
    if inst == "mute" and "звук" in w:
        on = not on   # «включи звук» = mute выкл
    found = _find(what, "toggle")
    if isinstance(found, str):
        return found
    label, devs, _ = found
    devs = [d for d in devs if any(c["type"].endswith("toggle") and c.get("parameters", {}).get("instance") == inst
                                   for c in d["capabilities"])]
    if not devs:
        return f"У «{label}» нет такой настройки: {which}."
    ok = _act(devs, {"type": "devices.capabilities.toggle", "state": {"instance": inst, "value": on}})
    _cache["ts"] = 0
    if not ok:
        return "Не получилось: " + ("; ".join(_last_errors) or "устройство не ответило") + "."
    return None


def _scenario(name: str) -> str | None:
    scen = _info().get("scenarios", [])
    best = max(scen, key=lambda s: _score(name, s["name"]), default=None)
    if not best or _score(name, best["name"]) < 0.6:
        names = ", ".join(s["name"] for s in scen[:8])
        return f"Не нашёл сценарий «{name}»." + (f" Есть: {names}." if names else "")
    _req("POST", f"scenarios/{best['id']}/actions")
    return None


def _fmt(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def _state_parts(d: dict) -> list[str]:
    st = []
    for c in d.get("capabilities", []):
        s_ = c.get("state") or {}
        if "value" not in s_:
            continue
        if c["type"].endswith("on_off"):
            st.insert(0, "включён" if s_["value"] else "выключен")
        elif c["type"].endswith("mode"):
            st.append(_mode_name(s_.get("instance"), s_["value"]))
        elif c["type"].endswith("range"):
            name, unit = INSTANCE_RU.get(s_.get("instance"), (s_.get("instance"), ""))
            if s_.get("instance") == "humidity":
                name = "цель"
            st.append(f"{name} {_fmt(s_['value'])} {unit}".strip())
        elif c["type"].endswith("toggle"):
            if s_["value"]:   # говорим только о включённом
                st.append(TOGGLE_RU.get(s_.get("instance"), s_.get("instance")))
    for p in d.get("properties", []):
        s_ = p.get("state") or {}
        if "value" not in s_:
            continue
        name, unit = INSTANCE_RU.get(s_.get("instance"), (s_.get("instance"), ""))
        st.append(f"{name} {_fmt(s_['value'])} {unit}".strip())
    return st


def _describe(devs: list[dict], rooms: dict) -> list[str]:
    lines = []
    for d in devs:
        room = rooms.get(d.get("room"), {}).get("name", "без комнаты")
        kind = d.get("type", "").replace("devices.types.", "")
        lines.append(f"- {d['name']} ({kind}, {room}): {', '.join(_state_parts(d)) or 'нет данных'}")
    return lines


def _state(what: str) -> str:
    """Состояние одной фразой — для озвучки без мозга."""
    info = _info(fresh=True)
    rooms = {r["id"]: r for r in info.get("rooms", [])}
    found = _find(what or "всё")
    if isinstance(found, str):
        return found
    out = []
    for d in found[1][:6]:
        room = rooms.get(d.get("room"), {}).get("name", "")
        name = d.get("name", "")
        if room and _norm(room) not in _norm(name):
            name += f" ({room})"
        parts = _state_parts(d)
        age = _age(d)
        if age:
            parts.append(age)
        out.append(f"{name}: {', '.join(parts) or 'нет данных'}")
    return ". ".join(out) + "."


def _list() -> dict:
    info = _info(fresh=True)
    rooms = {r["id"]: r for r in info.get("rooms", [])}
    lines = _describe(info.get("devices", []), rooms)
    scen = [s["name"] for s in info.get("scenarios", [])]
    text = "Устройства умного дома:\n" + "\n".join(lines[:40])
    if scen:
        text += "\nСценарии: " + ", ".join(scen[:15])
    return {"followup": text}


def _sensors(what: str) -> dict | str:
    info = _info(fresh=True)
    rooms = {r["id"]: r for r in info.get("rooms", [])}
    devs = [d for d in info.get("devices", []) if d.get("properties")]
    if what and _norm(what) not in ALL_WORDS:
        found = _find(what)
        if isinstance(found, str):
            return found
        ids = {d["id"] for d in found[1]}
        devs = [d for d in devs if d["id"] in ids] or devs
    if not devs:
        return "Датчиков в умном доме не нашёл."
    return {"followup": "Показания датчиков:\n" + "\n".join(_describe(devs, rooms))}


def run(arg: str, ctx: dict):
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()
    a1 = parts[1] if len(parts) > 1 else ""
    a2 = parts[2] if len(parts) > 2 else ""
    try:
        if cmd in ("on", "off"):
            return _on_off(a1 or "всё", cmd == "on")
        if cmd == "brightness":
            return _range(a1, "brightness", a2)
        if cmd == "temperature":
            return _range(a1, "temperature", a2)
        if cmd == "humidity":
            if not a2:   # «humidity | 50» — без устройства: все увлажнители
                a1, a2 = "увлажнитель", a1
            return _range(a1, "humidity", a2)
        if cmd in ("state", "status"):
            return _state(a1)
        if cmd == "rename":
            return _rename(a1, a2, parts[3] if len(parts) > 3 else "")
        if cmd == "toggle":
            a3 = parts[3] if len(parts) > 3 else "on"
            return _toggle(a1, a2, a3)
        if cmd == "color":
            return _color(a1, a2)
        if cmd == "mode":
            return _mode(a1, a2)
        if cmd == "scenario":
            return _scenario(a1)
        if cmd == "list":
            return _list()
        if cmd == "sensors":
            return _sensors(a1)
        return "Не понял команду для умного дома."
    except NotSetup:
        return NOT_SETUP
    except PermissionError:
        return "Доступ к умному дому истёк. Запустите заново «Подключить умный дом.bat»."
    except httpx.HTTPError:
        return "Не удалось связаться с умным домом Яндекса. Проверьте интернет."
    except Exception as e:  # noqa: BLE001
        print(f"[умный дом] {type(e).__name__}: {e}")
        msg = str(e).strip().rstrip(".")[:160]
        return f"Умный дом ответил ошибкой: {msg}." if msg else "Умный дом ответил ошибкой."
