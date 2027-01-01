"""«Перескажи видео / статью»: ссылка → суть, для видео с отметками времени (31.12.2026). Вся работа — в retell.py.

Голую ссылку и «перескажи + ссылка» server_parts/chat.py отдаёт сюда сразу, без мозга; остальное (вопросы, «что открыто») — через тег.
Готово за WAIT секунд — ответ сразу; дольше (видео без субтитров) — Джарвис пришлёт пересказ в тот же чат сам.
Проверка без окна: положить data/retell.request — JSON {"urls": [...], "ask": "вопрос"} → data/retell_result.json.
"""
from __future__ import annotations

import importlib
import json
import sys
import threading
import time
from pathlib import Path

NAME = "retell"
DESCRIPTION = (
    "пересказать видео (YouTube, Rutube, VK Видео) или статью, PDF по ссылке: суть, главное, для видео с отметками времени; пересказ сам "
    "появится на экране. Аргумент: ссылка — пересказать; here — пересказать то, что открыто во встроенном браузере («перескажи это "
    "видео», «о чём эта статья»); ask | ссылка или пусто | вопрос — ответить на вопрос по видео или статье (пусто — по той, что "
    "пересказывали последней: «а что он говорил про…», «на какой минуте…»). Ничего не пересказывай сам: только короткая фраза и тег."
)
EXAMPLE = "[[retell: https://youtu.be/dQw4w9WgXcQ]]"

ROOT = Path(__file__).resolve().parent.parent
REQUEST = ROOT / "data" / "retell.request"
RESULT = ROOT / "data" / "retell_result.json"
WAIT = 75
_SEEN = {"mtime": 0.0}


def _core():
    """retell.py; поправили файл — берём новый без перезапуска Джарвиса."""
    import retell
    m = Path(retell.__file__).stat().st_mtime
    if _SEEN["mtime"] and m != _SEEN["mtime"]:
        retell = importlib.reload(retell)
    _SEEN["mtime"] = m
    return retell


def _here(rt) -> tuple[str, dict | None]:
    """Адрес открытой во встроенном браузере страницы и её текст (для видео текст не нужен)."""
    import browser_core as bc
    br = bc.BR
    url = br.page.url if getattr(br, "page", None) else ""
    if not url.startswith("http"):
        raise rt.Fail("во встроенном браузере ничего не открыто. Пришлите ссылку")
    if rt.is_video(url):
        return url, None
    rt.check_url(url)
    title, text = br.call(_page_text(br.page), 30)
    if len(text) < 150:
        raise rt.Fail("на открытой странице почти нет текста")
    return url, {"title": title, "text": text[:900_000]}


async def _page_text(p):
    return await p.evaluate("""() => { const b = [...document.querySelectorAll('article, main, [role=main]')]
        .map(e => e.innerText || '').sort((a, b) => b.length - a.length)[0] || '';
        const all = document.body ? document.body.innerText : ''; return [document.title, b.length > 600 ? b : all]; }""")


def run(arg: str, ctx: dict):
    rt = _core()
    core, brain = ctx["core"], ctx.get("brain")
    conv = core.conversations
    title = ctx["config"].get("user_title", "сэр").capitalize()

    def status(t):
        core.events.push({"type": "status", "text": t})
    arg = (arg or "").strip()
    if arg.lower().startswith("ask"):
        p = [x.strip() for x in arg.split("|", 2)]
        if len(p) < 3 or not p[2]:
            return "Не понял вопрос."
        try:
            url = rt.find_url(p[1])
            d = rt.load(url) or (rt.retell(url, brain, status, keep=not conv.private) if url else None)
            if not d:
                return "Я пока ничего не пересказывал. Пришлите ссылку."
            status("Ищу ответ…")
            short, full = rt.ask(d, p[2], brain)
        except rt.Fail as e:
            return f"{title}, не вышло: {e}."
        if full:
            ctx["screen"](full)
        return short
    page = None
    try:
        url = rt.find_url(arg)
        if not url:
            url, page = _here(rt)
        rt.check_url(url)
    except rt.Fail as e:
        return f"{title}, не вышло: {e}."
    video = rt.is_video(url)
    status("Смотрю видео…" if video else "Читаю статью…")
    origin, private = conv.mark(), conv.private
    box: dict = {"late": False}
    lock, ready = threading.Lock(), threading.Event()

    def work():
        try:
            box["d"] = rt.retell(url, brain, status, keep=not private, page=page)
        except rt.Fail as e:
            box["err"] = f"{title}, не вышло пересказать: {e}."
        except Exception as e:  # noqa: BLE001
            print(f"[пересказ] {url}: {type(e).__name__}: {e}")
            box["err"] = f"{title}, пересказать не вышло: внутренняя ошибка, подробности в журнале."
        with lock:
            ready.set()
            late = box["late"]
        if late:                                      # ответ уже отдан — присылаем сами, в тот же чат
            d = box.get("d")
            conv.add("assistant", f"{d['gist']}\n\n{d['md']}" if d else box["err"], origin=origin)
            core.events.say(f"{title}, пересказ готов. {d['gist']}" if d else box["err"])
            if d and brain is not None:
                brain.note(note(d))
    threading.Thread(target=work, daemon=True, name="retell").start()
    ready.wait(WAIT)
    with lock:
        if not ready.is_set():
            box["late"] = True
            return ("Видео без готовых субтитров или очень длинное, это займёт несколько минут. " if video else "Страница открывается долго. ") + \
                "Пришлю пересказ сюда, как только будет готов."
    if "err" in box:
        return box["err"]
    d = box["d"]
    ctx["screen"](d["md"])
    if brain is not None:
        brain.note(note(d))
    return d["gist"]


def note(d: dict) -> str:
    return (f"пересказал {'видео' if d['kind'] == 'video' else 'статью'} «{d['title'][:120]}»; полный текст сохранён: на вопросы о подробностях "
            "отвечай через [[retell: ask | | вопрос]]")


def _request_loop(ctx):
    while True:
        time.sleep(3)
        if not REQUEST.exists():
            continue
        try:
            q = json.loads(REQUEST.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            q = {"urls": [], "error": str(e)}
        REQUEST.unlink(missing_ok=True)
        out = []
        for url in q.get("urls") or []:
            t0, r = time.time(), {"url": url}
            try:
                rt = _core()
                d = rt.retell(url, ctx.get("brain"), keep=False)
                r.update({k: d.get(k) for k in ("kind", "title", "author", "sec", "how", "site", "gist", "md")}, chars=len(rt.full_text(d)),
                         head=rt.full_text(d)[:600])
                if q.get("ask"):
                    r["answer"] = rt.ask(d, q["ask"], ctx.get("brain"))
            except Exception as e:  # noqa: BLE001
                r["error"] = f"{type(e).__name__}: {e}"
            r["took"] = round(time.time() - t0, 1)
            out.append(r)
            RESULT.write_text(json.dumps({"done": len(out) == len(q["urls"]), "items": out}, ensure_ascii=False, indent=1), encoding="utf-8")


def start(ctx: dict):
    sys.path.insert(0, str(ROOT)) if str(ROOT) not in sys.path else None
    threading.Thread(target=_request_loop, args=(ctx,), daemon=True, name="retell-request").start()
