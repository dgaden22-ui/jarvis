"""Защита окна Джарвиса от чужих сайтов (02.12.2026).

Сервер слушает только 127.0.0.1, но браузер пользователя работает на этом же компьютере. Без проверки любой
открытый сайт может:
  • подключиться к websocket на localhost (для websocket браузер не применяет CORS) — читать чаты (/ws/chats),
    смотреть и нажимать во встроенном браузере (/ws/browser);
  • подменить DNS своего домена на 127.0.0.1 (DNS rebinding) и получить весь API, включая агента;
  • отправить «простой» POST без предзапроса (например, /api/upload).
Поэтому пускаем только запросы со «своим» Host и Origin:
  Host — localhost / 127.0.0.1 / ::1 / *.ts.net (Tailscale serve, «Доступ со второго компьютера») / config allowed_hosts;
  Origin — нет заголовка (программы: мини-шар, MCP-мосты, скрипты), те же адреса, chrome-extension:// (расширение
  Джарвиса; /ws/chrome дополнительно проверяет его сам). Порт не важен (камера на 8766 — тоже своя).
Настройки (config.json → "security"): "host_check": false — выключить проверку; "allowed_hosts": ["имя", …] — добавить.
"""
from __future__ import annotations

from urllib.parse import urlsplit

LOCAL = {"localhost", "127.0.0.1", "::1"}


def _name(host: str) -> str:
    """Имя без порта: 'localhost:8765' → 'localhost', '[::1]:8765' → '::1'."""
    h = (host or "").strip().lower()
    if h.startswith("["):
        return h[1:].split("]", 1)[0]
    if h.count(":") == 1:
        return h.rsplit(":", 1)[0]
    return h


class LocalGuard:
    def __init__(self, app, config: dict | None = None):
        self.app = app
        sec = (config or {}).get("security") or {}
        self.on = sec.get("host_check", True) is not False
        self.extra = {_name(x) for x in (sec.get("allowed_hosts") or []) if str(x).strip()}

    def host_ok(self, host: str) -> bool:
        n = _name(host)
        return bool(n) and (n in LOCAL or n in self.extra or n.endswith(".ts.net"))

    def origin_ok(self, origin: str) -> bool:
        o = (origin or "").strip()
        if o.startswith("chrome-extension://"):
            return True
        try:
            u = urlsplit(o)
        except ValueError:
            return False
        return u.scheme in ("http", "https") and self.host_ok(u.netloc)

    async def __call__(self, scope, receive, send):
        kind = scope.get("type")
        if self.on and kind in ("http", "websocket"):
            hd = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
            host, origin = hd.get("host", ""), hd.get("origin")
            if not self.host_ok(host) or (origin is not None and not self.origin_ok(origin)):
                print(f"[защита] отказ: host={host!r} origin={origin!r} путь={scope.get('path')}", flush=True)
                if kind == "websocket":
                    await receive()                                   # websocket.connect
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                await send({"type": "http.response.body", "body": "Доступ запрещён".encode("utf-8")})
                return
        await self.app(scope, receive, send)
