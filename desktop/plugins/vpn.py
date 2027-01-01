"""VPN-сервер на Marzban: статус (сервер, память, процессор, ядро Xray, пользователи, трафик) и перезапуск ядра Xray —
только после «да» пользователя (проверяется здесь, в коде; по расписанию не выполняется).

Доступ — API панели Marzban: config.json → "vpn": {"url": "https://панель:порт"}, учётка администратора —
MARZBAN_USER / MARZBAN_PASSWORD в keys.env (лучше отдельный администратор jarvis). Подключение —
«Подключить VPN-сервер.bat». Фоновая проверка каждые 15 минут: если VPN упал — сообщение в Телеграм-бот.
Панель сама по себе не показатель: путь до неё рвётся, когда VPN работает (31.12.2026). Поэтому, если панель молчит,
проверяются сами входы VPN (SERVERS), и тревога только если не отвечает вход.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import socket
import ssl
import threading
import time
from pathlib import Path

import httpx

NAME = "vpn"
DESCRIPTION = (
    "VPN-сервер пользователя (панель Marzban). Аргументы: status — состояние сервера и VPN (результат придёт "
    "следующим сообщением); restart — подготовить перезапуск VPN (ядра Xray): Джарвис спросит подтверждение; "
    "ПЕРЕЗАПУСКАЙ ТОЛЬКО ПОСЛЕ ЯВНОГО «ДА»: restart_confirm. Перезапуск на несколько секунд отключает всех, "
    "кто сейчас подключён к VPN.")
EXAMPLE = "[[vpn: status]]"

ROOT = Path(__file__).resolve().parent.parent
PENDING: dict = {}
MIN_CONFIRM_DELAY = 2.0
PENDING_TTL = 300
WATCH_EVERY = 15 * 60
_tok = {"token": "", "until": 0.0}
CTX: dict = {}
# Входы VPN: адрес, порт, имя сайта-прикрытия REALITY. Другие — config.json → vpn.servers тем же списком.
SERVERS: list = []   # пример: [["Германия", "203.0.113.10", 443, "www.example.com"]]
WATCH = {"down_since": 0.0, "told": False}


def _settings() -> dict | None:
    v = (CTX.get("config") or {}).get("vpn") or {}
    try:
        from dotenv import dotenv_values
        k = dotenv_values(ROOT / "keys.env")
    except Exception:  # noqa: BLE001
        k = {}
    url, user, pw = (v.get("url") or "").rstrip("/"), (k.get("MARZBAN_USER") or "").strip(), k.get("MARZBAN_PASSWORD") or ""
    if not (url and user and pw):
        return None
    return {"url": url, "user": user, "pw": pw, "verify": v.get("verify_ssl", True)}


def configured() -> bool:
    return _settings() is not None


def _client(s: dict) -> httpx.Client:
    return httpx.Client(base_url=s["url"], timeout=20, verify=bool(s["verify"]), follow_redirects=True)


def _login(c: httpx.Client, s: dict) -> str:
    if _tok["token"] and time.time() < _tok["until"]:
        return _tok["token"]
    r = c.post("/api/admin/token", data={"username": s["user"], "password": s["pw"], "grant_type": "password"})
    if r.status_code in (401, 403):
        raise PermissionError("Marzban не принял логин или пароль администратора")
    r.raise_for_status()
    _tok.update(token=r.json()["access_token"], until=time.time() + 6 * 3600)
    return _tok["token"]


def api(method: str, path: str, s: dict | None = None):
    s = s or _settings()
    if not s:
        raise RuntimeError("VPN-сервер не подключён")
    with _client(s) as c:
        for attempt in range(2):
            r = c.request(method, path, headers={"Authorization": f"Bearer {_login(c, s)}"})
            if r.status_code == 401 and attempt == 0:
                _tok["token"] = ""                   # токен истёк — входим заново
                continue
            if r.status_code == 403:
                raise PermissionError("у администратора нет прав (нужен sudo-администратор Marzban)")
            r.raise_for_status()
            return r.json() if r.content else {}
    return {}


def _gb(b) -> str:
    try:
        b = float(b)
    except (TypeError, ValueError):
        return "?"
    return f"{b / 1024 ** 3:.1f} ГБ" if b < 1024 ** 4 else f"{b / 1024 ** 4:.2f} ТБ"


def status_data(s: dict | None = None) -> dict:
    sysd = api("GET", "/api/system", s)
    try:
        core = api("GET", "/api/core", s)
    except Exception:  # noqa: BLE001
        core = {}
    return {"system": sysd, "core": core}


def status_text(d: dict) -> str:
    sy, co = d["system"], d["core"]
    mem = ""
    if sy.get("mem_total"):
        mem = f"память занята на {round(100 * float(sy.get('mem_used', 0)) / float(sy['mem_total']))}% " \
              f"({_gb(sy.get('mem_used'))} из {_gb(sy.get('mem_total'))})"
    cpu = f"процессор {round(float(sy.get('cpu_usage', 0)))}%" if "cpu_usage" in sy else ""
    started = co.get("started")
    core = ("ядро Xray работает" if started else "ЯДРО XRAY НЕ ЗАПУЩЕНО — VPN не работает") if started is not None else ""
    users = []
    if "online_users" in sy:
        users.append(f"сейчас онлайн {sy['online_users']}")
    if "users_active" in sy:
        users.append(f"активных пользователей {sy['users_active']} из {sy.get('total_user', '?')}")
    traffic = ""
    if "incoming_bandwidth" in sy:
        traffic = f"трафик всего: входящий {_gb(sy['incoming_bandwidth'])}, исходящий {_gb(sy['outgoing_bandwidth'])}"
    ver = f"Marzban {sy.get('version', '')}".strip() + (f", Xray {co['version']}" if co.get("version") else "")
    return "; ".join(x for x in [core, mem, cpu, ", ".join(users), traffic, ver] if x) + "."


def _err_text(e: Exception) -> str:
    if isinstance(e, PermissionError):
        return f"Панель VPN не пускает: {e}. Запустите «Подключить VPN-сервер» ещё раз."
    if isinstance(e, httpx.ConnectError) or isinstance(e, httpx.TimeoutException):
        return "VPN-сервер не отвечает: панель Marzban недоступна. Возможно, сервер завис или выключен."
    return f"Панель VPN ответила ошибкой: {str(e)[:120]}"


def restart_confirm() -> str:
    if not PENDING:
        return "Перезапуск не готовился. Скажите «перезапусти VPN», и я спрошу подтверждение."
    age = time.time() - PENDING["at"]
    if age < MIN_CONFIRM_DELAY:
        return "Сначала подтвердите перезапуск, сэр."   # «да» должно прийти отдельной репликой
    PENDING.clear()
    if age > PENDING_TTL:
        return "Подтверждение устарело — скажите «перезапусти VPN» ещё раз."
    try:
        api("POST", "/api/core/restart")
    except Exception as e:  # noqa: BLE001
        return _err_text(e)
    time.sleep(4)
    try:
        ok = api("GET", "/api/core").get("started")
    except Exception:  # noqa: BLE001
        ok = None
    print("[vpn] ядро Xray перезапущено")
    return "VPN перезапущен, ядро работает." if ok else "Команду перезапуска сервер принял; проверю состояние — скажите «статус VPN»."


# ------------------------------------------------------------------ фоновая проверка
def _tls_ok(host: str, port: int, name: str, tries: int = 3) -> bool:
    """Вход VPN отвечает? Xray на обычный TLS показывает сайт-прикрытие; остановлен Xray или туннель — рукопожатия нет."""
    for i in range(tries):
        try:
            with socket.create_connection((host, int(port)), timeout=10) as raw:
                with ssl.create_default_context().wrap_socket(raw, server_hostname=name):
                    return True
        except OSError:                              # сюда же входят ssl.SSLError и таймаут
            if i + 1 < tries:
                time.sleep(3)
    return False


def _dead_servers() -> list[str]:
    """Названия входов VPN, которые не отвечают."""
    servers = ((CTX.get("config") or {}).get("vpn") or {}).get("servers") or SERVERS
    return [n for n, host, port, name in servers if not _tls_ok(host, port, name)]


def _internet_ok() -> bool:
    return _tls_ok("ya.ru", 443, "ya.ru", 2)


def _tell(text: str):
    tg = (CTX.get("plugins") or {}).get("tgbot")
    if tg and getattr(tg, "configured", lambda: False)():
        tg.send("🛡 " + text)
    st = (CTX.get("ui_state") or (lambda: {}))()
    if time.time() - float(st.get("at") or 0) < 60 and CTX.get("core"):
        CTX["core"].events.say("Сэр, " + text[0].lower() + text[1:])


def _check_once():
    try:
        d = status_data()
        down = d["core"].get("started") is False
        why = "ядро Xray остановлено — VPN не работает" if down else ""
        hint = " Перезапустить VPN — скажите «перезапусти VPN»."
    except Exception as e:  # noqa: BLE001
        dead = _dead_servers()
        if dead and not _internet_ok():
            return                                   # интернета нет на самом ПК — о сервере судить нельзя
        down, hint = bool(dead), ""
        why = "не отвечает " + " и ".join(dead) if dead else ""
        if not dead:
            print(f"[vpn] панель не ответила ({type(e).__name__}), но входы VPN работают")
    if down:
        if not WATCH["down_since"]:
            WATCH["down_since"] = time.time()
            return                                   # одна неудача — может, мигнула сеть; ждём следующей проверки
        if not WATCH["told"]:
            WATCH["told"] = True
            _tell(f"VPN-сервер: {why.rstrip('.')}.{hint}")
    else:
        if WATCH["told"]:
            _tell("VPN-сервер снова работает.")
        WATCH.update(down_since=0.0, told=False)


@safe_io.keep_alive("vpn")
def _loop():
    time.sleep(60)
    while True:
        if configured():
            try:
                _check_once()
            except Exception as e:  # noqa: BLE001
                print(f"[vpn] проверка: {e}")
        time.sleep(WATCH_EVERY if not WATCH["down_since"] or WATCH["told"] else 180)


def start(ctx: dict):
    CTX.update(ctx)
    threading.Thread(target=_loop, daemon=True).start()


def run(arg: str, ctx: dict):
    CTX.update(ctx)
    if not configured():
        return "VPN-сервер не подключён — запустите «Подключить VPN-сервер»."
    cmd = (arg or "status").split("|", 1)[0].strip().lower()
    if cmd == "status":
        try:
            return {"followup": "Состояние VPN-сервера: " + status_text(status_data()) +
                                " Перескажи пользователю коротко; если что-то не так — скажи прямо."}
        except Exception as e:  # noqa: BLE001
            dead = _dead_servers()
            if dead:
                return _err_text(e) + " Не отвечает: " + ", ".join(dead) + "."
            return "VPN работает: все серверы отвечают. Подробностей нет, панель Marzban сейчас недоступна."
    if cmd == "restart":
        PENDING.clear()
        PENDING["at"] = time.time()
        return "Перезапустить VPN? Все, кто сейчас подключён, на несколько секунд потеряют связь."
    if cmd == "restart_confirm":
        return restart_confirm()
    if cmd == "cancel":
        PENDING.clear()
        return "Отменено."
    return "Не понял, что сделать с VPN-сервером."
