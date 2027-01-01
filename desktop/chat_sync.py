"""Синхронизация чатов по событию: лёгкий websocket /ws/chats.

Когда в чат попадает новое сообщение (с телефона, из окна, от агента), всем подписчикам уходит
{"type":"message","chat_id":…,"msg":{role,text,ts},…}. Окно Джарвиса дописывает его в открытый чат
или помечает другой чат индикатором. Опроса по таймеру нет (только ping раз в 25 с, чтобы соединение не засыпало).

Подключение — одна строка в server.py: chat_sync.install(CONV); эндпоинт — chat_sync.register(app).
Откат: убрать эти строки (или вернуть server.py.bak-chatsync-*).
"""
from __future__ import annotations

import asyncio
import threading
import time

from fastapi import WebSocket, WebSocketDisconnect

_subs: set = set()          # (loop, queue)
_lock = threading.Lock()
_tl = threading.local()     # origin: кто сейчас пишет (id окна), чтобы окно не дублировало своё же сообщение
_conv = None


class origin:
    """with chat_sync.origin(client_id): … — сообщения, добавленные в этом потоке, помечаются клиентом-автором."""
    def __init__(self, cid: str):
        self.cid = (cid or "")[:40]

    def __enter__(self):
        self.prev = getattr(_tl, "o", "")
        _tl.o = self.cid

    def __exit__(self, *a):
        _tl.o = self.prev


def publish(ev: dict):
    with _lock:
        subs = list(_subs)
    for loop, q in subs:
        try:
            loop.call_soon_threadsafe(q.put_nowait, ev)
        except Exception:  # noqa: BLE001
            pass


def install(conv):
    """Оборачивает conv.add: после записи сообщения — событие подписчикам."""
    global _conv
    if getattr(conv, "_chat_sync", False):
        return
    _conv = conv
    orig = conv.add

    def add(role, text, *a, **k):
        c = conv.current
        before = len(c.get("messages", [])) if c else 0
        og = k.get("origin")
        far = bool(og) and bool(c) and og.get("id") != c.get("id")      # пишем в чат, который сейчас не текущий
        r = orig(role, text, *a, **k)
        try:
            if far:
                if not og.get("private") and (text or "").strip():
                    c2 = conv.find(og["id"])[1]
                    m = ((c2 or {}).get("messages") or [None])[-1]
                    if m and m.get("text") == text:
                        publish({"type": "message", "chat_id": og["id"], "project": c2.get("project"),
                                 "title": c2.get("title", ""), "updated": c2.get("updated"), "count": len(c2["messages"]),
                                 "origin": getattr(_tl, "o", ""),
                                 "msg": {"role": m.get("role"), "text": m.get("text"), "ts": m.get("ts")}})
                        return r
            c = conv.current
            msgs = c.get("messages", [])
            if len(msgs) > before and not conv.private:
                m = msgs[-1]
                publish({"type": "message", "chat_id": c["id"], "project": c.get("project"),
                         "title": c.get("title", ""), "updated": c.get("updated"), "count": len(msgs),
                         "origin": getattr(_tl, "o", ""),
                         "msg": {"role": m.get("role"), "text": m.get("text"), "ts": m.get("ts")}})
        except Exception:  # noqa: BLE001
            pass
        return r

    conv.add = add
    conv._chat_sync = True


def register(app):
    @app.websocket("/ws/chats")
    async def chats_ws(ws: WebSocket):
        await ws.accept()
        q: asyncio.Queue = asyncio.Queue()
        item = (asyncio.get_running_loop(), q)
        with _lock:
            _subs.add(item)
        try:
            cur = (getattr(_conv, "current", None) or {}).get("id")
            await ws.send_json({"type": "hello", "current": cur, "ts": time.time()})

            async def reader():             # входящие игнорируем, но читаем — чтобы заметить разрыв
                while True:
                    await ws.receive_text()
            rt = asyncio.create_task(reader())
            try:
                while not rt.done():
                    try:
                        ev = await asyncio.wait_for(q.get(), 25)
                    except asyncio.TimeoutError:
                        ev = {"type": "ping", "ts": time.time()}
                    await ws.send_json(ev)
            finally:
                rt.cancel()
        except (WebSocketDisconnect, RuntimeError):
            pass
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _lock:
                _subs.discard(item)
