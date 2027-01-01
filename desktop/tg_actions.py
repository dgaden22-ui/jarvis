"""Действия окна «Телеграм» по правой кнопке мыши и отправка файлов (18.12.2026).

Всё здесь меняет Telegram и вызывается ТОЛЬКО из страницы окна (маршруты проверяют Origin + Sec-Fetch-Site, см.
tg_features.register_routes) — то есть по клику пользователь в меню или по кнопке «Отправить». Удаление, очистку истории и
удаление чата окно дополнительно переспрашивает в своём диалоге. Пометка прочитанным и удаление проходят защиту
tg_core только с by_user=True — у сводки, наблюдателя файлов и агента такого права нет.

  chat_action {id, op[, hours]}: pin, unpin, read, unread, mute (hours: 1/8/0 — навсегда), unmute, archive, clear, delete
  msg_action {id, ids[], op[, text, revoke, to]}: pin, unpin, edit, delete, forward, save
  upload (поток байт, заголовок X-Name) → токен; send_files {id, tokens[], caption, as_file, reply_to}; upload_cancel
"""
from __future__ import annotations

import re
import shutil
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import tg_core

ROOT = Path(__file__).resolve().parent
UPLOAD = ROOT / "data" / "telegram_upload"
DL_ROOT = Path.home() / "Downloads" / "Из Телеграма"
FILE_MAX = 2 * 1024 * 1024 * 1024        # 2 ГБ — предел Telegram для обычного аккаунта
EDIT_HOURS = 48


def _safe(s: str, limit: int = 120) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(s or "")).strip(" .")
    return (s or "файл")[:limit]


def _call(fn, timeout: float = 120):
    return tg_core.call(fn, timeout=timeout, by_user=True)


# ------------------------------------------------------------------ чат
def chat_action(p: dict) -> dict:
    from telethon import functions, types
    cid, op = int(p.get("id")), str(p.get("op") or "")

    async def go(c):
        ent = await c.get_input_entity(cid)
        dp = types.InputDialogPeer(peer=ent)
        if op in ("pin", "unpin"):
            await c(functions.messages.ToggleDialogPinRequest(peer=dp, pinned=op == "pin"))
        elif op == "read":
            await c.send_read_acknowledge(ent)
            try:
                await c(functions.messages.MarkDialogUnreadRequest(peer=dp, unread=False))
            except Exception:  # noqa: BLE001
                pass
        elif op == "unread":
            await c(functions.messages.MarkDialogUnreadRequest(peer=dp, unread=True))
        elif op in ("mute", "unmute"):
            h = float(p.get("hours") or 0)
            until = 0 if op == "unmute" else (2 ** 31 - 1 if h <= 0 else int(time.time() + h * 3600))
            await c(functions.account.UpdateNotifySettingsRequest(
                peer=types.InputNotifyPeer(peer=ent), settings=types.InputPeerNotifySettings(mute_until=until)))
        elif op == "archive":
            await c.edit_folder(ent, 1)
        elif op == "unarchive":
            await c.edit_folder(ent, 0)
        elif op == "clear":
            await c(functions.messages.DeleteHistoryRequest(peer=ent, max_id=0, just_clear=True, revoke=False))
        elif op == "delete":
            await c.delete_dialog(ent)
        else:
            return False
        return True
    ok = _call(go)
    if ok:
        print(f"[telegram] окно: чат {cid} — {op} (выбрано в меню)")
    return {"ok": bool(ok)} if ok else {"ok": False, "error": "неизвестное действие"}


# ------------------------------------------------------------------ сообщения
def msg_action(p: dict) -> dict:
    cid, op = int(p.get("id")), str(p.get("op") or "")
    ids = [int(x) for x in (p.get("ids") or [])][:100]
    if not ids:
        return {"ok": False, "error": "не выбраны сообщения"}

    async def go(c):
        ent = await c.get_entity(cid)
        if op == "pin":
            await c.pin_message(ent, ids[0], notify=False)
        elif op == "unpin":
            await c.unpin_message(ent, ids[0])
        elif op == "edit":
            text = str(p.get("text") or "").strip()
            m = await c.get_messages(ent, ids=ids[0])
            if not m or not m.out:
                return "Изменять можно только свои сообщения."
            if datetime.now(timezone.utc) - m.date > timedelta(hours=EDIT_HOURS):
                return "Сообщение старше 48 часов — Telegram не даст его изменить."
            if not text and not m.media:
                return "Пустой текст."
            await c.edit_message(ent, ids[0], text)
        elif op == "delete":
            revoke = bool(p.get("revoke"))
            if revoke:                      # «у всех» — только свои сообщения
                msgs = await c.get_messages(ent, ids=ids)
                if any(m is None or not m.out for m in msgs):
                    return "Удалить у всех можно только свои сообщения."
            await c.delete_messages(ent, ids, revoke=revoke)
        elif op == "forward":
            to = [int(x) for x in (p.get("to") or [])][:20]
            if not to:
                return "Не выбрано, кому переслать."
            for t in to:
                await c.forward_messages(await c.get_entity(t), ids, from_peer=ent)
        elif op == "save":
            name = getattr(ent, "title", None) or " ".join(
                x for x in (getattr(ent, "first_name", None), getattr(ent, "last_name", None)) if x) or str(cid)
            folder = DL_ROOT / _safe(name, 80)
            folder.mkdir(parents=True, exist_ok=True)
            saved = []
            for m in await c.get_messages(ent, ids=ids):
                if not m or not m.media:
                    continue
                fname = getattr(m.file, "name", None) or f"telegram_{cid}_{m.id}{m.file.ext or ''}"
                path = folder / _safe(fname)
                if path.exists():
                    path = folder / f"{path.stem}_{m.id}{path.suffix}"
                got = await c.download_media(m, file=str(path))
                if got:
                    saved.append(Path(got).name)
            if not saved:
                return "В выбранных сообщениях нет файлов."
            return {"saved": saved, "folder": str(folder)}
        else:
            return "неизвестное действие"
        return True
    res = _call(go, timeout=1800 if op == "save" else 120)
    if res is True:
        print(f"[telegram] окно: чат {cid} — сообщения {op} ×{len(ids)} (выбрано в меню)")
        return {"ok": True}
    if isinstance(res, dict):
        return {"ok": True, **res}
    return {"ok": False, "error": str(res)}


def send_text(p: dict) -> dict:
    """Текст из окна, в том числе ответом на сообщение (reply_to)."""
    cid, text = int(p.get("id")), str(p.get("text") or "").strip()
    reply = int(p.get("reply_to") or 0) or None
    if not text:
        return {"ok": False, "error": "пустое сообщение"}
    if len(text) > 4096:
        return {"ok": False, "error": "слишком длинное сообщение (больше 4096 знаков)"}

    async def go(c):
        m = await c.send_message(await c.get_entity(cid), text, reply_to=reply)
        return m.id
    mid = tg_core.call(go)
    print(f"[telegram] окно: отправлено в чат {cid} (кнопкой «Отправить»), {len(text)} знаков"
          + (" — ответом" if reply else ""))
    return {"ok": True, "id": mid}


# ------------------------------------------------------------------ файлы
def _cleanup_old():
    if not UPLOAD.exists():
        return
    for d in UPLOAD.iterdir():
        try:
            if time.time() - d.stat().st_mtime > 6 * 3600:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


async def upload(request) -> dict:
    """Файл из окна во временную папку (потоком, без чтения целиком в память). Вернёт токен."""
    _cleanup_old()
    from urllib.parse import unquote
    name = _safe(unquote(request.headers.get("x-name") or "file"))
    tok = uuid.uuid4().hex[:16]
    d = UPLOAD / tok
    d.mkdir(parents=True, exist_ok=True)
    path, size = d / name, 0
    with open(path, "wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > FILE_MAX:
                f.close()
                shutil.rmtree(d, ignore_errors=True)
                return {"ok": False, "error": "файл больше 2 ГБ — Telegram такой не примет"}
            f.write(chunk)
    if not size:
        shutil.rmtree(d, ignore_errors=True)
        return {"ok": False, "error": "пустой файл"}
    return {"ok": True, "token": tok, "name": name, "size": size}


def _paths(tokens) -> list[Path]:
    out = []
    for t in tokens or []:
        t = str(t)
        if not re.fullmatch(r"[0-9a-f]{16}", t):
            continue
        out += [p for p in (UPLOAD / t).iterdir() if p.is_file()] if (UPLOAD / t).is_dir() else []
    return out


def upload_cancel(p: dict) -> dict:
    for t in p.get("tokens") or []:
        if re.fullmatch(r"[0-9a-f]{16}", str(t)):
            shutil.rmtree(UPLOAD / str(t), ignore_errors=True)
    return {"ok": True}


PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}


def send_files(p: dict) -> dict:
    cid = int(p.get("id"))
    paths = _paths(p.get("tokens"))
    if not paths:
        return {"ok": False, "error": "файлы не найдены (загрузите ещё раз)"}
    caption = str(p.get("caption") or "").strip()[:1024]
    as_file = bool(p.get("as_file"))
    reply = int(p.get("reply_to") or 0) or None

    async def go(c):
        ent = await c.get_entity(cid)
        media = [x for x in paths if x.suffix.lower() in PHOTO_EXT | VIDEO_EXT]
        other = [x for x in paths if x not in media]
        sent = 0
        if media:
            if as_file or len(media) == 1:
                for i, x in enumerate(media):
                    await c.send_file(ent, str(x), caption=caption if (i == 0 and not other) else None,
                                      force_document=as_file, reply_to=reply)
                    sent += 1
            else:                                   # несколько фото/видео — альбомом (по 10)
                for i in range(0, len(media), 10):
                    part = [str(x) for x in media[i:i + 10]]
                    await c.send_file(ent, part, caption=caption if (i == 0 and not other) else None, reply_to=reply)
                    sent += len(part)
        for i, x in enumerate(other):
            await c.send_file(ent, str(x), caption=caption if i == len(other) - 1 else None, force_document=True,
                              reply_to=reply)
            sent += 1
        return sent
    try:
        n = tg_core.call(go, timeout=6 * 3600)
    finally:
        upload_cancel({"tokens": p.get("tokens")})
    print(f"[telegram] окно: отправлено файлов в чат {cid}: {n} (кнопкой «Отправить»)")
    return {"ok": True, "sent": n}
