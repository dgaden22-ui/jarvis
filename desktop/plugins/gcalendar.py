"""Google Календарь: что запланировано, следующая встреча, добавление событий, напоминания перед событиями.

Подключение один раз: «Подключить Google Календарь.bat» (tools/google_script_login.py) — «мост» Google Apps Script
в аккаунте пользователя: ссылка + секретный ключ в data/google_script.json, вход не истекает.
Старый способ (tools/google_login.py, OAuth-клиент data/google_client.json + data/google_token.json) тоже работает,
но в тестовом режиме Google требует входить раз в 7 дней. Все эти файлы — доступ к календарю, никому не показывать.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

import screen_md

NAME = "calendar"
DESCRIPTION = (
    "Google Календарь пользователя. Аргумент через «|»: "
    "today — события на сегодня; tomorrow — на завтра; week — на 7 дней; day | ГГГГ-ММ-ДД — на дату; next — ближайшее событие; "
    "add | ГГГГ-ММ-ДД ЧЧ:ММ | название | длительность в минутах (необязательно, по умолчанию 60) | место (необязательно) — добавить "
    "событие; add | ГГГГ-ММ-ДД | название — событие на весь день; в конце add можно дописать: | remind=60 — напомнить за столько "
    "минут, | семья — семейное (дети, родители, тренировки), | repeat=day/week/month/year — повторять; find | слова — найти ближайшие события по названию; "
    "free | ГГГГ-ММ-ДД | минуты (необязательно) — когда свободен в этот день; "
    "move | слова из названия | ГГГГ-ММ-ДД ЧЧ:ММ — перенести ближайшее такое событие (длительность сохранится); "
    "delete | слова из названия — подготовить удаление (Джарвис сам спросит подтверждение); "
    "delete_confirm — удалить подготовленное, ТОЛЬКО ПОСЛЕ ЯВНОГО «ДА» пользователя на вопрос об удалении. "
    "Дату считай от текущей даты из начала сообщения. Списки событий будут произнесены сами."
)
EXAMPLE = "[[calendar: add | 2026-10-24 15:00 | Встреча с поставщиком | 60]]"

ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "data" / "google_client.json"
TOKEN = ROOT / "data" / "google_token.json"
CACHE = ROOT / "data" / "calendar_cache.json"      # копия событий на ПК: календарь виден и без связи с Google
MARKS = ROOT / "data" / "calendar_marks.json"      # наши пометки к событиям: {id: {"fam": true, "remind": 60}}
SCRIPT = ROOT / "data" / "google_script.json"
NOTIFIED = ROOT / "data" / "calendar_notified.json"
API = "https://www.googleapis.com/calendar/v3"
LOCK = threading.Lock()
PENDING: dict = {}                 # подготовленное удаление: {"ev": событие, "t": время}
MIN_CONFIRM_DELAY = 2.0            # подтверждение не раньше, чем через 2 с после вопроса
PENDING_TTL = 180
_cache: dict = {"access": "", "exp": 0.0}
PROXY_PORTS = (12434, 12334, 12335, 2080, 2081, 10808, 10809, 7890, 7897, 1080)   # местные порты VPN-программ
_BAD: dict = {}                    # (сайт, путь) → до какого времени пробовать последним
_USED: dict = {}                   # сайт → путь, который сработал
BRIDGE = {"v": 0, "at": 0.0}       # версия моста (v4 умеет повторы)
SYNC_EVERY = 120
_C: dict = {"loaded": False, "from": None, "to": None, "at": 0.0, "items": [], "dirty": False, "gen": 0, "err": ""}
CLOCK = threading.RLock()          # копия событий и пометки
SYNC_LOCK = threading.Lock()

WEEKDAYS = ["понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье"]
WD_SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]


class NotSetup(Exception):
    pass


# ------------------------------------------------------------------ вход
def client_info() -> dict:
    try:
        d = json.loads(CLIENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NotSetup
    return d.get("installed") or d.get("web") or d


def configured() -> bool:
    return SCRIPT.exists() or (CLIENT.exists() and TOKEN.exists())


def _script() -> dict | None:
    try:
        d = json.loads(SCRIPT.read_text(encoding="utf-8"))
        return d if d.get("url") and d.get("key") else None
    except (OSError, ValueError):
        return None


class LostReply(httpx.HTTPError):
    """Команда на изменение ушла в Google, а ответ не пришёл: повторять самим нельзя, событие может задвоиться."""


def _routes(host: str) -> list[str]:
    """Пути до Google по порядку: немецкий сервер (keys.env → GEMINI_PROXY), включённый VPN, напрямую. Германия первая:
    сервисы Google лучше работают через неё, а не через Сингапур (пользователь, 25.12.2026). Кто только что подвёл — в конец."""
    import socket
    out = []
    try:
        import google_net
        out.append(google_net._keys_proxy())
    except Exception:  # noqa: BLE001
        pass
    for p in PROXY_PORTS:
        try:
            with socket.create_connection(("127.0.0.1", p), timeout=0.3):
                out.append(f"http://127.0.0.1:{p}")
        except OSError:
            pass
    out = list(dict.fromkeys([x for x in out if x] + [""]))
    now = time.time()
    return sorted(out, key=lambda x: _BAD.get((host, x), 0) if _BAD.get((host, x), 0) > now else 0)


def _route_name(px: str) -> str:
    return "напрямую" if not px else re.sub(r"//[^@/]+@", "//", px)     # пароль сервера не показываем


def _bad(host: str, px: str, e: Exception):
    """Путь не сработал: 5 минут пробуем его последним; отказ самого прокси (сайт не разрешён) — час."""
    first = _BAD.get((host, px), 0) < time.time() - 3600
    _BAD[(host, px)] = time.time() + (3600 if isinstance(e, httpx.ProxyError) else 300)
    if first:
        print(f"[календарь] {host} {_route_name(px)}: не вышло ({type(e).__name__}: {re.sub(r'//[^@/]+@', '//', str(e))[:80]})")


def _send(method: str, url: str, write: bool = False, **kw):
    """Запрос к Google по первому пути, который ответит. write — меняет календарь: если запрос уже мог дойти, не повторяем."""
    last: Exception | None = None
    host = httpx.URL(url).host
    routes = _routes(host)
    for px in routes + routes[:1]:
        try:
            with httpx.Client(trust_env=False, timeout=httpx.Timeout(30, connect=6), **({"proxy": px} if px else {})) as c:
                r = c.request(method, url, **kw)
        except httpx.TransportError as e:
            _bad(host, px, e)
            last = e
            if write and not isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError)):
                raise LostReply(str(e)) from e
            continue
        except (ValueError, ImportError, httpx.InvalidURL) as e:      # негодный адрес прокси
            last = httpx.ConnectError(str(e)[:80])
            _bad(host, px, last)
            continue
        if r.status_code >= 500 and not write:
            last = httpx.HTTPError(f"ответ {r.status_code}")
            continue
        _BAD.pop((host, px), None)
        if _USED.get(host) != px:
            _USED[host] = px
            print(f"[календарь] {host}: {_route_name(px)}")
        return r
    raise last or httpx.ConnectError("нет связи")


def _script_call(cmd: str, **kw) -> dict:
    s = _script()
    write = cmd not in ("ping", "events")
    # мост выполняет команду на первом же запросе, а ответ отдаёт по второй ссылке: её читать повторно безопасно
    r = _send("POST", s["url"], write=write, json={"key": s["key"], "cmd": cmd, **kw})
    for _ in range(5):
        if not r.is_redirect:
            break
        try:
            r = _send("GET", str(r.url.join(r.headers.get("location", ""))))
        except httpx.HTTPError as e:
            if write:
                raise LostReply(str(e)) from e
            raise
    try:
        d = r.json()
    except ValueError:
        if "accounts.google" in str(r.url):
            raise PermissionError("script-access")
        r.raise_for_status()
        raise httpx.HTTPError(f"ответ {r.status_code}")
    if d.get("error") == "key":
        raise PermissionError("script-key")
    if d.get("error") == "unknown cmd":
        raise PermissionError("script-old")
    if d.get("error") in ("not found", "recurring"):
        return d                         # разбирает тот, кто спросил
    if d.get("error"):
        raise PermissionError("script: " + str(d["error"])[:200])
    return d


def _parse_dt(v: str, all_day: bool) -> datetime:
    if all_day:
        return datetime.fromisoformat(v[:10]).replace(tzinfo=_local_tz())
    return datetime.fromisoformat(v.replace("Z", "+00:00"))


def _access_token() -> str:
    with LOCK:
        if _cache["access"] and time.time() < _cache["exp"] - 60:
            return _cache["access"]
        try:
            tok = json.loads(TOKEN.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise NotSetup
        c = client_info()
        r = httpx.post("https://oauth2.googleapis.com/token", data={
            "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
            "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"}, timeout=15)
        if r.status_code in (400, 401):
            if "invalid_grant" in r.text:
                raise PermissionError("expired")
            raise PermissionError(r.text[:200])
        r.raise_for_status()
        d = r.json()
        _cache.update(access=d["access_token"], exp=time.time() + int(d.get("expires_in", 3600)))
        return _cache["access"]


def _req(method: str, path: str, **kw) -> dict:
    r = httpx.request(method, f"{API}/{path}", headers={"Authorization": f"Bearer {_access_token()}"}, timeout=15, **kw)
    if r.status_code == 401:
        _cache["access"] = ""
        r = httpx.request(method, f"{API}/{path}", headers={"Authorization": f"Bearer {_access_token()}"}, timeout=15, **kw)
    if r.status_code == 403:
        raise PermissionError(r.text[:200])
    r.raise_for_status()
    return r.json() if r.content else {}


# ------------------------------------------------------------------ чтение
def _local_tz():
    return datetime.now().astimezone().tzinfo


def _calendars() -> list[dict]:
    try:
        items = _req("GET", "users/me/calendarList", params={"minAccessRole": "reader"}).get("items", [])
        items = [c for c in items if c.get("selected", True) and not c.get("hidden")]
        return items[:10] or [{"id": "primary", "summary": ""}]
    except PermissionError:
        raise
    except Exception:  # noqa: BLE001
        return [{"id": "primary", "summary": ""}]


def _live(start: datetime, end: datetime, query: str = "", limit: int = 25) -> list[dict]:
    """События прямо из Google."""
    out = []
    if _script():
        for ev in _script_call("events", start=start.isoformat(), end=end.isoformat(), query=query).get("items", []):
            ad = bool(ev.get("all_day"))
            out.append({"id": ev.get("id", ""), "title": ev.get("title") or "Без названия",
                        "start": _parse_dt(ev["start"], ad), "end": _parse_dt(ev.get("end") or ev["start"], ad),
                        "all_day": ad, "where": ev.get("where", ""), "cal": ev.get("cal", ""),
                        "cal_id": ev.get("cal_id", ""), "recurring": bool(ev.get("recurring"))})
        out.sort(key=lambda x: (x["start"], not x["all_day"]))
        return out[:limit]
    for cal in _calendars():
        params = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                  "orderBy": "startTime", "maxResults": limit}
        if query:
            params["q"] = query
        try:
            items = _req("GET", f"calendars/{_q(cal['id'])}/events", params=params).get("items", [])
        except PermissionError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[календарь] {cal.get('summary')}: {e}")
            continue
        for ev in items:
            if ev.get("status") == "cancelled":
                continue
            s, e = ev.get("start", {}), ev.get("end", {})
            all_day = "date" in s
            st = datetime.fromisoformat(s.get("dateTime") or s["date"])
            en = datetime.fromisoformat(e.get("dateTime") or e.get("date") or s.get("dateTime") or s["date"])
            if all_day:
                st, en = st.replace(tzinfo=_local_tz()), en.replace(tzinfo=_local_tz())
            out.append({"id": ev.get("id", ""), "title": ev.get("summary") or "Без названия", "start": st, "end": en,
                        "all_day": all_day, "where": ev.get("location", ""), "cal": cal.get("summary", ""),
                        "cal_id": cal.get("id", "primary"), "recurring": bool(ev.get("recurringEventId"))})
    out.sort(key=lambda x: (x["start"], not x["all_day"]))
    return out[:limit]


# ------------------------------------------------------------------ копия событий на ПК
def _load_cache():
    with CLOCK:
        if _C["loaded"]:
            return
        _C["loaded"] = True
        try:
            d = json.loads(CACHE.read_text(encoding="utf-8"))
            items = [dict(x, start=datetime.fromisoformat(x["start"]), end=datetime.fromisoformat(x["end"])) for x in d["items"]]
            _C.update({"from": datetime.fromisoformat(d["from"]), "to": datetime.fromisoformat(d["to"]), "at": float(d["at"]), "items": items})
        except (OSError, ValueError, KeyError, TypeError):
            pass


def _cached(start: datetime, end: datetime, query: str = "") -> list[dict] | None:
    """События из копии; None — копии нет или она не покрывает этот период."""
    _load_cache()
    with CLOCK:
        if not _C["at"] or start < _C["from"] or end > _C["to"]:
            return None
        q = query.lower()
        return [dict(x) for x in _C["items"]
                if x["start"] < end and (x["end"] > start or x["start"] >= start) and q in x["title"].lower()]


def sync() -> bool:
    """Обновить копию из Google. Ошибка не теряет прежнюю копию."""
    if not _script():
        return False
    with SYNC_LOCK:
        _load_cache()
        gen = _C["gen"]
        s, _ = _day_bounds(date.today() - timedelta(days=45))
        e, _ = _day_bounds(date.today() + timedelta(days=190))
        try:
            items = _live(s, e, limit=5000)
        except Exception as ex:  # noqa: BLE001
            if not _C["err"]:
                print(f"[календарь] нет связи с Google, показываю копию: {ex}")
            _C["err"] = error_text(ex)
            return False
        with CLOCK:
            if _C["err"]:
                print("[календарь] связь с Google восстановилась")
            _C["err"] = ""
            if gen != _C["gen"]:                 # пока читали, событие изменили: этот ответ уже старый
                return False
            _C.update({"from": s, "to": e, "at": time.time(), "items": items, "dirty": False})
            safe_io.write_text(CACHE, json.dumps({"from": s.isoformat(), "to": e.isoformat(), "at": _C["at"], "items": [
                dict(x, start=x["start"].isoformat(), end=x["end"].isoformat()) for x in items]}, ensure_ascii=False), encoding="utf-8")
        return True


def _changed():
    """Календарь изменили из Джарвиса: копия устарела, перечитать."""
    with CLOCK:
        _C["gen"] += 1
        _C["dirty"] = True
    threading.Thread(target=sync, daemon=True).start()


def events(start: datetime, end: datetime, query: str = "", limit: int = 25) -> list[dict]:
    """События за период: из копии на ПК, если она свежая, иначе из Google; без связи — из копии любой давности."""
    if not _script():
        return _live(start, end, query, limit)
    got = _cached(start, end, query)
    if got is not None and not query and not _C["dirty"] and time.time() - _C["at"] < 3600:
        return got[:limit]
    try:
        return _live(start, end, query, limit)
    except httpx.HTTPError:
        if got is None:
            raise
        return got[:limit]


# ------------------------------------------------------------------ пометки к событиям: семья, за сколько напомнить
def _marks() -> dict:
    try:
        d = json.loads(MARKS.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def set_mark(eid: str, fam: bool | None = None, remind: int | None = None):
    if not eid:
        return
    with CLOCK:
        d = _marks()
        m = d.setdefault(eid, {})
        if fam is not None:
            m["fam"] = bool(fam)
        if remind is not None:
            m["remind"] = max(0, min(int(remind), 7 * 1440))
        safe_io.write_text(MARKS, json.dumps(d, ensure_ascii=False), encoding="utf-8")


def is_family(ev: dict, marks: dict) -> bool:
    m = marks.get(ev["id"]) or {}
    return m["fam"] if "fam" in m else bool(re.search(r"семь|дети|детск|family", ev.get("cal", ""), re.I))


def bridge_version() -> int:
    if time.time() - BRIDGE["at"] > (3600 if BRIDGE["v"] < 4 else 86400):
        BRIDGE["v"] = int(_script_call("ping").get("v", 1)) if _script() else 0
        BRIDGE["at"] = time.time()
    return BRIDGE["v"]


def _q(cal_id: str) -> str:
    from urllib.parse import quote
    return quote(cal_id, safe="")


def _day_bounds(d: date):
    tz = _local_tz()
    s = datetime(d.year, d.month, d.day, tzinfo=tz)
    return s, s + timedelta(days=1)


def _when_word(d: date) -> str:
    today = date.today()
    if d == today:
        return "сегодня"
    if d == today + timedelta(days=1):
        return "завтра"
    return f"в {WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]}"


def _events_md(items: list[dict], d: date | None) -> str:
    def row(ev):
        st, en = ev["start"].astimezone(_local_tz()), ev["end"].astimezone(_local_tz())
        t = "весь день" if ev["all_day"] else f"{st:%H:%M}–{en:%H:%M}"
        return ([] if d else [f"{WD_SHORT[st.weekday()]}, {st:%d.%m}"]) + [t, ev["title"] + (f" ({ev['where']})" if ev["where"] else "")]
    return screen_md.table(([] if d else ["День"]) + ["Время", "Событие"], [row(ev) for ev in items])


def _say_events(items: list[dict], d: date | None, empty: str, ctx: dict | None = None) -> str:
    if not items:
        return empty
    if screen_md.brief(ctx, screen_md.show(ctx, lambda: _events_md(items, d))):
        n = len(items)
        word = "событие" if n % 10 == 1 and n % 100 != 11 else "события" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "событий"
        return (f"{_when_word(d).capitalize()} в календаре" if d else "В календаре") + f" {n} {word}."
    parts = []
    for ev in items[:8]:
        if ev["all_day"]:
            p = f"весь день — {ev['title']}"
        else:
            p = f"в {ev['start'].astimezone(_local_tz()):%H:%M} — {ev['title']}"
        if d is None:
            p = _when_word(ev["start"].astimezone(_local_tz()).date()) + " " + p
        parts.append(p)
    more = f" И ещё {len(items) - 8}." if len(items) > 8 else ""
    head = (_when_word(d).capitalize() + ": ") if d else ""
    return head + "; ".join(parts) + "." + more


def serialize(ev: dict) -> dict:
    """Событие для окна: время — в секундах; id, календарь и исходное начало — чтобы окно могло его изменить."""
    return {"id": ev["id"], "cal_id": ev.get("cal_id", ""), "cal": ev.get("cal", ""), "title": ev["title"],
            "start": ev["start"].timestamp(), "end": ev["end"].timestamp(), "all_day": ev["all_day"],
            "where": ev["where"], "recurring": bool(ev.get("recurring")), "orig": ev["start"].isoformat()}


def state() -> dict:
    """Для окна: от какого времени события и нет ли обрыва."""
    return {"at": _C["at"], "error": _C["err"], "bridge": BRIDGE["v"], "remind": DEFAULT["remind"]}


def range_events(d1: date, d2: date) -> list[dict]:
    """События с d1 по d2 включительно, с пометками (для окна)."""
    s, _ = _day_bounds(d1)
    _, e = _day_bounds(d2)
    marks = _marks()
    return [dict(serialize(x), fam=is_family(x, marks), remind=(marks.get(x["id"]) or {}).get("remind"))
            for x in events(s, e, limit=600)]


def brief(limit: int = 6) -> dict:
    """Для окна Джарвиса: события на сегодня (оставшиеся) и ближайшее."""
    now = datetime.now().astimezone()
    s, e = _day_bounds(date.today())
    today = [ev for ev in events(s, e) if ev["all_day"] or ev["end"] > now]
    nxt = events(now, now + timedelta(days=14), limit=3)
    nxt = [ev for ev in nxt if not ev["all_day"]]

    ser = serialize
    tmr = events(*_day_bounds(date.today() + timedelta(days=1)))
    week = events(e, e + timedelta(days=7), limit=30)          # со завтрашнего дня на неделю вперёд
    return {"today": [ser(x) for x in today[:limit]], "tomorrow": [ser(x) for x in tmr[:12]],
            "week": [ser(x) for x in week], "next": ser(nxt[0]) if nxt else None}


# ------------------------------------------------------------------ добавление
REPEATS = {"day", "week", "month", "year"}


def add_event(when: str, title: str, minutes: int = 60, where: str = "", repeat: str = "",
              fam: bool = False, remind: int | None = None) -> dict:
    when = when.strip()
    tz = _local_tz()
    body: dict = {"summary": title.strip()[:200]}
    if where:
        body["location"] = where.strip()[:200]
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}):(\d{2}))?", when)
    if not m:
        raise ValueError("дата")
    d = date.fromisoformat(m.group(1))
    if m.group(2):
        st = datetime(d.year, d.month, d.day, int(m.group(2)), int(m.group(3)), tzinfo=tz)
        en = st + timedelta(minutes=max(5, min(minutes, 24 * 60)))
        body["start"], body["end"] = {"dateTime": st.isoformat()}, {"dateTime": en.isoformat()}
    else:
        body["start"], body["end"] = {"date": d.isoformat()}, {"date": (d + timedelta(days=1)).isoformat()}
    if _script():
        kw = {"title": body["summary"], "where": body.get("location", "")}
        if "date" in body["start"]:
            kw["date"] = body["start"]["date"]
        else:
            kw["start"], kw["end"] = body["start"]["dateTime"], body["end"]["dateTime"]
        if repeat in REPEATS:
            if bridge_version() < 4:     # старый мост повтор молча пропустит
                raise PermissionError("script-repeat")
            kw["repeat"] = repeat
        try:
            new = _script_call("add", **kw).get("event") or {}
        finally:
            _changed()
        if fam or remind is not None:
            set_mark(new.get("id", ""), fam=fam or None, remind=remind)
        return body                      # дальше нужны только start/summary
    if repeat in REPEATS:
        raise PermissionError("script-repeat")
    new = _req("POST", "calendars/primary/events", json=body)
    if fam or remind is not None:
        set_mark(new.get("id", ""), fam=fam or None, remind=remind)
    return new


# ------------------------------------------------------------------ перенос, удаление, свободное время
def find_upcoming(words: str) -> dict | None:
    now = datetime.now().astimezone()
    items = events(now - timedelta(hours=2), now + timedelta(days=90), query=words, limit=10)
    if not items:   # поиск Google по словам строгий — пробуем сами по части слов
        ws = [w[:5].lower() for w in re.findall(r"\w+", words) if len(w) > 2]
        items = [e for e in events(now - timedelta(hours=2), now + timedelta(days=60), limit=100)
                 if ws and all(w in e["title"].lower() for w in ws)]
    return items[0] if items else None


def _when_full(ev: dict) -> str:
    st = ev["start"].astimezone(_local_tz())
    return _when_word(st.date()) + ("" if ev["all_day"] else f" в {st:%H:%M}")


def conflicts(start: datetime, end: datetime, skip_id: str = "") -> list[dict]:
    return [e for e in events(start - timedelta(hours=12), end + timedelta(hours=12), limit=50)
            if not e["all_day"] and e["id"] != skip_id and e["start"] < end and e["end"] > start]


def move_event(ev: dict, when: str):
    if ev.get("recurring"):
        raise ValueError("recurring")
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}):(\d{2}))?", when.strip())
    if not m:
        raise ValueError("дата")
    d = date.fromisoformat(m.group(1))
    tz = _local_tz()
    if m.group(2):
        st = datetime(d.year, d.month, d.day, int(m.group(2)), int(m.group(3)), tzinfo=tz)
        dur = (ev["end"] - ev["start"]) if not ev["all_day"] else timedelta(hours=1)
        en = st + dur
    else:
        st = en = None
    if _script():
        kw = {"id": ev["id"], "cal_id": ev.get("cal_id", ""), "orig_start": ev["start"].isoformat()}
        if st:
            kw.update(start=st.isoformat(), end=en.isoformat())
        else:
            kw["date"] = d.isoformat()
        try:
            r = _script_call("move", **kw)
        finally:
            _changed()
        if r.get("error") == "not found":
            raise LookupError
        return st, en
    body = ({"start": {"dateTime": st.isoformat()}, "end": {"dateTime": en.isoformat()}} if st else
            {"start": {"date": d.isoformat()}, "end": {"date": (d + timedelta(days=1)).isoformat()}})
    _req("PATCH", f"calendars/{_q(ev.get('cal_id') or 'primary')}/events/{_q(ev['id'])}", json=body)
    return st, en


def delete_event(ev: dict, scope: str = ""):
    """scope — для повторяющегося события: one — только этот день, series — все повторы (мост v4)."""
    if ev.get("recurring") and not (scope in ("one", "series") and _script() and bridge_version() >= 4):
        raise ValueError("recurring")
    if _script():
        kw = {"scope": scope} if ev.get("recurring") else {}
        try:
            r = _script_call("delete", id=ev["id"], cal_id=ev.get("cal_id", ""), orig_start=ev["start"].isoformat(), **kw)
        finally:
            _changed()
        if r.get("error") == "recurring":
            raise ValueError("recurring")
        if r.get("error") == "not found":
            raise LookupError
        return
    _req("DELETE", f"calendars/{_q(ev.get('cal_id') or 'primary')}/events/{_q(ev['id'])}")


def update_event(ref: dict, title: str | None = None, where: str | None = None,
                 start: datetime | None = None, end: datetime | None = None, day: date | None = None):
    """Изменить событие из окна. ref: {id, cal_id, orig (ISO начала), all_day, start, end}.
    Время: start+end (с часами) или day (на весь день); None — не менять."""
    if ref.get("recurring"):
        raise ValueError("recurring")
    orig = datetime.fromisoformat(ref["orig"])
    if _script():
        kw = {"id": ref["id"], "cal_id": ref.get("cal_id", ""), "orig_start": orig.isoformat()}
        if title is not None:
            kw["title"] = title.strip()[:200] or "Событие"
        if where is not None:
            kw["where"] = where.strip()[:200]
        if day is not None:
            kw["date"] = day.isoformat()
        elif start and end:
            kw.update(start=start.isoformat(), end=end.isoformat())
        try:
            r = _script_call("update", **kw)
        except PermissionError as e:
            # старый мост (v2) не знает «update»: время ещё можно поменять через «move»
            if str(e) != "script-old" or title is not None or where is not None:
                raise
            r = _script_call("move", **{k: v for k, v in kw.items() if k in ("id", "cal_id", "orig_start", "date", "start", "end")})
        finally:
            _changed()
        if r.get("error") == "not found":
            raise LookupError
        if r.get("error") == "recurring":
            raise ValueError("recurring")
        return
    body: dict = {}
    if title is not None:
        body["summary"] = title.strip()[:200] or "Событие"
    if where is not None:
        body["location"] = where.strip()[:200]
    if day is not None:
        body["start"], body["end"] = {"date": day.isoformat()}, {"date": (day + timedelta(days=1)).isoformat()}
    elif start and end:
        body["start"], body["end"] = {"dateTime": start.isoformat()}, {"dateTime": end.isoformat()}
    if body:
        _req("PATCH", f"calendars/{_q(ref.get('cal_id') or 'primary')}/events/{_q(ref['id'])}", json=body)


def delete_ref(ref: dict, scope: str = ""):
    """Удалить событие по ссылке из окна (подтверждение спрашивает само окно)."""
    delete_event({"id": ref["id"], "cal_id": ref.get("cal_id", ""), "recurring": bool(ref.get("recurring")),
                  "start": datetime.fromisoformat(ref["orig"])}, scope)


def error_text(e: Exception) -> str:
    """Понятный текст ошибки для окна."""
    if isinstance(e, NotSetup):
        return "Google Календарь не подключён: запустите «Подключить Google Календарь.bat»."
    if isinstance(e, LookupError):
        return "Событие уже не найдено — возможно, его изменили в самом календаре. Обновите список."
    if isinstance(e, ValueError) and str(e) == "recurring":
        return "Это повторяющееся событие — его можно изменить только в самом Google Календаре."
    if isinstance(e, ValueError):
        return "Не понял дату или время."
    if isinstance(e, LostReply):
        return "Связь оборвалась на полпути. Посмотрите, появилось ли изменение в календаре, прежде чем повторять."
    if isinstance(e, PermissionError):
        if str(e) == "script-repeat":
            return ("Чтобы создавать повторяющиеся события, обновите мост: запустите «Подключить Google Календарь.bat» "
                    "→ Enter («обновить код»).")
        if str(e) == "script-old":
            return ("Чтобы менять название и место, обновите мост: запустите «Подключить Google Календарь.bat» "
                    "→ Enter («обновить код»). Время меняется и без этого.")
        if str(e) == "expired":
            return "Вход в Google истёк: запустите «Подключить Google Календарь.bat»."
        return "Google не дал доступ к календарю: запустите «Подключить Google Календарь.bat» ещё раз."
    if isinstance(e, httpx.HTTPError):
        return "Нет связи с Google Календарём. Проверьте интернет."
    return "Не получилось: " + str(e)[:150]


def free_slots(d: date, minutes: int, cfg: dict) -> list[tuple[datetime, datetime]]:
    h1, h2 = (cfg.get("work_hours") or [9, 21])[:2]
    tz = _local_tz()
    day_s = datetime(d.year, d.month, d.day, int(h1), tzinfo=tz)
    day_e = datetime(d.year, d.month, d.day, int(h2), tzinfo=tz)
    now = datetime.now().astimezone()
    if d == now.date():
        day_s = max(day_s, (now + timedelta(minutes=15 - now.minute % 15)).replace(second=0, microsecond=0))
    busy = sorted((e["start"], e["end"]) for e in events(*_day_bounds(d), limit=50) if not e["all_day"])
    out, cur = [], day_s
    for bs, be in busy:
        if bs > cur and (bs - cur) >= timedelta(minutes=minutes):
            out.append((cur, min(bs, day_e)))
        cur = max(cur, be)
        if cur >= day_e:
            break
    if day_e - cur >= timedelta(minutes=minutes):
        out.append((cur, day_e))
    return [(a.astimezone(tz), b.astimezone(tz)) for a, b in out if b > a]


# ------------------------------------------------------------------ напоминания перед событиями (фон)
DEFAULT = {"remind": 15}


def _soon(mins: int) -> str:
    """«через 15 минут», «через 2 часа», «завтра» — для напоминания."""
    def form(n, one, few, many):
        return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many
    if mins < 60:
        return f"через {mins} {form(mins, 'минуту', 'минуты', 'минут')}"
    h, m = divmod(round(mins / 5) * 5, 60)
    if h >= 24:
        d = round(h / 24)
        return f"через {d} {form(d, 'день', 'дня', 'дней')}"
    return ("через час" if h == 1 else f"через {h} {form(h, 'час', 'часа', 'часов')}") + (f" {m} мин" if m else "")


def _sync_loop():
    while True:
        try:
            if _script():
                sync()
                bridge_version()
        except Exception as e:  # noqa: BLE001
            print(f"[календарь] копия: {e}")
        time.sleep(SYNC_EVERY)


def _notify_loop(ctx: dict):
    before = DEFAULT["remind"]
    title = ctx["config"].get("user_title", "сэр")
    while True:
        try:
            if configured():
                try:
                    done = json.loads(NOTIFIED.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    done = {}
                now = datetime.now().astimezone()
                marks = _marks()
                far = max([before] + [int(m.get("remind") or 0) for m in marks.values()])
                for ev in events(now, now + timedelta(minutes=far + 1), limit=300):
                    lead = (marks.get(ev["id"]) or {}).get("remind")
                    lead = before if lead is None else int(lead)
                    if ev["all_day"] or lead <= 0 or not now < ev["start"] <= now + timedelta(minutes=lead + 1):
                        continue
                    key = f"{ev['id']}|{ev['start'].isoformat()}"
                    if key in done:
                        continue
                    mins = max(1, round((ev["start"] - now).total_seconds() / 60))
                    ctx["core"].events.say(f"{title.capitalize()}, {_soon(mins)} — {ev['title']}"
                                           + (f", {ev['where']}" if ev["where"] else "") + ".")
                    done[key] = time.time()
                done = {k: v for k, v in done.items() if time.time() - v < 9 * 86400}
                safe_io.write_text(NOTIFIED, json.dumps(done), encoding="utf-8")
        except PermissionError as e:
            if str(e) == "expired" and time.time() - getattr(_notify_loop, "warned", 0) > 86400:
                _notify_loop.warned = time.time()
                ctx["core"].events.say(f"{title.capitalize()}, вход в Google Календарь истёк. Запустите «Подключить "
                                       "Google Календарь» — после этого входить заново больше не придётся.")
        except Exception as e:  # noqa: BLE001
            print(f"[календарь] напоминания: {e}")
        time.sleep(60)


def start(ctx: dict):
    """Запускается сервером один раз: держит копию событий, следит за ближайшими и напоминает голосом."""
    DEFAULT["remind"] = int((ctx["config"].get("calendar") or {}).get("remind_before_min", 15))
    threading.Thread(target=_sync_loop, daemon=True).start()
    threading.Thread(target=_notify_loop, args=(ctx,), daemon=True).start()


# ------------------------------------------------------------------ команды
def run(arg: str, ctx: dict):
    parts = [p.strip() for p in arg.split("|")]
    cmd = parts[0].lower()
    try:
        today = date.today()
        if cmd in ("today", "сегодня", ""):
            s, e = _day_bounds(today)
            now = datetime.now().astimezone()
            items = [ev for ev in events(s, e) if ev["all_day"] or ev["end"] > now]
            return _say_events(items, today, "На сегодня в календаре больше ничего нет.", ctx)
        if cmd in ("tomorrow", "завтра"):
            d = today + timedelta(days=1)
            return _say_events(events(*_day_bounds(d)), d, "На завтра в календаре ничего нет.", ctx)
        if cmd == "day" and len(parts) > 1:
            d = date.fromisoformat(parts[1])
            return _say_events(events(*_day_bounds(d)), d, f"{_when_word(d).capitalize()} в календаре ничего нет.", ctx)
        if cmd == "week":
            s = datetime.now().astimezone()
            return _say_events(events(s, s + timedelta(days=7)), None, "На ближайшую неделю в календаре ничего нет.", ctx)
        if cmd == "next":
            now = datetime.now().astimezone()
            items = [ev for ev in events(now, now + timedelta(days=30), limit=5) if not ev["all_day"]]
            if not items:
                return "Ближайший месяц встреч в календаре нет."
            ev = items[0]
            st = ev["start"].astimezone(_local_tz())
            return f"Ближайшее: {_when_word(st.date())} в {st:%H:%M} — {ev['title']}" + (f", {ev['where']}" if ev["where"] else "") + "."
        if cmd == "find" and len(parts) > 1:
            now = datetime.now().astimezone()
            return _say_events(events(now, now + timedelta(days=90), query=parts[1], limit=5), None,
                               f"Не нашёл в календаре «{parts[1]}».", ctx)
        if cmd == "add" and len(parts) >= 3:
            opts = [p for p in parts[3:] if re.fullmatch(r"семья|(remind|repeat)\s*=\s*\w+", p, re.I)]
            rest = [p for p in parts[3:] if p not in opts]
            kv = dict(re.split(r"\s*=\s*", o.lower(), maxsplit=1) for o in opts if "=" in o)
            minutes = int(rest[0]) if rest and rest[0].isdigit() else 60
            where = rest[1] if len(rest) > 1 else ""
            ev = add_event(parts[1], parts[2], minutes, where, repeat=kv.get("repeat", ""), fam=len(opts) > len(kv),
                           remind=int(kv["remind"]) if kv.get("remind", "").isdigit() else None)
            s = ev.get("start", {})
            st = datetime.fromisoformat(s.get("dateTime") or s.get("date"))
            when = _when_word(st.date()) + (f" в {st:%H:%M}" if "dateTime" in s else "")
            warn = ""
            if "dateTime" in s:
                en = datetime.fromisoformat(ev["end"]["dateTime"])
                busy = [e for e in conflicts(st, en) if e["title"] != parts[2].strip()[:200]]
                if busy:
                    warn = f" Обратите внимание: в это время уже есть «{busy[0]['title']}»."
            word = {"day": "каждый день", "week": "каждую неделю", "month": "каждый месяц", "year": "каждый год"}.get(kv.get("repeat", ""), "")
            return f"Добавил в календарь: {parts[2]}, {when}{', ' + word if word else ''}.{warn}"
        if cmd == "free":
            d = date.fromisoformat(parts[1]) if len(parts) > 1 and parts[1] else today
            minutes = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 30
            slots = free_slots(d, minutes, ctx["config"].get("calendar") or {})
            if not slots:
                return f"{_when_word(d).capitalize()} свободных окон нет."
            shown = screen_md.show(ctx, lambda: screen_md.bullets([f"{a:%H:%M}–{b:%H:%M}" for a, b in slots]))
            if screen_md.brief(ctx, shown):
                return f"{_when_word(d).capitalize()} свободно:"
            txt = ", ".join(f"с {a:%H:%M} до {b:%H:%M}" for a, b in slots[:5])
            return f"{_when_word(d).capitalize()} свободно: {txt}."
        if cmd == "move" and len(parts) >= 3:
            ev = find_upcoming(parts[1])
            if not ev:
                return f"Не нашёл в календаре «{parts[1]}»."
            try:
                st, en = move_event(ev, parts[2])
            except ValueError as e:
                if str(e) == "recurring":
                    return f"«{ev['title']}» — повторяющееся событие, его лучше перенести в самом календаре."
                raise
            moved = dict(ev, start=st or ev["start"], all_day=st is None)
            if st is None:
                moved["start"] = datetime.fromisoformat(parts[2].strip()[:10]).replace(tzinfo=_local_tz())
            warn = ""
            if st:
                busy = conflicts(st, en, skip_id=ev["id"])
                if busy:
                    warn = f" В это время уже есть «{busy[0]['title']}»."
            return f"Перенёс «{ev['title']}»: теперь {_when_full(moved)}.{warn}"
        if cmd == "delete" and len(parts) >= 2:
            ev = find_upcoming(parts[1])
            if not ev:
                return f"Не нашёл в календаре «{parts[1]}»."
            if ev.get("recurring"):
                return f"«{ev['title']}» — повторяющееся событие, его лучше удалить в самом календаре."
            PENDING.clear()
            PENDING.update(ev=ev, t=time.time())
            title = ctx["config"].get("user_title", "сэр")
            return f"Удалить из календаря «{ev['title']}», {_when_full(ev)}, {title}?"
        if cmd == "delete_confirm":
            ev, t = PENDING.get("ev"), PENDING.get("t", 0)
            if not ev or time.time() - t > PENDING_TTL:
                PENDING.clear()
                return "Нечего удалять: сначала скажите, какое событие убрать."
            if time.time() - t < MIN_CONFIRM_DELAY:
                return None          # подтверждение в том же ответе, что и вопрос, — не считается
            PENDING.clear()
            delete_event(ev)
            return f"Удалил «{ev['title']}»."
        return "Не понял, что сделать с календарём."
    except NotSetup:
        return "Google Календарь ещё не подключён. Запустите в папке Джарвиса «Подключить Google Календарь»."
    except PermissionError as e:
        print(f"[календарь] доступ: {e}")
        if str(e) == "expired":
            return ("Вход в Google истёк. Запустите «Подключить Google Календарь» — это новый способ, "
                    "после него входить каждую неделю больше не придётся.")
        if str(e) == "script-repeat":
            return error_text(e)
        if str(e) == "script-old":
            return ("Чтобы переносить и удалять события, обновите мост: запустите «Подключить Google Календарь» "
                    "и выберите «обновить код» — это пара минут.")
        if str(e).startswith("script"):
            return ("Мост к Google Календарю не отвечает как надо. Запустите «Подключить Google Календарь» ещё раз — "
                    "ссылка и ключ обновятся.")
        return "Google не даёт доступ к календарю. Запустите заново «Подключить Google Календарь»."
    except LookupError:
        return "Событие уже не найдено в календаре — возможно, его изменили."
    except ValueError:
        return "Не понял дату для календаря."
    except LostReply as e:
        return error_text(e)
    except httpx.HTTPError as e:
        print(f"[календарь] {e}")
        return "Не удалось связаться с Google Календарём. Проверьте интернет."
