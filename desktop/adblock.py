"""Блокировка рекламы во встроенном браузере Джарвиса (10.12.2026).

Как работает (без расширений и без перехвата запросов в Python — это бы замедлило страницы и выключило кэш):
  • сеть — CDP Network.setBlockedURLs на каждой вкладке: Edge сам отбрасывает запросы к рекламным доменам;
  • вид — маленький CSS, который прячет типовые рекламные блоки (Google, Яндекс РСЯ, Adfox, MGID и т.п.);
  • всплывающие окна без клика — блокирует сам Edge (в browser_core снимается Playwright-флаг --disable-popup-blocking).

Список доменов: встроенный (RU + крупные сети) + список Peter Lowe (pgl.yoyo.org), обновляется раз в неделю в
data/adblock_hosts.txt. Свои домены — data/adblock_extra.txt (по одному в строке). Сайты-исключения — browser.json →
adblock_allow (на них реклама не режется). Включено/выключено — browser.json → adblock (по умолчанию включено).
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "adblock_hosts.txt"
EXTRA = ROOT / "data" / "adblock_extra.txt"
LIST_URL = "https://pgl.yoyo.org/adservers/serverlist.php?hostformat=nohtml&showintro=0&mimetype=plaintext"
REFRESH_DAYS = 7
MAX_DOMAINS = 6000          # больше — Edge дольше сверяет каждый запрос

BUILTIN = """
doubleclick.net googlesyndication.com googleadservices.com adservice.google.com adservice.google.ru
googletagservices.com pagead2.googlesyndication.com imasdk.googleapis.com
an.yandex.ru yabs.yandex.ru awaps.yandex.net adfox.ru adfox.yandex.ru yandexadexchange.net
ad.mail.ru top-fwz1.mail.ru target.my.com ad.adriver.ru adriver.ru
criteo.com criteo.net adnxs.com rubiconproject.com pubmatic.com openx.net casalemedia.com
taboola.com outbrain.com mgid.com marketgid.com lentainform.com tsyndicate.com
betweendigital.com buzzoola.com adhigh.net relap.io smi2.ru smi2.net 24smi.org
getintent.com hybrid.ai adlook.me moevideo.net adwile.com propellerads.com popads.net popcash.net
onclickads.net adsterra.com exoclick.com juicyads.com trafficjunky.net realsrv.com
amazon-adsystem.com media.net advertising.com yieldmo.com smartadserver.com sharethrough.com
teads.tv 33across.com adform.net serving-sys.com zedo.com
""".split()

# прячем только явные рекламные контейнеры, чтобы не ломать вёрстку сайтов
CSS = (
    "ins.adsbygoogle,.adsbygoogle,[id^='google_ads_iframe'],div[id^='div-gpt-ad'],[data-ad-slot],"
    "[id^='yandex_rtb'],[id^='adfox_'],div[id^='ya_partner'],.ya-partner,"
    "iframe[src*='doubleclick.net'],iframe[src*='googlesyndication'],iframe[src*='an.yandex.ru'],"
    "iframe[src*='adfox'],.mgbox,div[id^='MarketGid'],div[id^='lentainform'],.taboola,div[id^='taboola-'],"
    ".OUTBRAIN,.trc_related_container"
    "{display:none!important}"
)
CSS_JS = (
    "(() => { const css = %r; const add = () => { if (document.getElementById('__jv_ab')) return;"
    " const s = document.createElement('style'); s.id = '__jv_ab'; s.textContent = css;"
    " (document.head || document.documentElement).appendChild(s); };"
    " if (document.documentElement) add(); document.addEventListener('DOMContentLoaded', add); })();"
) % CSS

_DOM = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}$")
_lock = threading.Lock()
_domains: list[str] | None = None
_patterns: list[str] | None = None
blocked = 0                 # сколько вкладок/загрузок прошло с блокировкой — для «статуса»


def _parse(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip().lower()
        if not line or line.startswith("!"):
            continue
        parts = line.split()
        d = parts[-1] if parts[0] in ("0.0.0.0", "127.0.0.1", "::") and len(parts) > 1 else parts[0]
        d = d.removeprefix("||").removesuffix("^").strip(".")
        if _DOM.match(d) and d not in ("localhost", "0.0.0.0"):
            out.append(d)
    return out


def _download() -> bool:
    try:
        import urllib.request
        req = urllib.request.Request(LIST_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read().decode("utf-8", "ignore")
        if len(_parse(text)) < 500:
            return False
        CACHE.write_text(text, encoding="utf-8")
        print(f"[реклама] список обновлён: {len(_parse(text))} доменов")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[реклама] не скачал список ({e}) — работаю со встроенным")
        return False


def refresh_async():
    """Раз в неделю — свежий список, в фоне (браузер не ждёт)."""
    try:
        fresh = CACHE.exists() and time.time() - CACHE.stat().st_mtime < REFRESH_DAYS * 86400
    except OSError:
        fresh = False
    if fresh:
        return

    def job():
        if _download():
            reset()
    threading.Thread(target=job, daemon=True, name="adblock-list").start()


def reset():
    global _domains, _patterns
    with _lock:
        _domains = _patterns = None


def domains() -> list[str]:
    global _domains
    with _lock:
        if _domains is None:
            seen, out = set(), []
            src = list(BUILTIN)
            for f in (EXTRA, CACHE):
                try:
                    src += _parse(f.read_text(encoding="utf-8"))
                except OSError:
                    pass
            for d in src:
                if d not in seen:
                    seen.add(d)
                    out.append(d)
            _domains = out[:MAX_DOMAINS]
        return _domains


def patterns() -> list[str]:
    """Шаблоны для Network.setBlockedURLs: сам домен и все поддомены."""
    global _patterns
    ds = domains()
    with _lock:
        if _patterns is None:
            _patterns = [p for d in ds for p in (f"*://{d}/*", f"*://*.{d}/*")]
        return _patterns


def host_allowed(url: str, allow: list) -> bool:
    """Сайт в исключениях (browser.json → adblock_allow) — рекламу на нём не режем."""
    try:
        h = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    for a in allow or []:
        a = str(a).lower().strip().removeprefix("www.")
        if a and (h == a or h.endswith("." + a)):
            return True
    return False


async def apply(session, on: bool, state: dict):
    """Включить/выключить блокировку на одной вкладке (state — что уже сделано в этой CDP-сессии)."""
    global blocked
    if on == state.get("on"):
        return
    pats = patterns() if on else []
    if not state.get("net"):
        await session.send("Network.enable", {"maxTotalBufferSize": 0, "maxResourceBufferSize": 0})
        state["net"] = True
    try:
        await session.send("Network.setBlockedURLs", {"urls": pats})
    except Exception:  # noqa: BLE001  — новые версии Edge: только urlPatterns
        await session.send("Network.setBlockedURLs",
                           {"urlPatterns": [{"urlPattern": p, "block": True} for p in pats]})
    if on and not state.get("css"):
        if not state.get("page"):
            await session.send("Page.enable")          # без него скрипт для новых страниц не срабатывает
            state["page"] = True
        r = await session.send("Page.addScriptToEvaluateOnNewDocument", {"source": CSS_JS})
        state["css"] = r.get("identifier")
        try:
            await session.send("Runtime.evaluate", {"expression": CSS_JS})
        except Exception:  # noqa: BLE001
            pass
    elif not on and state.get("css"):
        try:
            await session.send("Page.removeScriptToEvaluateOnNewDocument", {"identifier": state["css"]})
            await session.send("Runtime.evaluate",
                               {"expression": "document.getElementById('__jv_ab')?.remove()"})
        except Exception:  # noqa: BLE001
            pass
        state["css"] = None
    state["on"] = on
    if on:
        blocked += 1
