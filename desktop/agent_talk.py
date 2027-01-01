"""Агент разговаривает с пользователем по ходу работы (19.12.2026, просьба пользователь: «пусть пишет мне, как Claude в тредах»).

• tell(text)  — короткое сообщение агента в текущий чат («[Агент] …»): план, что делает и зачем, что мешает.
• ask(question, options, recommended, minutes) — вопрос с вариантами. Сообщение в чат + голосом/на телефон,
  ждём ответа пользователя (любая его следующая реплика в окне, голосом или с телефона), до minutes минут.
• answer(text) — вызывает handle_text: если агент ждёт ответа, реплика уходит ему, а не мозгу.
• cancel()   — «агент, стоп» или агент закончил: отпустить ожидание.

Агент вызывает это через MCP-сервер tools/team_mcp.py (user_message, user_question) → /api/agent/tell, /api/agent/ask.
Откат: data\\self_backups\\20261219-agent-talk\\ (старые agent.py, team_mcp.py, chat.py, team_settings.py, agent_rules.md);
этот файл можно просто удалить вместе с вызовами agent_talk в chat.py и team_settings.py.
"""
from __future__ import annotations

import re
import threading
import time

HOOKS: dict = {}            # server_parts/chat.py: post(text) — в чат, say(text) — вслух и на телефон
_lock = threading.Lock()
_pending: dict[str, dict] = {}      # номер задачи → вопрос; задач может идти несколько (23.12.2026)
_last_tell = 0.0
TELL_GAP = 8                # не чаще раза в 8 с — иначе склеиваем
MAX_TELL = 700

_NUM_WORDS = {"перв": 1, "втор": 2, "трет": 3, "четв": 4, "пят": 5}


_chats: dict[int, dict] = {}        # тред → чат, в котором дали задачу (01.01.2027)


def remember(thread: int):
    """Задачу дали в открытом сейчас чате: сообщения и итог агента пойдут в него, даже если чат сменят."""
    fn = HOOKS.get("mark")
    if fn and thread:
        _chats.pop(thread, None)
        _chats[thread] = fn()
        while len(_chats) > 200:
            _chats.pop(next(iter(_chats)))


def chat_of(thread) -> dict | None:
    return _chats.get(thread or 0)


def _post(text: str, chat: dict | None = None):
    fn = HOOKS.get("post")
    if fn:
        try:
            fn(text, chat)
        except Exception as e:  # noqa: BLE001
            print(f"[агент→вам] не записалось в чат: {e}")
    print(f"[агент→вам] {text}")


def _say(text: str, chat: dict | None = None):
    fn = HOOKS.get("say")
    if fn:
        try:
            fn(text, chat)
        except Exception:  # noqa: BLE001
            pass


def _job(job: str) -> dict:
    """Главная задача, от имени которой говорит агент: номер, тред, имя."""
    try:
        import agent
        j = agent.root_of(job)
        if j:
            return {"job": j["id"], "thread": j.get("thread") or 0, "title": agent.job_title(j) if j.get("thread") else "",
                    "source": j.get("source", ""), "quiet": bool(j.get("quiet"))}
    except Exception as e:  # noqa: BLE001
        print(f"[агент→вам] {e}")
    return {"job": job or "", "thread": 0, "title": "", "source": "", "quiet": False}


def _thread(info: dict, who: str, text: str, **extra):
    if info["thread"]:
        try:
            import agent_threads
            agent_threads.add(info["thread"], who, text, **extra)
        except Exception as e:  # noqa: BLE001
            print(f"[треды] {e}")


def _head(info: dict) -> str:
    """«[Агент] » — по этой метке сообщения агента узнают окно и мозг; «тред N» окно делает ссылкой (threads_v1.js)."""
    return "[Агент] " + (f"«{info['title']}» (тред {info['thread']}): " if info["title"] else "")


def tell(text: str, job: str = "", thread_msg: bool = True) -> str:
    global _last_tell
    text = re.sub(r"\s+\n", "\n", str(text or "")).strip()[:MAX_TELL]
    if not text:
        return "Пустое сообщение — ничего не отправил."
    wait = TELL_GAP - (time.time() - _last_tell)
    if wait > 0:
        time.sleep(min(wait, TELL_GAP))
    _last_tell = time.time()
    info = _job(job)
    if thread_msg:
        _thread(info, "agent", text)
    if info["source"] != "тред" and not info["quiet"]:      # разговор идёт в треде — основной чат не засоряем
        _post(_head(info) + text, chat_of(info["thread"]))
    return "Сообщение показано пользователю."


def pending(job: str | None = None) -> dict | None:
    """Вопрос, который ждёт ответа: этой задачи или, без номера, последний заданный."""
    with _lock:
        if job is not None:
            return _pending.get(job)
        return max(_pending.values(), key=lambda p: p["t"], default=None)


def all_pending() -> list[dict]:
    """Все вопросы без ответа, от старых к новым (для окна)."""
    with _lock:
        ps = sorted(_pending.values(), key=lambda p: p["t"])
        return [{k: p.get(k) for k in ("question", "options", "rec", "job", "thread", "t")} for p in ps]


def _match(text: str, options: list[str]) -> int:
    """Номер выбранного варианта (с 1) или 0, если ответ свободный."""
    t = text.lower().strip()
    m = re.match(r"^\s*(?:вариант\s*)?(\d)\b", t)
    if m and 1 <= int(m.group(1)) <= len(options):
        return int(m.group(1))
    for stem, n in _NUM_WORDS.items():
        if re.search(rf"\b{stem}\w*\b", t) and n <= len(options):
            return n
    for i, o in enumerate(options, 1):          # ответили словами из самого варианта
        key = re.sub(r"[^\w ]+", "", o.lower()).split()
        key = [w for w in key if len(w) > 4][:3]
        if key and all(w[:6] in t for w in key[:2]):
            return i
    return 0


def ask(question: str, options: list[str] | None = None, recommended: int = 1, minutes: float = 10,
        job: str = "", soft: bool = False, say: str = "") -> dict:
    """soft — вопрос не срочный (план): посторонние реплики в общем чате ответом не считаем. say — что сказать вслух."""
    info = _job(job)
    options = [str(o).strip()[:200] for o in (options or []) if str(o).strip()][:4]
    question = str(question or "").strip()[:2000 if soft else 600]
    minutes = max(1.0, min(float(minutes or 10), 20.0))
    rec = int(recommended or 0) if options else 0
    if rec < 1 or rec > len(options):
        rec = 1 if options else 0
    lines = [f"{_head(info)}❓ {question}"]
    for i, o in enumerate(options, 1):
        lines.append(f"{i}) {o}" + ("  ← советую" if i == rec else ""))
    lines.append("Ответьте номером или своими словами" if options else "Ответьте своими словами")
    ev = threading.Event()
    with _lock:
        old = _pending.get(info["job"])
        if old:                                 # прошлый вопрос этой же задачи висит — закрываем его
            old["event"].set()
        p = _pending[info["job"]] = {"question": question, "options": options, "rec": rec, "event": ev, "answer": None,
                                     "t": time.time(), "job": info["job"], "thread": info["thread"], "soft": soft}
    _thread(info, "question", question, options=options, rec=rec)
    if not info["quiet"]:
        _post("\n".join(lines), chat_of(info["thread"]))
    short = question if len(question) < 220 else question[:200] + "…"
    if not info["quiet"]:
        _say(say or f"Агент спрашивает: {short}" + (f" Варианты в чате, советую {rec}-й." if options else ""), chat_of(info["thread"]))
    ev.wait(minutes * 60)
    with _lock:
        if _pending.get(info["job"]) is p:
            _pending.pop(info["job"], None)
    ans = p.get("answer")
    if ans is None:
        if p.get("cancelled"):
            return {"answered": False, "text": "Задачу остановили — заканчивай работу и пиши короткий отчёт."}
        hint = (f"Пользователь не ответил за {int(minutes)} мин. Делай рекомендованный вариант {rec}, ТОЛЬКО если он "
                "не требует установки программ, покупок, удаления или отправки чего-либо от имени пользователя; иначе "
                "выбери безопасный вариант без этого и в отчёте напомни, что вопрос остался открытым.")
        return {"answered": False, "text": hint}
    n = _match(ans, options) if options else 0
    txt = f"Пользователь ответил: «{ans}»."
    if n:
        txt += f" Это вариант {n}: {options[n - 1]}."
    return {"answered": True, "choice": n, "text": txt, "said": ans}


def grabs(text: str) -> bool:
    """Эта реплика из общего чата — ответ агенту? На срочный вопрос отвечает любая, на план — только похожая на ответ."""
    p = pending()
    if not p:
        return False
    if not p.get("soft"):
        return True
    import agent_quality
    return agent_quality.about_plan(text)


def answer(text: str, job: str | None = None) -> bool:
    """Реплика пользователя — ответ на вопрос агента? Тогда отдаём её агенту и возвращаем True.
    Без номера задачи — ответ на последний заданный вопрос."""
    text = str(text or "").strip()[:1000]
    with _lock:
        ps = [p for k, p in _pending.items() if p.get("answer") is None and (job is None or k == job)]
        if not ps:
            return False
        p = max(ps, key=lambda x: x["t"])
        p["answer"] = text
        _pending.pop(p["job"], None)            # отвечен — следующий ответ пойдёт другому вопросу
    shown = p["options"][int(text) - 1] if text.isdigit() and 1 <= int(text) <= len(p["options"]) else text
    _thread(p, "user", shown)                   # до event.set(): агент ответит уже после этой строки
    p["event"].set()
    return True


def cancel(job: str | None = None):
    """Отпустить ожидание: одной задачи или, без номера, всех."""
    with _lock:
        for k in [k for k in _pending if job is None or k == job]:
            p = _pending.pop(k)
            p["cancelled"] = True
            p["event"].set()
