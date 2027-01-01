"""Новое в приложении на телефоне (22.12.2026): ответить заново, ветка чата, картинки в чате, новая задача агенту,
правила агента, утренняя карточка. Команды добавляются в remote_link.METHODS при запуске.

- ask_redo      — последний вопрос чата задать заново (pref — другой моделью); ответ забирают через ask_parts;
- chat_fork     — новый чат с перепиской до выбранного сообщения;
- file_thumb    — уменьшенная картинка из вложений;
- agent_new     — новая задача агенту отдельным тредом;
- agent_policy  — экран «Правила агента»: показать, сохранить, вернуть как было;
- morning       — клиника, календарь, пропущенные звонки и вопросы агента одной карточкой.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import re
import sys
import threading
import time
from pathlib import Path

NAME = "phone_plus"
DESCRIPTION = "служебное: дополнительные команды приложения на телефоне. Вызывать не нужно."
EXAMPLE = ""


def _rl():
    import remote_link
    return remote_link


def _api() -> dict:
    return _rl().S["api"] or {}


def _conv():
    return _api()["core"].conversations


def _id(v) -> str:
    return re.sub(r"[^\w-]", "", str(v or ""))[:60]


# ------------------------------------------------------------------ ответить заново
def _with_model(brain, pref: str, fn):
    """Один ответ другой моделью: выбор в настройках не меняется."""
    if not pref or pref == brain.pref:
        return fn()
    import backup_ai
    if pref == "claude_sub":
        if not brain.sub_ready():
            raise ValueError("Claude по подписке на компьютере не подключён")
    elif pref not in ("auto", "claude"):
        s = backup_ai.settings(brain.config, pref)
        if not s or s.get("id") != pref:
            raise ValueError("эта модель на компьютере не подключена")
    old = brain.pref
    other = (pref == "claude_sub") != (old == "claude_sub")        # другой вход Claude Code — другая сессия
    with brain.lock:
        brain.pref = pref
        if other:
            brain.session_id = None
            brain._close_live()
    try:
        return fn()
    finally:
        with brain.lock:
            if brain.pref == pref:                                 # за это время модель не выбрали вручную
                brain.pref = old
            brain.session_id = None                                # основная модель перечитает чат вместе с этим ответом
            brain._close_live()
        conv = _conv()
        with conv.lock:
            conv.current["session_id"] = None
            if not conv.private:
                conv._save()


def _redo(p: dict, voice: bool) -> dict:
    """Идёт уже внутри нужного чата (remote_link._in_chat)."""
    conv, brain = _conv(), _api()["brain"]
    with conv.lock:
        c = conv.current
        msgs = c.get("messages", [])
        n = next((i for i in range(len(msgs) - 1, -1, -1) if msgs[i].get("role") == "user"
                  and not str(msgs[i].get("text") or "").startswith("[Результат с телефона]")), -1)
        if n < 0:
            raise ValueError("в этом чате ещё нет вопроса")
        want = str(p.get("text") or "").strip()
        q = msgs[n]
        text = str(q.get("text") or "").split("\n📎 ")[0]
        new = str(p.get("new_text") or "").strip()[:30000]          # «Исправить и повторить»: вопрос с правкой (29.12)
        if want and want[:200] != text.strip()[:200]:               # на компьютере в чат уже написали другое
            raise ValueError("в чате появились новые сообщения — обновите его")
        old = msgs[n:]
        c["replaced"] = (c.get("replaced") or [])[-9:] + [old]      # прежний ответ не пропадает
        c["messages"] = msgs[:n]
        if not conv.private:
            conv._save()                                            # пустой чат _save не трогает — запишет handle_text
    brain.restore(None, c["messages"])
    files = [f.get("id") for f in q.get("files") or [] if f.get("id")]
    kw = {"source": "телефон", "files": files, "phone": bool(p.get("phone")), "spoken": bool(p.get("spoken")), "rich": True}
    try:
        return _with_model(brain, str(p.get("pref") or ""), lambda: _api()["handle_text"](new or text, voice=voice, **kw))
    except Exception:
        with conv.lock:                                             # не вышло спросить — возвращаем как было
            if conv.current is c and len(c["messages"]) <= n:
                c["messages"] = msgs[:n] + old
                if not conv.private:
                    conv._save()
        raise


def m_voice_prefs(_p):
    """Настройки голоса с ПК: вечером телефон говорит тише в те же часы, столько же ждёт следующий вопрос."""
    c = _api().get("config") or {}
    ev = c.get("evening")
    ok = isinstance(ev, (list, tuple)) and len(ev) == 2
    return {"evening": [int(ev[0]), int(ev[1])] if ok else ([22, 7] if ev is None else []),
            "evening_volume": float(c.get("evening_volume") or 0.6), "follow_up_sec": float(c.get("follow_up_sec", 8))}


def m_ask_redo(p):
    if not p.get("chat"):
        raise ValueError("не указан чат")
    p = dict(p)
    ask = {**p, "text": str(p.get("text") or "") or "…", "files": [], "_run": lambda voice: _redo(p, voice)}
    out = _rl().METHODS["ask_live"](ask)                           # с push-уведомлением, если приложение закроют
    return out


# ------------------------------------------------------------------ ветка чата
def m_chat_fork(p):
    """{id, idx, text} → новый чат с перепиской до сообщения idx включительно."""
    import safe_io
    conv = _conv()
    cid = _id(p.get("id"))
    with conv.lock:
        c, folder = (conv.current, conv.current_folder) if conv.current.get("id") == cid else (None, None)
        if c is None:
            folder, c = conv.find(cid)
        if not c:
            raise ValueError("чат не найден")
        msgs = c.get("messages", [])
        want = str(p.get("text") or "").strip()[:120]

        def same(m):
            return not want or str(m.get("text") or "").strip().startswith(want)
        try:
            i = int(p.get("idx"))
        except (TypeError, ValueError):
            i = -1
        if not (0 <= i < len(msgs) and same(msgs[i])):
            i = next((k for k in range(len(msgs) - 1, -1, -1) if want and same(msgs[k])), -1)
        if i < 0:
            raise ValueError("не нашёл это сообщение в чате")
        new = conv._fresh()
        title = re.sub(r" \(ветка\)$", "", c.get("title") or "Без названия")[:60] + " (ветка)"
        new.update(title=title, project=c.get("project"), source="phone", fork={"id": cid, "idx": i},
                   messages=[dict(m) for m in msgs[:i + 1]])
        d = Path(folder) if folder else conv.dir
        d.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(d / f"{new['id']}.json", json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    _api()["core"].events.push({"type": "chat"})
    return {"id": new["id"], "title": title, "project": new.get("project")}


# ------------------------------------------------------------------ картинки
def m_file_thumb(p):
    """{id, w} → {data: base64 JPEG, w, h}: сами фото большие, в ленту чата хватает уменьшенного."""
    import attachments
    from PIL import Image, ImageOps
    f = attachments.resolve(str(p.get("id") or ""))
    if not f or attachments.kind(f) != "image":
        raise ValueError("картинки уже нет на компьютере")
    side = max(200, min(int(p.get("w") or 900), 1600))
    with Image.open(f) as im:
        im.draft("RGB", (side, side))
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGBA")
            back = Image.new("RGB", im.size, "white")
            back.paste(im, mask=im.getchannel("A"))
            im = back
        im.thumbnail((side, side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
    return {"data": base64.b64encode(buf.getvalue()).decode(), "w": im.width, "h": im.height}


# ------------------------------------------------------------------ агент
def m_agent_new(p):
    """{text, files} → {thread, status}: как «Новая задача» в окне, основной чат не занят."""
    import agent
    import agent_schemes
    import attachments
    text = str(p.get("text") or "").strip()[:20000]
    if not text:
        raise ValueError("напишите, что сделать")
    paths = [x for x in (attachments.resolve(str(f)) for f in (p.get("files") or [])[:10]) if x]
    cfg = dict(_api()["config"])
    cfg["_conversations"] = _conv()
    agent.allow(True, "телефон")
    agent.note_request(text, paths)
    task = text + "".join(f"\n[Приложен файл: {x}]" for x in paths)
    job = agent_schemes.launch(task, _api()["brain"], cfg, source="тред")
    return {"thread": job.get("thread"), "status": job.get("status")}


def m_agent_policy(p):
    import agent_policy
    if p.get("reset"):
        return agent_policy.reset()
    if "modes" in p or "own" in p:
        return agent_policy.save(p.get("modes"), p.get("own"))
    return agent_policy.view()


# ------------------------------------------------------------------ утренняя карточка
_morning: dict = {"at": 0.0, "key": "", "v": None}
_mlock = threading.Lock()


def _clinic() -> dict | None:
    if "onec" not in (_api().get("plugins") or {}):
        return None

    def go(mod, D, od, cl, cfg):
        rows = D.day_load(od, cl, mod.midnight(dt.date.today()))
        busy = [r for r in rows if r.get("n")]
        return {"booked": sum(r.get("n") or 0 for r in rows), "first": sum(r.get("first") or 0 for r in rows),
                "doctors": len(busy), "free": round(sum(r.get("free") or 0 for r in rows), 1)}
    return _rl()._with_1c(go)


def _calendar() -> dict | None:
    cal = (_api().get("plugins") or {}).get("calendar")
    if cal is None or not cal.configured():
        return None
    b = cal.brief()
    return {"today": [{k: e.get(k) for k in ("title", "start", "all_day", "where")} for e in b["today"][:6]]}


def _missed() -> dict | None:
    calls = (_api().get("plugins") or {}).get("calls")
    if calls is None:
        return None
    ctx = {"config": _api()["config"], "plugins": _api().get("plugins")}
    today = dt.date.today()
    rows = []
    for d in (today - dt.timedelta(days=1), today):
        rows += calls.active(calls.fetch_calls(ctx, d), ctx["config"])
    rows.sort(key=lambda c: c["start"])
    miss = calls.missed(rows)
    return {"n": len(miss), "items": [{"phone": c["phone"], "start": c["start"]} for c in miss[-5:]]}


def _agent() -> dict:
    import agent_talk
    import agent_threads
    return {"asks": [{"question": str(q.get("question") or "")[:200], "thread": q.get("thread")}
                     for q in agent_talk.all_pending()[:3]],
            "unread": [{"id": t["id"], "title": str(t.get("title") or "")[:120]} for t in agent_threads.listing(30)
                       if t.get("unread") and t.get("state") not in ("running", "queued")][:5]}


PARTS = {"clinic": _clinic, "calendar": _calendar, "missed": _missed}


def m_morning(p):
    """{fresh} → {date, clinic, calendar, missed, agent, failed: [...]}; части, которых нет на компьютере, — null."""
    today = dt.date.today().isoformat()
    with _mlock:
        if p.get("fresh") or _morning["key"] != today or time.time() - _morning["at"] > 600 or _morning["v"].get("failed"):
            out: dict = {}
            failed: list[str] = []

            def one(name, fn):
                try:
                    r = fn()
                    out[name] = r
                except Exception as e:  # noqa: BLE001
                    print(f"[телефон] сводка, {name}: {e}", file=sys.stderr)
                    failed.append(name)
            ts = {n: threading.Thread(target=one, args=(n, f), daemon=True) for n, f in PARTS.items()}
            for t in ts.values():
                t.start()
            end = time.time() + 45
            for t in ts.values():
                t.join(max(0.0, end - time.time()))
            v = dict(out)
            v["failed"] = sorted(set(failed) | {n for n, t in ts.items() if t.is_alive()})
            _morning.update(at=time.time(), key=today, v=v)
        v = dict(_morning["v"])
    return {"date": today, "at": _morning["at"], "clinic": v.get("clinic"), "calendar": v.get("calendar"),
            "missed": v.get("missed"), "failed": v["failed"], "agent": _agent()}


METHODS = {"ask_redo": m_ask_redo, "voice_prefs": m_voice_prefs, "chat_fork": m_chat_fork, "file_thumb": m_file_thumb, "agent_new": m_agent_new,
           "agent_policy": m_agent_policy, "morning": m_morning}


def start(_ctx):
    try:
        _rl().METHODS.update(METHODS)
        print("[телефон] новое в приложении: заново, ветки, картинки, правила агента, сводка — готово")
    except Exception as e:  # noqa: BLE001
        print(f"[телефон] phone_plus: {e}")


def run(_arg: str, _ctx: dict):
    return "Эти команды работают в приложении на телефоне."
