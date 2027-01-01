"""Проверка связи Джарвиса с внешним миром (16.12.2026, пункт 5).

15.12 всё легло из-за переменных HTTP_PROXY/HTTPS_PROXY=127.0.0.1:2080, где никто не слушал, а самопроверка сказала
«ошибок нет»: она смотрела только, подключено ли что-то, а не ходит ли запрос. Здесь — настоящие пробные запросы.
Используют: plugins/self_check.py (проверка и ночной отчёт) и plugins/watchers.py (наблюдатель каждые 10 минут).
"""
from __future__ import annotations

import os
import re
import socket
import threading

PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


def dead_proxies() -> list[tuple[str, str]]:
    """Переменные прокси, которые ведут на этот компьютер, а там никто не слушает: [(имя, значение)]."""
    out = []
    for v in PROXY_VARS:
        val = os.environ.get(v, "")
        m = re.match(r"^(?:\w+://)?(127\.0\.0\.1|localhost|\[?::1\]?):(\d+)", val.strip())
        if m and not _port_open("127.0.0.1" if m.group(1) != "::1" else "::1", int(m.group(2))):
            out.append((v, val))
    return out


def fix_dead_proxies() -> list[str]:
    """Убрать из окружения Джарвиса мёртвые прокси (так 15.12 починил агент). Возвращает имена убранных."""
    gone = []
    for v, _ in dead_proxies():
        os.environ.pop(v, None)
        gone.append(v)
    return gone


def _timed(fn, sec: float = 20):
    box = {}

    def go():
        try:
            box["r"] = fn()
        except Exception as e:  # noqa: BLE001
            box["e"] = e
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(sec)
    if t.is_alive():
        raise TimeoutError("не ответил за %d с" % sec)
    if "e" in box:
        raise box["e"]
    return box.get("r")


def _http(url: str, timeout: float = 10) -> int:
    import httpx
    with httpx.Client(timeout=timeout, follow_redirects=False) as cl:   # с окружением, как у остальных умений
        return cl.get(url).status_code


def _short(e: Exception) -> str:
    s = f"{type(e).__name__}: {e}"
    return re.sub(r"\s+", " ", s)[:120]


def checks(plugins: dict | None = None, with_1c: bool = True) -> list[tuple[str, bool, str]]:
    """[(что, в порядке ли, подробности)] — пробные запросы."""
    P = plugins or {}
    out = []
    dead = dead_proxies()
    out.append(("Прокси в окружении", not dead,
                "в порядке" if not dead else "; ".join(f"{v}={val} — там никто не слушает, все запросы падают"
                                                         for v, val in dead)))
    try:
        code = _timed(lambda: _http("https://ya.ru"))
        out.append(("Интернет", code < 500, f"ya.ru отвечает ({code})"))
    except Exception as e:  # noqa: BLE001
        out.append(("Интернет", False, f"ya.ru не открывается: {_short(e)}"))
    try:
        import net_route
        code = _timed(lambda: net_route.client(10).get("https://api.deepseek.com/").status_code, 40)
        out.append(("DeepSeek", code < 500, f"на связи ({code})"))
    except Exception as e:  # noqa: BLE001
        out.append(("DeepSeek", False, f"не отвечает: {_short(e)}"))
    try:
        import google_net
        google_net._NET["checked"] = 0.0
        st = _timed(google_net.status, 40)
        out.append(("Google (Gemini)", bool(st.get("ok")), ("на связи" + (f" через {st['proxy']}" if st.get("proxy") else ""))
                    if st.get("ok") else f"не достучался: {st.get('why', '')[:100]}"))
    except Exception as e:  # noqa: BLE001
        out.append(("Google (Gemini)", False, _short(e)))
    tg = P.get("tgbot")
    if tg and getattr(tg, "configured", lambda: False)():
        try:
            _timed(lambda: tg.api("getMe", timeout=12), 20)
            out.append(("Телеграм-бот", True, "на связи"))
        except Exception as e:  # noqa: BLE001
            out.append(("Телеграм-бот", False, f"нет связи: {_short(e)}"))
    oc = P.get("onec")
    if with_1c and oc and getattr(oc, "configured", lambda: False)():
        try:
            _timed(oc.ping, 40)
            out.append(("1С клиники", True, "отвечает"))
        except Exception as e:  # noqa: BLE001
            try:
                oc.reset()
            except Exception:  # noqa: BLE001
                pass
            out.append(("1С клиники", False, f"не отвечает: {_short(e)}"))
    return out

