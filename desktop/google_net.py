"""Как достучаться до Google (Gemini API) из России: напрямую или через локальный прокси VPN (Hiddify и т.п.).

Gemini API в России не работает («User location is not supported»), поэтому запросы к Google идут через
прокси VPN — ТОЛЬКО они: весь компьютер через VPN пускать не нужно (Hiddify в режиме TUN ломает 1С).
Прокси ищется сам: config.json → gemini.proxy ("auto" | "" | "http://127.0.0.1:12334"), HTTPS_PROXY,
открытые порты VPN-программ на 127.0.0.1 (те же, что для Claude, brain.PROXY_PORTS). Проверка раз в 10 минут.
"""
from __future__ import annotations

import os
import time

_NET = {"proxy": "", "checked": 0.0, "ok": False, "why": ""}
TEST_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:countTokens"      # 2.5 Google отключил (404, 27.12.2026)


def _key() -> str:
    try:
        import backup_ai
        return backup_ai.find_key("gemini")
    except Exception:  # noqa: BLE001
        return os.environ.get("GEMINI_API_KEY", "")


def _keys_proxy() -> str:
    """Свой прокси для Gemini (немецкий сервер, «Подключить Gemini через Германию.bat») — keys.env → GEMINI_PROXY.
    Пароль внутри адреса, поэтому он в keys.env, а не в config.json (05.12.2026)."""
    try:
        from pathlib import Path
        for line in (Path(__file__).resolve().parent / "keys.env").read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "GEMINI_PROXY" and v.strip():
                v = v.strip().strip('"')
                if v.endswith("@127.0.0.1:18446"):          # немецкий сервер через SSH — держим соединение
                    import ssh_tunnel
                    ssh_tunnel.ensure()
                return v
    except OSError:
        pass
    return ""


def _keys_value(name: str) -> str:
    try:
        from pathlib import Path
        for line in (Path(__file__).resolve().parent / "keys.env").read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name and v.strip():
                return v.strip().strip('"')
    except OSError:
        pass
    return ""


def video_proxy() -> str:
    """Прокси для правки/продления СВОЕГО видео (16.12.2026): Google не принимает загруженное видео для Veo из ЕС
    (Германия), а Сингапур не пускает совсем — нужен выход в третьей стране (США и т.п.). Адрес — keys.env →
    GEMINI_VIDEO_PROXY (ставится «Подключить Gemini для правки видео.bat») или config.json → gemini.video_proxy.
    Пусто — как раньше: обычный прокси Gemini."""
    v = _keys_value("GEMINI_VIDEO_PROXY")
    if v:
        return v
    try:
        import json
        from pathlib import Path
        cfg = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))
        v = (cfg.get("gemini") or {}).get("video_proxy", "")
        return v.strip() if isinstance(v, str) else ""
    except Exception:  # noqa: BLE001
        return ""


def _setting() -> str:
    own = _keys_proxy()
    if own:
        return own
    try:
        import json
        from pathlib import Path
        cfg = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))
        v = (cfg.get("gemini") or {}).get("proxy", "auto")
        return v if isinstance(v, str) else "auto"
    except Exception:  # noqa: BLE001
        return "auto"


_OWN = {"url": "", "ok": False, "until": 0.0}      # отвечает ли свой прокси (немецкий сервер)


def failed():
    """Запрос по выбранному пути оборвался: в следующий раз проверить заново."""
    _NET["checked"] = _OWN["until"] = 0.0


def _own_ok(url: str) -> bool:
    """Свой прокси пускает к Google? Помним 5 минут, отказ — минуту."""
    if _OWN["url"] == url and time.time() < _OWN["until"]:
        return _OWN["ok"]
    import httpx
    ok = False
    try:
        with httpx.Client(proxy=url, timeout=8, trust_env=False) as c:
            c.get("https://generativelanguage.googleapis.com/")
        ok = True
    except Exception as e:  # noqa: BLE001
        if _OWN["ok"] or _OWN["url"] != url:
            print(f"[google] немецкий сервер не отвечает ({type(e).__name__}) — ищу путь через VPN")
    _OWN.update(url=url, ok=ok, until=time.time() + (300 if ok else 60))
    return ok


def proxy(force: bool = False) -> str:
    """Адрес прокси для запросов к Google ('' — напрямую)."""
    fixed = _setting().strip()
    own = fixed if fixed and fixed.lower() != "auto" else ""
    if own and _own_ok(own):                           # свой сервер в Германии — первым
        _NET.update(proxy=own, checked=time.time(), ok=True, why="")
        return own
    if own and _NET["proxy"] == own:
        _NET.update(proxy="", ok=False)
    if not force and time.time() - _NET["checked"] < 600 and _NET["ok"]:
        return _NET["proxy"]
    import httpx
    env_proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    try:
        import brain as _b
        ports = [p for p in getattr(_b, "PROXY_PORTS", (12334,)) if _b._port_open(p)]
    except Exception:  # noqa: BLE001
        ports = []
    cands = [_NET["proxy"], ""] + ([env_proxy] if env_proxy else []) + [f"http://127.0.0.1:{p}" for p in ports]
    key, seen, why = _key(), [], ""
    for c in cands:
        if c in seen:
            continue
        seen.append(c)
        try:
            with httpx.Client(timeout=8, trust_env=False, **({"proxy": c} if c else {})) as cl:
                r = cl.post(TEST_URL, params={"key": key}, json={"contents": [{"parts": [{"text": "ping"}]}]})
            txt = r.text[:300]
            if r.status_code == 200:
                _NET.update(proxy=c, checked=time.time(), ok=True, why="")
                return c
            why = "регион не поддерживается" if "location" in txt.lower() else f"ответ {r.status_code}: {txt[:120]}"
            if r.status_code in (400, 401, 403) and "location" not in txt.lower():
                _NET.update(proxy=c, checked=time.time(), ok=True, why=why)   # до Google дошли, проблема в ключе
                return c
        except Exception as e:  # noqa: BLE001
            why = f"нет связи ({type(e).__name__})"
    _NET.update(checked=time.time(), ok=False, why=why or "нет связи")
    return own or _NET["proxy"]


def status() -> dict:
    import re
    p = proxy()
    shown = re.sub(r"//[^@/]+@", "//", p)               # пароль прокси не показываем
    return {"ok": _NET["ok"], "proxy": shown, "why": _NET["why"]}


def client(video_upload: bool = False):
    """Клиент google-genai с нужным прокси. video_upload=True — для запросов с загруженным видео (свой прокси)."""
    from google import genai
    from google.genai import types
    key = _key()
    if not key:
        raise RuntimeError("нет ключа GEMINI_API_KEY в keys.env — запустите «Подключить резервный ИИ.bat» → Gemini")
    px = (video_proxy() if video_upload else "") or proxy()
    args = {"proxy": px, "trust_env": False} if px else {"trust_env": False}
    return genai.Client(api_key=key, http_options=types.HttpOptions(client_args=args, async_client_args=args,
                                                                     timeout=600_000))
