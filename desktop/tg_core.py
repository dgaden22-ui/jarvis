"""Один постоянный клиент Telegram (Telethon) на весь процесс Джарвиса (18.12.2026).

Раньше умение telegram.py подключалось к Telegram на каждую команду (2–4 секунды). Теперь:
  • один TelegramClient на файле data/telegram.session живёт в своём фоновом потоке со своим asyncio-циклом
    (поток «telegram-core»); все умения зовут call(fn) — fn(client) выполняется в этом цикле;
  • больше никто в процессе Джарвиса этот файл не открывает (sqlite не блокируется двумя клиентами).
    Агент (tools/telegram_mcp.py) — отдельный процесс, копирует вход в память и файл открывает только на чтение;
  • обрыв связи — при следующем вызове клиент переподключается сам (и пересоздаётся, если сломался);
  • ЗАЩИТА В КОДЕ: запросы, которые помечают сообщения прочитанными (Read*: ReadHistory, ReadMentions, …) и удаляют
    (Delete*), не уходят в Telegram — пользователь читает сам. Исключение — пункт меню в окне, нажатый им самим (by_user). Отправка — только через умение telegram.py (draft → «да»)
    или кнопку «Отправить» в окне «Телеграм» (её нажимает сам пользователь).
Приём новых сообщений (updates) выключен: файлы и видео tg_features.py проверяет опросом раз в несколько минут.
"""
from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SESSION = ROOT / "data" / "telegram"            # Telethon допишет .session
BLOCKED_PREFIXES = ("Read", "Delete")           # не помечать прочитанным, ничего не удалять

# Read*/Delete* разрешаются только внутри call(..., by_user=True) — это действия, которые пользователь сам выбрал кнопкой
# или пунктом меню в окне «Телеграм» (маршруты проверяют, что запрос пришёл из страницы окна).
_BY_USER = contextvars.ContextVar("tg_by_user", default=False)
_S: dict = {"loop": None, "thread": None, "client": None, "lock": threading.Lock(), "err": "", "at": 0.0}


class NotSetup(Exception):
    pass


class Blocked(Exception):
    pass


def creds() -> tuple[int, str] | None:
    try:
        from dotenv import dotenv_values
        v = dotenv_values(ROOT / "keys.env")
    except Exception:  # noqa: BLE001
        return None
    api_id = (v.get("TELEGRAM_API_ID") or "").strip()
    api_hash = (v.get("TELEGRAM_API_HASH") or "").strip()
    if not api_id.isdigit() or len(api_hash) < 20:
        return None
    return int(api_id), api_hash


def configured() -> bool:
    return bool(creds()) and SESSION.with_suffix(".session").exists()


def _client_class():
    from telethon import TelegramClient

    class GuardedClient(TelegramClient):
        """Запросы Read*/Delete* (пометить прочитанным, удалить) не уходят в Telegram."""

        async def _call(self, sender, request, *args, **kwargs):
            reqs = request if isinstance(request, (list, tuple)) else [request]
            for r in reqs:
                name = type(r).__name__
                if name.startswith(BLOCKED_PREFIXES) and not _BY_USER.get():
                    raise Blocked(f"Запрос {name} запрещён Джарвисом (не помечаем прочитанным и не удаляем).")
            return await super()._call(sender, request, *args, **kwargs)

    return GuardedClient


def _loop_thread():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _S["loop"] = loop
    loop.run_forever()


def _ensure_loop() -> asyncio.AbstractEventLoop:
    with _S["lock"]:
        if _S["loop"] is None or not (_S["thread"] and _S["thread"].is_alive()):
            _S["loop"] = None
            t = threading.Thread(target=_loop_thread, daemon=True, name="telegram-core")
            t.start()
            _S["thread"] = t
            for _ in range(200):
                if _S["loop"] is not None:
                    break
                time.sleep(0.01)
        return _S["loop"]


async def _client():
    c = _S["client"]
    if c is not None:
        if c.is_connected():
            return c
        try:                                    # обрыв — переподключаемся тем же клиентом
            await c.connect()
            if await c.is_user_authorized():
                return c
        except Exception as e:  # noqa: BLE001
            print(f"[telegram] переподключение не удалось: {type(e).__name__}: {e}")
        try:
            await c.disconnect()
        except Exception:  # noqa: BLE001
            pass
        _S["client"] = None
    cr = creds()
    if not cr or not SESSION.with_suffix(".session").exists():
        raise NotSetup
    cls = _client_class()
    kw = dict(device_model="J.A.R.V.I.S.", app_version="1.0", connection_retries=5, retry_delay=2,
              auto_reconnect=True)
    try:
        c = cls(str(SESSION), *cr, receive_updates=False, **kw)
    except TypeError:                           # старый Telethon без receive_updates
        c = cls(str(SESSION), *cr, **kw)
    await c.connect()
    if not await c.is_user_authorized():
        await c.disconnect()
        raise NotSetup
    _S["client"] = c
    return c


async def _wrap(fn, by_user: bool = False):
    _BY_USER.set(bool(by_user))                 # своя задача asyncio — значение видно только этому вызову
    c = await _client()
    try:
        return await fn(c)
    except Exception as e:  # noqa: BLE001
        n = type(e).__name__
        if "AuthKey" in n or "Unauthorized" in n or "SessionRevoked" in n:   # вход отозван — забыть клиента
            try:
                await c.disconnect()
            except Exception:  # noqa: BLE001
                pass
            _S["client"] = None
            raise NotSetup from e
        raise


def call(fn, timeout: float = 90, by_user: bool = False):
    """Выполнить async fn(client) в потоке Telegram и вернуть результат (вызывать из обычных потоков).
    by_user=True — только для действий, выбранных пользовательом в окне (пометить прочитанным, удалить)."""
    if not configured():
        raise NotSetup
    loop = _ensure_loop()
    if threading.current_thread() is _S["thread"]:
        raise RuntimeError("tg_core.call нельзя звать из потока Telegram")
    fut = asyncio.run_coroutine_threadsafe(_wrap(fn, by_user), loop)
    try:
        res = fut.result(timeout)
        _S["err"], _S["at"] = "", time.time()
        return res
    except Exception as e:  # noqa: BLE001
        fut.cancel()
        _S["err"] = f"{type(e).__name__}: {e}"[:300]
        raise


def status() -> dict:
    c = _S["client"]
    return {"configured": configured(), "connected": bool(c and c.is_connected()), "last_ok": _S["at"],
            "error": _S["err"]}
