"""Каким путём сейчас доступен сайт: напрямую или через местный порт VPN-программы (26.12.2026).

Зачем: VPN на ПК то и дело рвёт зарубежные соединения, и Джарвис оставался без ответа, хотя другой путь работал.
Пути пробуем одновременно, берём первый, кто ответил, и помним минуту. Подвёл — forget(), выбор заново.
DeepSeek (просьба пользователь 28.12.2026) сначала идёт через немецкий сервер (тот же прокси, что у Gemini), остальные пути — запас.
Claude и Яндекс через Германию НЕ пускаем: их пути прежние.
"""
from __future__ import annotations

import queue
import threading
import time

import httpx

PORTS = (12434, 12334, 12335, 2080, 2081, 10808, 10809, 7890, 7897, 1080)
GERMAN_HOSTS = ("api.deepseek.com",)      # те же адреса разрешены на сервере: gemini-proxy/gproxy.py → ALLOW
_GOOD: dict = {}              # адрес → (путь, до какого времени верить)
_DE_BAD: dict = {}            # адрес → до какого времени не пробовать Германию


def _german(origin: str) -> str:
    """Прокси на немецком сервере для этого адреса или ''."""
    if httpx.URL(origin).host not in GERMAN_HOSTS or _DE_BAD.get(origin, 0) > time.time():
        return ""
    try:
        import google_net
        px = google_net._keys_proxy()
    except Exception:  # noqa: BLE001
        return ""
    return "" if px.endswith("@127.0.0.1:18446") and not _open(18446) else px


def _name(px: str) -> str:
    """Путь для журнала: адрес немецкого прокси содержит пароль, его не печатаем."""
    return "через Германию" if "@" in px else (px or "напрямую")


def _open(port: int) -> bool:
    import socket
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def _origin(url: str) -> str:
    u = httpx.URL(url)
    return f"{u.scheme}://{u.host}" + (f":{u.port}" if u.port else "")


def _probe(origin: str, px: str, timeout: float) -> bool:
    try:
        with httpx.Client(trust_env=False, timeout=timeout, **({"proxy": px} if px else {})) as c:
            c.get(origin + "/")
        return True
    except Exception:  # noqa: BLE001
        return False


def best(url: str, timeout: float = 6.0) -> str | None:
    """'' — напрямую, 'http://127.0.0.1:порт' — через VPN-программу, None — не отвечает ни один путь."""
    origin = _origin(url)
    got = _GOOD.get(origin)
    if got and got[1] > time.time():
        return got[0]
    de = _german(origin)
    if de:
        if _probe(origin, de, 5.0):
            if not got or got[0] != de:
                print(f"[сеть] {origin}: {_name(de)}")
            _GOOD[origin] = (de, time.time() + 600)
            return de
        _DE_BAD[origin] = time.time() + 120
    routes = [""] + [f"http://127.0.0.1:{p}" for p in PORTS if _open(p)]
    q: queue.Queue = queue.Queue()
    for px in routes:
        threading.Thread(target=lambda x=px: q.put((x, _probe(origin, x, timeout))), daemon=True).start()
    end = time.time() + timeout + 2
    for _ in routes:
        try:
            px, ok = q.get(timeout=max(0.1, end - time.time()))
        except queue.Empty:
            break
        if ok:
            if not got or got[0] != px:
                print(f"[сеть] {origin}: {_name(px)}")
            _GOOD[origin] = (px, time.time() + 60)
            return px
    _GOOD.pop(origin, None)
    return None


def forget(url: str):
    got = _GOOD.get(_origin(url))
    if got:
        _GOOD[_origin(url)] = (got[0], 0.0)
        if "@" in got[0]:
            _DE_BAD[_origin(url)] = time.time() + 120


class Route(httpx.BaseTransport):
    """Для библиотеки openai: каждый запрос идёт по пути, который сейчас отвечает; оборвался до ответа — ещё раз другим."""

    def __init__(self):
        self._pool: dict[str, httpx.HTTPTransport] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url, last = str(request.url), None
        for _ in range(3):
            px = best(url)
            if px is None:
                last = last or httpx.ConnectError("сервер не отвечает ни через Германию, ни напрямую, ни через VPN", request=request)
                break
            try:
                if px not in self._pool:
                    self._pool[px] = httpx.HTTPTransport(proxy=px or None)
                return self._pool[px].handle_request(request)
            except httpx.TransportError as e:
                last = e
                forget(url)
                print(f"[сеть] {_origin(url)}: обрыв {_name(px)} ({type(e).__name__}) — пробую другим путём")
        raise last

    def close(self):
        for t in self._pool.values():
            t.close()


def client(timeout: float = 180) -> httpx.Client:
    return httpx.Client(transport=Route(), timeout=httpx.Timeout(timeout, connect=10), trust_env=False)
