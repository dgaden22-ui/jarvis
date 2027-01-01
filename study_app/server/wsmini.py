"""Маленький WebSocket (RFC 6455) без сторонних библиотек: сервер для планшета и клиент к серверу-посреднику.

Учёба работает на стандартной библиотеке Python, поэтому здесь ровно то, что нужно живому разговору:
текстовые и двоичные кадры, ping/pong, закрытие. Сжатие (permessage-deflate) не используем.
"""
from __future__ import annotations

import base64
import hashlib
import os
import socket
import ssl
import struct
import threading
from urllib.parse import urlparse

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TEXT, BINARY, CLOSE, PING, PONG = 1, 2, 8, 9, 10


class Closed(Exception):
    pass


class WS:
    def __init__(self, sock: socket.socket, client: bool, rbuf: bytes = b""):
        self.sock, self.client = sock, client
        self.lock = threading.Lock()
        self.closed = False
        self._buf = rbuf

    # ------------------------------------------------------------ чтение
    def _read(self, n: int) -> bytes:
        while len(self._buf) < n:
            try:
                chunk = self.sock.recv(65536)
            except (OSError, ValueError) as e:
                raise Closed(str(e)) from e
            if not chunk:
                raise Closed("соединение закрыто")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def recv(self) -> tuple[int, bytes]:
        """Следующее сообщение: (TEXT|BINARY, данные). Ping отвечаем сами. Закрытие → Closed."""
        op0, parts = None, []
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n) if n else b""
            if mask:
                data = bytes(c ^ mask[i % 4] for i, c in enumerate(data)) if n < 4096 else _unmask(data, mask)
            if op == PING:
                self._send(PONG, data)
                continue
            if op == PONG:
                continue
            if op == CLOSE:
                try:
                    self._send(CLOSE, data[:2])
                except Exception:  # noqa: BLE001
                    pass
                self.close()
                raise Closed("закрыто другой стороной")
            if op in (TEXT, BINARY):
                op0, parts = op, [data]
            elif op == 0:
                parts.append(data)
            if fin and op0 is not None:
                return op0, b"".join(parts)

    # ------------------------------------------------------------ запись
    def _send(self, op: int, data: bytes):
        head = bytes([0x80 | op])
        n = len(data)
        mbit = 0x80 if self.client else 0
        if n < 126:
            head += bytes([mbit | n])
        elif n < 65536:
            head += bytes([mbit | 126]) + struct.pack(">H", n)
        else:
            head += bytes([mbit | 127]) + struct.pack(">Q", n)
        if self.client:
            mask = os.urandom(4)
            head += mask
            data = _unmask(data, mask)
        with self.lock:
            if self.closed:
                raise Closed("уже закрыто")
            try:
                self.sock.sendall(head + data)
            except (OSError, ValueError) as e:
                raise Closed(str(e)) from e

    def send_text(self, s: str):
        self._send(TEXT, s.encode("utf-8"))

    def send_bytes(self, b: bytes):
        self._send(BINARY, b)

    def ping(self):
        self._send(PING, b"")

    def close(self):
        if self.closed:
            return
        try:
            with self.lock:
                self.closed = True
                try:
                    self.sock.sendall(bytes([0x80 | CLOSE, 0x80 if self.client else 0]) + (os.urandom(4) if self.client else b""))
                except OSError:
                    pass
        finally:
            try:
                self.sock.close()
            except OSError:
                pass


def _unmask(data: bytes, mask: bytes) -> bytes:
    n = len(data)
    m = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(m, "big")).to_bytes(n, "big") if n else b""


def accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def server_accept(handler) -> WS:
    """Принять WebSocket внутри BaseHTTPRequestHandler (заголовки уже прочитаны)."""
    key = handler.headers.get("Sec-WebSocket-Key", "")
    if handler.headers.get("Upgrade", "").lower() != "websocket" or not key:
        raise ValueError("не WebSocket")
    handler.send_response(101, "Switching Protocols")
    handler.send_header("Upgrade", "websocket")
    handler.send_header("Connection", "Upgrade")
    handler.send_header("Sec-WebSocket-Accept", accept_key(key))
    handler.end_headers()
    handler.wfile.flush()
    handler.close_connection = True
    sock = handler.connection
    sock.settimeout(None)
    return WS(sock, client=False)


def connect(url: str, headers: dict | None = None, timeout: float = 15) -> WS:
    """Клиент: ws:// или wss:// (с проверкой сертификата). Системный прокси не используем."""
    u = urlparse(url)
    secure = u.scheme == "wss"
    port = u.port or (443 if secure else 80)
    raw = socket.create_connection((u.hostname, port), timeout=timeout)
    sock = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname) if secure else raw
    key = base64.b64encode(os.urandom(16)).decode()
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    lines = [f"GET {path} HTTP/1.1", f"Host: {u.hostname}" + (f":{port}" if u.port else ""), "Upgrade: websocket",
             "Connection: Upgrade", f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13"]
    lines += [f"{k}: {v}" for k, v in (headers or {}).items()]
    sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            raise Closed("сервер закрыл соединение")
        buf += chunk
        if len(buf) > 65536:
            raise Closed("слишком длинный ответ")
    head, rest = buf.split(b"\r\n\r\n", 1)
    status = head.split(b"\r\n", 1)[0].decode("latin-1")
    if " 101" not in status:
        raise Closed(f"сервер не принял WebSocket: {status}")
    if accept_key(key).encode() not in head:
        raise Closed("неверный ответ WebSocket")
    sock.settimeout(None)
    return WS(sock, client=True, rbuf=rest)
