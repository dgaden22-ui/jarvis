"""Песня на YouTube с первой команды (31.12): найти оригинал и сразу включить во встроенном браузере Джарвиса.

play(что искать) — открыть ролик и убедиться, что он пошёл; command(pause/play/next/stop) — управление голосом.
Выбор ролика — song_pick.py. Строки в журнале — «[ютуб]».
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from urllib.parse import quote

import httpx

import song_pick

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
RESULTS = "https://www.youtube.com/results?search_query="
_PAGE: dict = {"p": None, "title": ""}         # вкладка, где играет наша песня


class NotFound(LookupError):
    """На YouTube нет уверенного совпадения."""


def log(msg: str):
    print(f"[ютуб] {msg}", flush=True)


# ------------------------------------------------------------------ поиск
def _sec(s: str) -> int:
    n = 0
    for p in re.findall(r"\d+", s or ""):
        n = n * 60 + int(p)
    return n


def parse(data) -> list[dict]:
    """Ролики из ytInitialData в порядке выдачи (Shorts и реклама лежат в других блоках и не попадают)."""
    out = []

    def text(n):
        n = n or {}
        return n.get("simpleText") or "".join(r.get("text", "") for r in n.get("runs") or [])

    def walk(n):
        if isinstance(n, dict):
            v = n.get("videoRenderer")
            if isinstance(v, dict) and v.get("videoId"):
                out.append({"id": v["videoId"], "title": text(v.get("title")),
                            "channel": text(v.get("ownerText") or v.get("longBylineText")),
                            "sec": _sec(text(v.get("lengthText")))})
                return
            for x in n.values():
                walk(x)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(data)
    return out


def _initial(html: str):
    m = re.search(r"ytInitialData\s*=\s*(?=\{)", html)
    return json.JSONDecoder().raw_decode(html, m.end())[0] if m else None


def _find_http(q: str) -> list[dict]:
    r = httpx.get(RESULTS + quote(q) + "&hl=ru", headers={"User-Agent": UA, "Accept-Language": "ru"},
                  timeout=8, follow_redirects=True)
    return parse(_initial(r.text))


def _find_browser(q: str) -> list[dict]:
    """Запасной путь: выдача, открытая в самом браузере (когда прямой запрос не прошёл)."""
    br = _br()

    async def go():
        p = await _tab(br)
        p = await _goto(br, p, RESULTS + quote(q))
        return await p.evaluate("() => window.ytInitialData || null")
    return parse(br.call(go(), 60))


def find(q: str, variant_ok: bool = False) -> dict | None:
    """Ищем по запросу; не нашлось подходящего — ещё раз со словом «оригинал»: выдача YouTube от раза к разу разная."""
    seen: list[dict] = []
    for ask in (q, q if variant_ok else q + " оригинал", q + " песня"):
        items = []
        for fn in (_find_http, _find_browser):
            try:
                items = fn(ask)
            except Exception as e:  # noqa: BLE001
                log(f"{fn.__name__}: {str(e)[:150]}")
            if items:
                break
        seen += [i for i in items if i["id"] not in {x["id"] for x in seen}]
        got = song_pick.pick_video(q, items, variant_ok)
        if got:
            break
    log(f"«{q}», выдача: " + " | ".join(f"{i['title'][:50]} — {i['channel'][:20]}, {i['sec']} с" for i in seen[:15]))
    return got


# ------------------------------------------------------------------ вкладка
def _br():
    import browser_core
    return browser_core.BR


async def _new(br):
    p = await br.ctx.new_page()
    await br._hook(p)
    return p


async def _goto(br, p, url: str):
    """Открыть адрес. Первая страница после запуска Edge иногда зависает — тогда сразу пробуем в новой вкладке."""
    for n in range(3):
        try:
            await p.goto(url, wait_until="commit", timeout=8000 + n * 4000)
            try:
                await p.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:  # noqa: BLE001
                pass
            br._bump()
            return p
        except Exception as e:  # noqa: BLE001
            log(f"страница не открылась, попытка {n + 1}: {str(e).splitlines()[0][:120]}")
        if n < 2:
            old, p = p, await _new(br)
            _PAGE["p"] = p
            br.active = br.pages.index(p)
            await br._cast()
            try:
                await asyncio.wait_for(old.close(), 3)
            except Exception:  # noqa: BLE001
                pass
    raise RuntimeError("страница YouTube не загрузилась")


async def _tab(br):
    """Вкладка для песни: прежняя наша, пустая/YouTube-поиск или новая — чужую открытую страницу не затираем."""
    if not br.running:                         # Edge только запускается: пока грузятся расширения, страницы висят
        await br.ensure()
        for _ in range(16):
            if br.ext_ids:
                break
            await asyncio.sleep(0.25)
    await br.ensure()
    p = _PAGE["p"]
    if p is None or p.is_closed() or p not in br.pages or "youtube.com" not in p.url:
        cur = br.page
        if cur and re.match(r"about:blank|edge://|https?://www\.google\.[a-z.]+/?$|https://(www\.)?youtube\.com/(results.*)?$",
                            cur.url or ""):
            p = cur
        else:
            p = await _new(br)
    _PAGE["p"] = p
    if p in br.pages and br.pages.index(p) != br.active:
        br.active = br.pages.index(p)
        br._bump()
        await br._cast()
    return p


_START_JS = """(async () => {
  for (let i = 0; i < 40; i++) {
    const v = document.querySelector('#movie_player video') || document.querySelector('video');
    if (v) {
      if (v.paused) { try { await v.play(); } catch (e) {} }
      const mp = document.querySelector('#movie_player');
      if (v.muted && mp && mp.unMute) mp.unMute();
      if (!v.paused && v.currentTime > 0.3) return v.muted ? 'muted' : 'ok';
    }
    await new Promise(r => setTimeout(r, 250));
  }
  return 'no';
})()"""

_PAUSE_JS = """() => { let n = 0; document.querySelectorAll('video,audio').forEach(v => { if (!v.paused) { v.pause(); n++; } }); return n; }"""


async def _start(p) -> str:
    """Запустить ролик как по нажатию человека — иначе браузер может не дать включить звук."""
    s = await p.context.new_cdp_session(p)
    try:
        r = await s.send("Runtime.evaluate", {"expression": _START_JS, "awaitPromise": True, "returnByValue": True,
                                              "userGesture": True})
        return (r.get("result") or {}).get("value") or "no"
    finally:
        await s.detach()


async def _pause_all(br, skip=None) -> int:
    n = 0
    for p in list(br.pages):
        if p is skip:
            continue
        for f in list(p.frames)[:12]:
            try:
                n += await f.evaluate(_PAUSE_JS)
            except Exception:  # noqa: BLE001
                pass
    return n


# ------------------------------------------------------------------ снаружи
def play(query: str) -> str:
    """Найти и включить. Возвращает название ролика; NotFound — нет совпадения, RuntimeError — не заиграло."""
    q, variant_ok = song_pick.clean(query)
    url = f"https://www.youtube.com/watch?v={_id(query)}" if _id(query) else ""
    title = ""
    if not url:
        it = find(q, variant_ok)
        if not it:
            raise NotFound(q)
        url, title = f"https://www.youtube.com/watch?v={it['id']}", it["title"]
        log(f"выбрал: {title} — {it['channel']}, {it['sec']} с")
    try:                                       # окно Джарвиса открыто на втором компьютере — ролик включаем там
        import remote_access
        if remote_access.open_remote(url, only_video=False):
            return title or "ролик"
    except ImportError:
        pass
    br = _br()
    br.visible = True                          # окно Джарвиса само переходит в режим «Браузер»

    async def go():
        p = await _tab(br)
        await _pause_all(br, skip=p)
        p = await _goto(br, p, url)
        return await _start(p)
    how = br.call(go(), 90)
    _PAGE["title"] = title
    if how != "ok":
        log(f"ролик не пошёл сам ({how}): {url}")
        raise RuntimeError("страница открылась, но видео не пошло" if how == "no" else "видео идёт без звука")
    return title or "ролик"


def _id(s: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", s or "")
    return m.group(1) if m else ""


def _state() -> dict | None:
    """Наша вкладка: {"playing", "title"} или None, если песни в браузере нет."""
    p = _PAGE["p"]
    try:
        br = _br()
        if p is None or not br.running or p.is_closed() or "youtube.com/watch" not in p.url:
            return None
        return br.call(p.evaluate("""() => { const v = document.querySelector('#movie_player video');
            return v ? {playing: !v.paused && !v.ended, title: document.title.replace(/^\\(\\d+\\) /, '').replace(/ - YouTube$/, '')} : null; }"""), 5)
    except Exception:  # noqa: BLE001
        return None


def active() -> bool:
    return _state() is not None


def now() -> str:
    st = _state()
    return st["title"] if st and st["playing"] else ""


def command(cmd: str) -> bool:
    """pause (ещё раз — продолжить) | play | next | stop. False — управлять нечем."""
    st = _state()
    if not st:
        return False
    p, br = _PAGE["p"], _br()
    if cmd == "next":
        js = "() => { const b = document.querySelector('.ytp-next-button'); if (b) b.click(); return !!b; }"
        return bool(br.call(p.evaluate(js), 5))
    if cmd not in ("pause", "play", "stop"):
        return False
    if st["playing"] and cmd != "play":
        br.call(p.evaluate(_PAUSE_JS), 5)
        return True
    if cmd == "stop":
        return False
    return br.call(_start(p), 15) != "no"
