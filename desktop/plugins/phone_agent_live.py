"""Работа агента — на телефоне (22.12.2026).

Приложение показывает то же, что панель «Работа агента» в окне: задача, этапы, что делается сейчас, очередь,
вопрос агента с вариантами ответа, «Остановить». Команды добавляются в remote_link.METHODS при запуске,
сами agent.py, server.py и remote_link.py не правятся.

- agent_live    — что агент делает сейчас (коротко: наружу не уходят сырые команды и пути);
- agent_answer  — ответ на вопрос агента;
- agent_halt    — остановить задачу id (очередь остаётся и пойдёт дальше);
- agent_unqueue — убрать задачу из очереди;
- agent_settings — экран «Агент»: схема, основной агент и его модель, модели по ролям. Без параметров — только
  показать; с scheme / engine / model / role — сохранить (то же, что меню «Агент» и «Схема» в окне).
"""
from __future__ import annotations

NAME = "phone_agent_live"
DESCRIPTION = "служебное: показывает работу агента в приложении на телефоне. Вызывать не нужно."
EXAMPLE = ""


def _human(agent, raw) -> str:
    fn = getattr(agent, "human_step", None)
    try:
        return str(fn(raw) if fn else "")[:160]
    except Exception:  # noqa: BLE001
        return ""


def _log(agent, steps, n: int = 5) -> list[str]:
    """Последние действия человеческими словами, без повторов подряд."""
    out: list[str] = []
    for s in steps or []:
        h = _human(agent, s)
        if h and (not out or out[-1] != h):
            out.append(h)
    return out[-n:]


def _job(agent, j: dict, deep: bool = True) -> dict:
    v = {"id": j.get("id"), "title": str(j.get("request") or "")[:300], "role": str(j.get("role") or "")[:60],
         "engine": j.get("engine") or "", "model": j.get("model") or "", "scheme": j.get("scheme") or "",
         "status": j.get("status"), "ok": bool(j.get("ok")), "stopped": bool(j.get("stopped")),
         "elapsed": int(j.get("elapsed") or 0), "finished": j.get("finished") or 0,
         "plan": [{"text": str(p.get("text") or "")[:160], "status": p.get("status") or "pending"}
                  for p in (j.get("plan") or [])[:30]],
         "log": _log(agent, j.get("steps"))}
    if j.get("thread"):
        v["thread"] = j["thread"]                 # уведомление на телефоне открывает сразу этот тред
    if j.get("result"):
        v["result"] = str(j["result"])[:1200]
        whole = str((getattr(agent, "JOBS", {}).get(j.get("id")) or {}).get("result") or j["result"])
        at = [i for i in (whole.find("**Проверено:**"), whole.find("**Не проверено:**")) if i >= 0]
        if at:                                    # для уведомления «Агент закончил»: что проверено, а что нет
            v["verdict"] = whole[min(at):][:700]
    if deep:
        v["children"] = [_job(agent, k, False) for k in (j.get("children") or [])[-8:]]
    return v


BUSY = ("running", "queued")


def _waiting(d: dict) -> dict:
    """«Ждут вас» (29.12.2026), то же правило, что в окне: вопросы агента, потом прерванные и непрочитанные треды."""
    qs = [{k: q.get(k) for k in ("question", "options", "rec", "job", "thread", "t")} for q in d.get("questions") or []]
    titles = {t["id"]: t.get("title") or "" for t in d.get("threads") or []}
    for q in qs:
        q["title"] = str(titles.get(q.get("thread")) or "")[:80]
    asked = {q["thread"] for q in qs if q.get("thread")}
    rest = [t for t in d.get("threads") or [] if t["id"] not in asked and t.get("state") not in BUSY
            and (t.get("state") == "interrupted" or t.get("unread"))]
    return {"questions": qs, "waiting": len(qs) + len(rest)}


def m_live(_p):
    import agent
    d = agent.live()
    out = {"running": bool(d.get("running")),
           "queue": [{"text": str(q.get("request") or q.get("task") or "")[:200], "t": q.get("t") or 0}
                     for q in d.get("queue") or []],
           "question": d.get("question"), **_waiting(d), "more": max(0, len(d.get("jobs") or []) - 1),
           "unread": sum(1 for t in d.get("threads") or [] if t.get("unread") and t.get("state") not in ("running", "queued"))}
    if d.get("job"):
        out["job"] = _job(agent, d["job"])
    if d.get("last"):
        out["last"] = _job(agent, d["last"], False)
    return out


def m_answer(p):
    import agent_talk
    text = str(p.get("text") or "").strip()
    if not text:
        raise ValueError("пустой ответ")
    job = str(p.get("job") or "") or None          # вопросов может быть несколько: ответ идёт задаче, которая спросила
    q = agent_talk.pending(job)
    # пока телефон показывал старый вопрос, агент мог задать другой — на него этот ответ не отдаём
    if p.get("question") and q and str(q.get("question") or "") != str(p["question"]):
        return {"ok": False}
    return {"ok": bool(q) and agent_talk.answer(text, job)}


def m_halt(p):
    import agent
    job = str(p.get("id") or "")
    if not job:                                   # без номера agent.stop() очистил бы и очередь
        raise ValueError("не указана задача")
    try:
        import agent_talk
        agent_talk.cancel(job)
    except Exception:  # noqa: BLE001
        pass
    return {"stopped": agent.stop(job)}


def m_unqueue(p):
    import agent
    t = float(p.get("t") or 0)
    with agent._lock:
        for i, q in enumerate(agent.PENDING):
            if t and abs(float(q.get("t") or 0) - t) < 0.001:
                agent.PENDING.pop(i)
                return {"ok": True}
    return {"ok": False}


# что нужно, чтобы движок работал: ключ в agent.settings()
READY = {"claude_sub": "sub_ready", "chatgpt_sub": "chatgpt_ready", "deepseek": "deepseek_ready",
         "gemini": "gemini_ready"}


def m_settings(p):
    import agent
    import agent_schemes as sch
    import remote_link
    api = remote_link.S["api"] or {}
    config, brain = api.get("config") or {}, api.get("brain")

    def ready(spec) -> bool:
        key = READY.get(str(spec).partition(":")[0])
        return bool(agent.settings(config, brain).get(key)) if key else True

    if p.get("scheme") and not sch.set_scheme(str(p["scheme"])):
        raise ValueError("такой схемы нет")
    if p.get("engine") or p.get("model"):
        eng = str(p.get("engine") or "") or None
        if not agent.set_settings(config, engine=eng, model=str(p.get("model") or "") or None, brain=brain):
            raise ValueError("этот агент не подключён на компьютере")
    if p.get("role"):
        name, _, role = str(p["role"]).partition(".")
        spec = str(p.get("value") or "")
        if role not in dict(sch.ROLES.get(name, [])) or spec not in sch.ENGINE_CHOICES:
            raise ValueError("такой роли или модели нет")
        if not ready(spec):
            raise ValueError("этот агент не подключён на компьютере")
        # сразу и в настройках, и в идущей схеме (следующие шаги), и в задачах из очереди
        sch.apply_settings({"roles": {name: {role: spec}}}, config, brain)

    cur, st = agent.settings(config, brain), sch.state()
    return {"scheme": st["scheme"], "engine": cur["engine"], "model": cur["model"], "models": ["auto", *cur["models"]],
            "schemes": [{"id": k, "title": v} for k, v in st["schemes"].items()],
            "engines": [{"id": e, "title": agent.ENGINE_NAMES.get(e, e), "ready": ready(e),
                         "models": e in agent.CLAUDE_ENGINES} for e in agent.ENGINES],
            "choices": [{"id": k, "title": v, "ready": ready(k)} for k, v in st["engines"].items()],
            "roles": [{"scheme": k, "id": r, "title": t, "value": st["roles"][k][r]}
                      for k, rr in sch.ROLES.items() for r, t in rr],
            "busy": bool(agent.busy())}


# ---- треды агента (23.12.2026): список, один тред, сообщение в тред, файл треда
def _cfg_brain():
    import remote_link
    api = remote_link.S["api"] or {}
    return dict(api.get("config") or {}), api.get("brain")


def m_threads(p):
    """→ {"threads": [{id, title, state, updated, unread, files, last, ask}]}; state: running, queued, done, error, stopped,
    interrupted; ask — агент ждёт ответа."""
    import agent
    import agent_talk
    import agent_threads
    agent._sync_threads()
    asks = {q.get("thread") for q in agent_talk.all_pending()}
    return {"threads": [{**t, "ask": t["id"] in asks} for t in agent_threads.listing(int(p.get("limit") or 30))]}


def m_thread(p):
    """{id} → тред: msgs (who: user, agent, question, file, note), files (n, name, size), job, question."""
    import agent
    import agent_talk
    import agent_threads
    t = agent_threads.get(p.get("id"))
    if not t:
        raise ValueError("такого треда нет")
    if t.get("unread"):
        agent_threads.update(t["id"], unread=False)
    job = next((j for j in agent.roots() if j.get("thread") == t["id"]), None)
    return {"id": t["id"], "title": t["title"], "state": t["state"], "updated": t["updated"],
            "msgs": [{k: v for k, v in {**m, "text": m["text"][:6000]}.items() if k != "task"}
                     for m in [m for m in t["msgs"] if not m.get("old")][-60:]],
            "files": [{k: f.get(k) for k in ("n", "name", "size", "t")} for f in t["files"]],
            "job": _job(agent, agent._job_view(job)) if job else None, "hears": bool(job and agent.takes_messages(job)),
            "question": next((q for q in agent_talk.all_pending() if q.get("thread") == t["id"]), None)}


def m_thread_reply(p):
    """{id, text} → {"status": running | delivered | queued | answered}."""
    import agent
    config, brain = _cfg_brain()
    r = agent.reply(int(p.get("id") or 0), str(p.get("text") or ""), brain, config)
    return {"status": r.get("status"), "why": r.get("why", "")}


def m_thread_retry(p):
    """{id, n, text, engine} → исправить своё сообщение n и запустить задачу заново с этого места (29.12.2026).
    engine — «движок» или «движок:модель», пусто — как сейчас. Прежняя попытка остаётся в треде на компьютере."""
    import agent
    config, brain = _cfg_brain()
    r = agent.retry(int(p.get("id") or 0), int(p.get("n") or 0), str(p.get("text") or ""), brain, config,
                    str(p.get("engine") or ""))
    return {"status": r.get("status"), "why": r.get("why", "")}


def m_thread_file(p):
    """{id, n, offset, size} → кусок файла {name, data: base64, eof, size}: посредник пропускает только небольшие
    сообщения. Без offset — файл целиком, до 15 МБ."""
    import base64
    import agent_threads
    f = agent_threads.file_path(p.get("id"), p.get("n") or 0)
    if not f:
        raise ValueError("файла уже нет на компьютере")
    total = f.stat().st_size
    if "offset" in p:
        off, size = max(0, int(p["offset"])), min(int(p.get("size") or 400_000), 900_000)
        with open(f, "rb") as fh:
            fh.seek(off)
            data = fh.read(size)
        return {"name": f.name, "data": base64.b64encode(data).decode(), "eof": off + len(data) >= total, "size": total}
    if total > 15 * 1024 * 1024:
        raise ValueError("файл больше 15 МБ — откройте его на компьютере")
    return {"name": f.name, "data": base64.b64encode(f.read_bytes()).decode()}


METHODS = {"agent_threads": m_threads, "agent_thread": m_thread, "agent_thread_reply": m_thread_reply,
           "agent_thread_retry": m_thread_retry,
           "agent_thread_file": m_thread_file, "agent_live": m_live, "agent_answer": m_answer, "agent_halt": m_halt, "agent_unqueue": m_unqueue,
           "agent_settings": m_settings}


def start(_ctx):
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
        print("[телефон] работа агента в приложении — готово")
    except Exception as e:  # noqa: BLE001
        print(f"[телефон] работа агента: {e}")


def run(_arg: str, _ctx: dict):
    return "Работа агента видна в приложении на телефоне, над чатом."
