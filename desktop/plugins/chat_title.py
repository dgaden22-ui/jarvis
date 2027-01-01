"""Чаты для шторки в приложении на телефоне (08.12.2026): переименовать, удалить, перенести в проект, искать по тексту.

Файл-умение: Джарвис подхватывает его сам. При запуске (start) добавляет телефону команды
chat_rename, chat_delete, chat_move, chat_search в remote_link.METHODS — сам server.py править не нужно.
Как умение для «мозга» — переименовать текущий чат.
"""
from __future__ import annotations

import json
import sys
import time

NAME = "chat_title"
DESCRIPTION = "переименовать текущий чат (разговор). Аргумент — новое название."
EXAMPLE = "[[chat_title: Брекеты Ивановой]]"


def _srv():
    """Модуль server.py (он запущен как __main__) — там CONV, CORE и обработчики окна."""
    for name in ("__main__", "server"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "CONV"):
            return m
    raise RuntimeError("обновите Джарвиса на компьютере")


def _ok(r):
    """Обработчики окна при ошибке возвращают JSONResponse — превращаем в исключение с понятным текстом."""
    code = getattr(r, "status_code", None)
    if code is not None and hasattr(r, "body"):
        try:
            data = json.loads(r.body)
        except Exception:  # noqa: BLE001
            data = {}
        if code >= 400:
            raise RuntimeError(str(data.get("error") or "ошибка"))
        return data
    return r


def _changed(s):
    try:
        s.CORE.events.push({"type": "chat"})      # окно на ПК обновит список чатов
    except Exception:  # noqa: BLE001
        pass


def m_rename(p):
    s = _srv()
    cid, title = str(p.get("id") or ""), " ".join(str(p.get("title") or "").split())[:80]
    if not cid or not title:
        raise ValueError("пустое название")
    r = _ok(s.conversations_rename(s.RenameIn(id=cid, title=title)))
    _changed(s)
    return {"ok": True, "title": title, **(r if isinstance(r, dict) else {})}


def m_delete(p):
    s = _srv()
    cid = str(p.get("id") or "")
    r = _ok(s.conversation_delete(s.IdIn(id=cid)))
    if not (isinstance(r, dict) and r.get("ok")):
        raise ValueError("чат не найден")
    _changed(s)
    return {"ok": True}


def m_move(p):
    """project — id проекта; пусто или «none» — без проекта."""
    s = _srv()
    cid = str(p.get("id") or "")
    pid = str(p.get("project") or "none")
    _ok(s.projects_move(s.ProjectIn(id=pid, description=cid)))
    _changed(s)
    return {"ok": True}


def _snip(text: str, i: int, n: int) -> str:
    a, b = max(i - 50, 0), min(i + n + 70, len(text))
    out = " ".join(text[a:b].split())
    return ("…" if a > 0 else "") + out + ("…" if b < len(text) else "")


def m_search(p):
    """Поиск по тексту сообщений во всех чатах: {q} → [{id, title, updated, project, snip}] (до 40, не дольше 15 с)."""
    s = _srv()
    q = " ".join(str(p.get("q") or "").lower().replace("ё", "е").split())
    if len(q) < 2:
        return {"items": []}
    out, t0 = [], time.time()
    cur = getattr(s.CONV, "current", None) or {}
    for it in s.CONV.list(2000):
        if time.time() - t0 > 15 or len(out) >= 40:
            break
        cid = it.get("id")
        c = cur if cur.get("id") == cid else None
        if c is None:
            try:
                _, c = s.CONV.find(cid)
            except Exception:  # noqa: BLE001
                c = None
        if not c:
            continue
        title = str(c.get("title") or it.get("title") or "")
        hit = ""
        for m in reversed(c.get("messages", []) or []):
            t = str(m.get("text") or "")
            i = t.lower().replace("ё", "е").find(q)
            if i >= 0:
                hit = _snip(t, i, len(q))
                break
        if not hit and q in title.lower().replace("ё", "е"):
            hit = title
        if hit:
            out.append({"id": cid, "title": title or "Без названия", "updated": it.get("updated"),
                        "project": it.get("project"), "snip": hit})
    return {"items": out, "partial": time.time() - t0 > 15}


METHODS = {"chat_rename": m_rename, "chat_delete": m_delete, "chat_move": m_move, "chat_search": m_search}


def start(_ctx):
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
        print("[телефон] шторка чатов: переименовать, удалить, перенести, поиск по тексту — готово")
    except Exception as e:  # noqa: BLE001
        print(f"[телефон] шторка чатов: {e}")


def run(arg: str, ctx: dict):
    s = _srv()
    title = " ".join((arg or "").split())[:80]
    if not title:
        return "Скажите, как назвать чат."
    try:
        m_rename({"id": s.CONV.current["id"], "title": title})
    except Exception as e:  # noqa: BLE001
        return f"Не получилось переименовать: {e}"
    return f"Чат назван «{title}»."
