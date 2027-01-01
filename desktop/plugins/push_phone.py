"""Push-уведомления на телефон (11.12.2026).

1) Ответ Джарвиса приходит на телефон уведомлением, если приложение закрыли, не дождавшись ответа.
   Как понимаем, что закрыли: телефон перестал забирать куски ответа (ask_parts) — значит, его нет на экране.
2) Умение для «мозга»: прислать уведомление на телефон — [[push: текст]]. Можно с важностью:
   [[push: срочно | Клиника: не отвечает 1С]], [[push: к сведению | Бэкап готов]].

Сами уведомления уходят через посредника (remote_link.notify → relay → Firebase). Если Firebase не настроен,
уведомление всё равно попадает в список «Уведомления» во вкладке «Ещё».
Файл-умение: server.py и remote_link.py не правятся — команды ask_live/ask_parts оборачиваются при запуске.
"""
from __future__ import annotations

import re
import threading
import time

NAME = "push"
DESCRIPTION = ("push-уведомление в приложение Джарвиса на телефоне пользователя. Используй ВСЕГДА, когда просят "
               "«пуш», «push», «уведомление на телефон», «пришли/отправь на телефон», «напомни на телефоне» "
               "(а не Телеграм — Телеграм только если прямо сказали «в Телеграм»). Аргумент — текст уведомления; "
               "можно начать с важности: «срочно |», «важно |» или «к сведению |». Если текст не назван — "
               "не переспрашивай, пришли короткое «Проверка связи».")
EXAMPLE = "[[push: важно | Пациентка Иванова перенесла приём на 15:00]]"

GRACE = 20          # секунд после готового ответа: если телефон так и не забрал его — шлём push
_SEEN: dict[str, float] = {}         # sid → когда телефон последний раз забирал куски
_GOT: set[str] = set()               # sid, по которым телефон получил весь ответ
_BUSY: dict[str, int] = {}           # sid → сколько запросов ask_parts сейчас ждут ответа
_LOCK = threading.Lock()

LEVELS = {"срочно": ("urgent", "Джарвис · срочно"), "важно": ("important", "Джарвис · важно"),
          "к сведению": ("info", "Джарвис"), "": ("say", "Джарвис")}


def _rl():
    import remote_link
    return remote_link


def _plain(text: str) -> str:
    text = re.sub(r"\[\[[^\]]*\]\]", "", text or "")
    text = re.sub(r"[*_`#>]+", "", text)
    return " ".join(text.split())


def send(text: str, level: str = "", title: str = "") -> bool:
    """Отправить уведомление на телефон. level: срочно / важно / к сведению / ''."""
    kind, default_title = LEVELS.get(level.strip().lower(), LEVELS[""])
    text = _plain(text)
    if not text:
        return False
    rl = _rl()
    if not rl.S.get("online"):
        return False
    rl.notify(text[:1500], title=title or default_title, kind=kind)
    return True


def _watch(sid: str):
    """Ждём, пока ответ готов; если телефон его не забрал — присылаем уведомлением."""
    rl = _rl()
    end = time.time() + 1800
    while time.time() < end:
        time.sleep(3)
        t = rl.S["api"]["talks"].get(sid)
        if t is None:
            break
        with _LOCK:
            if sid in _GOT:
                break
            seen = 0 if _BUSY.get(sid) else _SEEN.get(sid, 0)
            busy = bool(_BUSY.get(sid))
        if not t.done or busy:
            continue
        if time.time() - seen < GRACE:
            continue
        r = dict(t.result or {})
        text = _plain(str(r.get("reply") or ""))
        if text:
            if len(text) > 400:
                text = text[:397].rstrip() + "…"
            rl.notify(text, title="Джарвис ответил", kind="reply")
            print(f"[телефон] приложение закрыто — ответ отправлен push-уведомлением ({sid})")
        break
    with _LOCK:
        _SEEN.pop(sid, None)
        _GOT.discard(sid)
        _BUSY.pop(sid, None)


def _wrap(rl):
    ask_live, ask_parts = rl.METHODS.get("ask_live"), rl.METHODS.get("ask_parts")
    if not ask_live or not ask_parts or getattr(ask_live, "_push", False):
        return False

    def m_ask_live(p):
        out = ask_live(p)
        sid = str((out or {}).get("sid") or "")
        if sid:
            with _LOCK:
                _SEEN[sid] = time.time()
            threading.Thread(target=_watch, args=(sid,), daemon=True, name="push_reply").start()
        return out

    def m_ask_parts(p):
        sid = str(p.get("sid") or "")
        with _LOCK:
            _SEEN[sid] = time.time()
            _BUSY[sid] = _BUSY.get(sid, 0) + 1
        try:
            out = ask_parts(p)
        finally:
            with _LOCK:
                _SEEN[sid] = time.time()
                _BUSY[sid] = max(0, _BUSY.get(sid, 1) - 1)
        if isinstance(out, dict) and out.get("done"):
            with _LOCK:
                _GOT.add(sid)
        return out

    m_ask_live._push = True
    rl.METHODS.update(ask_live=m_ask_live, ask_parts=m_ask_parts)
    return True


# «Отправь пуш на телефон: текст» — сразу, без мозга (DeepSeek упорно выбирал Телеграм, 11.12)
_FAST_RE = re.compile(
    r"^\s*(?:джарвис[\s,]+)?(?:пожалуйста[\s,]+)?(?:отправь|пришли|скинь|кинь|сделай|дай|отправить|прислать)\s+(?:мне\s+)?"
    r"(?:(?:тестов\w*|пробн\w*)\s+)?(?:пуш\w*|push\w*|уведомлени\w*)"
    r"(?:\s+(?:на|в)\s+(?:мой\s+)?(?:телефон|смартфон|мобильн\w*|приложени\w*))?"
    r"(?P<rest>.*)$", re.I | re.S)


def _fast_text(text: str) -> tuple[str, str] | None:
    """(важность, текст) или None, если это не просьба прислать push."""
    t = (text or "").strip()
    if re.search(r"телеграм|telegram|ватсап|whatsapp|смс|sms", t, re.I):
        return None
    m = _FAST_RE.match(t)
    if not m:
        return None
    rest = m.group("rest").strip()
    rest = re.sub(r"^(?:[:,—–-]\s*|с\s+текстом\s+|с\s+надписью\s+|что\s+|напиши\s+|текст\s+)", "", rest, flags=re.I).strip()
    rest = rest.strip("«»\"' .")
    level = ""
    lm = re.match(r"^(срочно|важно|к сведению)\b[\s:|,—-]*(.*)$", rest, re.I | re.S)
    if lm:
        level, rest = lm.group(1).lower(), lm.group(2).strip()
    return level, rest or "Проверка связи"


def _install_fast():
    import sys
    srv = next((m for m in (sys.modules.get("__main__"), sys.modules.get("server"))
                if m is not None and hasattr(m, "try_fast") and hasattr(m, "handle_text")), None)
    orig = getattr(srv, "try_fast", None)
    if orig is None or getattr(orig, "_push", False):
        return False

    def try_fast(text, run, title="сэр", *a, **kw):
        got = _fast_text(text)
        if got:
            level, body = got
            if send(body, level):
                return f"Отправил на телефон: «{body}»."
            return "Телефон сейчас не на связи с Джарвисом — уведомление не ушло."
        return orig(text, run, title, *a, **kw)

    try_fast._push = True
    srv.try_fast = try_fast
    return True


def m_push_send(p):
    return {"ok": send(str(p.get("text") or ""), str(p.get("level") or ""), str(p.get("title") or ""))}


def start(_ctx):
    try:
        rl = _rl()
        ok = _wrap(rl)
        rl.METHODS["push_send"] = m_push_send
        try:
            fast = _install_fast()
        except Exception as e:  # noqa: BLE001
            print(f"[телефон] push: мгновенная команда не подключилась: {e}")
            fast = False
        print("[телефон] push: ответы при закрытом приложении" + (" — готово" if ok else " — нет ask_live, пропускаю")
              + ("; «отправь пуш на телефон» — мгновенно" if fast else ""))
    except Exception as e:  # noqa: BLE001
        print(f"[телефон] push: {e}")


def run(arg: str, ctx: dict):
    level, _, text = (arg or "").partition("|")
    if not text:
        level, text = "", arg or ""
    lv = level.strip().lower()
    if lv not in LEVELS:
        level, text = "", arg or ""
    if not text.strip():
        return "Что прислать на телефон?"
    if send(text, level):
        return "Отправил на телефон."
    return "Телефон сейчас не на связи с Джарвисом — уведомление не ушло."
