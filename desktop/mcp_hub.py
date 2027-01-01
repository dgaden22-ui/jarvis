"""MCP-серверы для Джарвиса: подключение готовых плагинов по стандарту Model Context Protocol.

Свой лёгкий клиент MCP (JSON-RPC 2.0) — без библиотеки mcp: она на Python 3.15 под Windows не ставится.
Поддерживает:
  • программы (stdio): {"command": "npx", "args": ["-y", "пакет"], "env": {...}} — сообщения по строкам через stdin/stdout;
  • серверы по сети (Streamable HTTP): {"url": "https://…/mcp", "headers": {"Authorization": "Bearer …"}}.
Старый транспорт SSE (адреса на /sse) не поддерживается — у большинства серверов уже есть /mcp.

Настройка — data/mcp.json в том же формате, что у Claude Desktop / Claude Code (можно копировать оттуда).
enabled: false — не подключать; auto_approve: true — инструменты, которые что-то меняют, выполнять без «да».
Список инструментов сохраняется в data/mcp_tools.json — из него умение plugins/mcp_tools.py берёт каталог для мозга.
Окно: кнопка «MCP» в шапке (static/mcp_v1.js), API: /api/mcp, /api/mcp/config, /api/mcp/reload, /api/mcp/toggle.
"""
from __future__ import annotations

import safe_io
import base64
import itertools
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "data" / "mcp.json"
CACHE = ROOT / "data" / "mcp_tools.json"
FILES = ROOT / "data" / "mcp"
PROTOCOL = "2025-06-18"
EXAMPLE = {
    "mcpServers": {
        "filesystem": {
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-filesystem", str(Path.home() / "Documents")],
            "enabled": False,
        },
        "fetch": {"command": "uvx", "args": ["mcp-server-fetch"], "enabled": False},
    }
}


def log(msg: str):
    print(f"[mcp] {msg}", flush=True)


def installed() -> bool:
    return True                       # свой клиент — отдельная библиотека не нужна


def load_config() -> dict:
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"mcpServers": {}}
    except FileNotFoundError:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(CONFIG, json.dumps(EXAMPLE, ensure_ascii=False, indent=2), encoding="utf-8")
        return EXAMPLE
    except (OSError, ValueError) as e:
        log(f"data/mcp.json не читается: {e}")
        return {"mcpServers": {}}


def servers_config() -> dict:
    s = load_config().get("mcpServers") or {}
    return {k: v for k, v in s.items() if isinstance(v, dict)}


def save_config_text(text: str) -> dict:
    d = json.loads(text)
    if not isinstance(d, dict) or not isinstance(d.get("mcpServers", {}), dict):
        raise ValueError("нужен объект вида {\"mcpServers\": {…}}")
    d.setdefault("mcpServers", {})
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONFIG)
    return d


class McpError(RuntimeError):
    pass


# ====================================================================== поиск программ (npx, uvx)
def _fresh_path() -> str:
    """PATH «как сейчас в Windows»: системный и пользовательский из реестра + обычные папки Node.js и uv.
    Нужен потому, что Джарвис, перезапущенный сам собой, наследует старый PATH — до установки Node.js."""
    parts: list[str] = []
    if os.name == "nt":
        try:
            import winreg
            for root, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                              (winreg.HKEY_CURRENT_USER, r"Environment")):
                try:
                    with winreg.OpenKey(root, key) as k:
                        v, _ = winreg.QueryValueEx(k, "Path")
                        parts += [os.path.expandvars(x) for x in str(v).split(";") if x.strip()]
                except OSError:
                    pass
        except ImportError:
            pass
        e = os.environ.get
        pf, pf86 = e("ProgramFiles") or "C:\\Program Files", e("ProgramFiles(x86)") or "C:\\Program Files (x86)"
        for d in (os.path.join(pf, "nodejs"), os.path.join(pf86, "nodejs"),
                  os.path.join(e("LOCALAPPDATA") or "", "Programs", "nodejs"), os.path.join(e("APPDATA") or "", "npm"),
                  e("NVM_SYMLINK") or "", os.path.join(e("USERPROFILE") or "", ".local", "bin")):
            if d and os.path.isdir(d):
                parts.append(d)
    parts += os.environ.get("PATH", "").split(os.pathsep)
    seen, out = set(), []
    for x in parts:
        k = x.strip().rstrip("\\/").lower()
        if k and k not in seen:
            seen.add(k)
            out.append(x.strip())
    return os.pathsep.join(out)


def _keys_env() -> dict:
    """Ключи из keys.env читаем заново при каждом подключении: ключ, вписанный .bat-файлом (например, 2ГИС),
    подхватывается по «Перезагрузить MCP», без перезапуска Джарвиса."""
    try:
        from dotenv import dotenv_values
        return {k: v for k, v in dotenv_values(ROOT / "keys.env").items() if k and v}
    except Exception:  # noqa: BLE001
        return {}


def _which(cmd: str, path: str) -> str | None:
    for c in (cmd, cmd + ".cmd", cmd + ".exe"):
        f = shutil.which(c, path=path)
        if f:
            return f
    return None


# ====================================================================== соединения
class StdioConn:
    """Сервер-программа: JSON-RPC по строкам через stdin/stdout."""

    def __init__(self, name: str, c: dict):
        self.name = name
        cmd = c.get("command") or ""
        path = _fresh_path()
        exe = _which(cmd, path) or cmd
        if not (Path(exe).exists() or _which(exe, path)):
            raise FileNotFoundError(cmd)
        env = {**os.environ, **_keys_env(), "PATH": path, **{k: str(v) for k, v in (c.get("env") or {}).items()}}
        args = [exe] + [str(a) for a in c.get("args") or []]
        if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
            # npx.cmd запускается только через cmd. Строкой и в общих кавычках: /s снимает внешнюю пару,
            # и путь с пробелом («C:\\Program Files\\nodejs\\npx.cmd») остаётся в своих кавычках
            args = 'cmd.exe /d /s /c "' + subprocess.list2cmdline(args) + '"'
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  cwd=c.get("cwd") or None, env=env, bufsize=0,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.ids = itertools.count(1)
        self.waits: dict[int, queue.Queue] = {}
        self.lock = threading.Lock()
        self.stderr: list[str] = []
        threading.Thread(target=self._read, daemon=True, name=f"mcp-{name}").start()
        threading.Thread(target=self._read_err, daemon=True, name=f"mcp-{name}-err").start()

    def _send(self, msg: dict):
        data = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self.lock:
            self.p.stdin.write(data)
            self.p.stdin.flush()

    def _read(self):
        for raw in self.p.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("{"):
                continue
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if "method" in m and "id" in m:          # запрос от сервера к нам
                self._answer_server(m)
            elif "id" in m and m["id"] in self.waits:
                self.waits[m["id"]].put(m)
        for q in list(self.waits.values()):           # программа завершилась — разбудить ждущих
            q.put({"error": {"message": "сервер закрылся. " + self.last_err()}})

    def _read_err(self):
        for raw in self.p.stderr:
            t = raw.decode("utf-8", "replace").rstrip()
            if t:
                self.stderr = (self.stderr + [t])[-30:]

    def last_err(self) -> str:
        return " | ".join(self.stderr[-3:])[:400]

    def _answer_server(self, m: dict):
        meth = m.get("method")
        if meth == "ping":
            self._send({"jsonrpc": "2.0", "id": m["id"], "result": {}})
        elif meth == "roots/list":
            self._send({"jsonrpc": "2.0", "id": m["id"], "result": {"roots": []}})
        else:
            self._send({"jsonrpc": "2.0", "id": m["id"],
                        "error": {"code": -32601, "message": f"Джарвис не поддерживает {meth}"}})

    def request(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        if self.p.poll() is not None:
            raise McpError("сервер не запущен. " + self.last_err())
        mid = next(self.ids)
        q: queue.Queue = queue.Queue()
        self.waits[mid] = q
        try:
            self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
            try:
                m = q.get(timeout=timeout)
            except queue.Empty:
                raise McpError(f"сервер не ответил за {int(timeout)} с") from None
        finally:
            self.waits.pop(mid, None)
        if m.get("error"):
            raise McpError(str(m["error"].get("message") or m["error"]))
        return m.get("result") or {}

    def notify(self, method: str, params: dict | None = None):
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def close(self):
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.p.pid), "/T", "/F"], capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                self.p.terminate()
        except Exception:  # noqa: BLE001
            pass

    def alive(self) -> bool:
        return self.p.poll() is None


class HttpConn:
    """Сервер по сети (Streamable HTTP): каждый запрос — POST, ответ JSON или поток событий (SSE)."""

    def __init__(self, name: str, c: dict):
        import httpx
        self.name, self.url = name, c["url"]
        if self.url.rstrip("/").endswith("/sse") or c.get("type") == "sse":
            raise McpError("старый транспорт SSE не поддерживается — у сервера обычно есть адрес …/mcp")
        self.headers = {str(k): str(v) for k, v in (c.get("headers") or {}).items()}
        self.session = ""
        self.ids = itertools.count(1)
        self.http = httpx.Client(timeout=httpx.Timeout(30, read=300), follow_redirects=True)

    def _post(self, msg: dict, timeout: float) -> dict | None:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "MCP-Protocol-Version": PROTOCOL, **self.headers}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        with self.http.stream("POST", self.url, json=msg, headers=h, timeout=timeout) as r:
            if r.headers.get("mcp-session-id"):
                self.session = r.headers["mcp-session-id"]
            if r.status_code in (401, 403):
                raise McpError(f"сервер не пустил ({r.status_code}) — проверьте ключ в headers")
            if r.status_code >= 400:
                r.read()
                raise McpError(f"код {r.status_code}: {r.text[:200]}")
            if "id" not in msg:
                return None
            ctype = r.headers.get("content-type", "")
            if "text/event-stream" in ctype:
                data = []
                for line in r.iter_lines():
                    if line.startswith("data:"):
                        data.append(line[5:].strip())
                    elif not line and data:
                        try:
                            m = json.loads("\n".join(data))
                        except ValueError:
                            m = {}
                        data = []
                        if m.get("id") == msg["id"]:
                            return m
                return {"error": {"message": "поток закрылся без ответа"}}
            r.read()
            return r.json() if r.content else {}

    def request(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        m = self._post({"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params or {}}, timeout)
        if m and m.get("error"):
            raise McpError(str(m["error"].get("message") or m["error"]))
        return (m or {}).get("result") or {}

    def notify(self, method: str, params: dict | None = None):
        try:
            self._post({"jsonrpc": "2.0", "method": method, "params": params or {}}, 30)
        except Exception:  # noqa: BLE001
            pass

    def close(self):
        try:
            if self.session:
                h = {"Mcp-Session-Id": self.session, **self.headers}
                self.http.delete(self.url, headers=h, timeout=5)
        except Exception:  # noqa: BLE001
            pass
        self.http.close()

    def alive(self) -> bool:
        return True


# ====================================================================== хаб
class Hub:
    def __init__(self):
        self.state: dict[str, dict] = {}
        self.conns: dict = {}
        self.lock = threading.Lock()

    def start_all(self):
        cfg = servers_config()
        for name in list(self.state):
            if name not in cfg:
                self.stop(name)
                self.state.pop(name, None)
        threads = []
        for name, c in cfg.items():
            if c.get("enabled", True) is False:
                self.stop(name)
                self.state[name] = {"status": "off", "error": "", "tools": []}
            elif self.state.get(name, {}).get("status") not in ("ok", "connecting"):
                t = threading.Thread(target=self.start, args=(name, c), daemon=True)
                t.start()
                threads.append(t)
        for t in threads:
            t.join(90)
        self._write_cache()

    def reload(self):
        for name in list(self.state):
            self.stop(name)
        self.state.clear()
        self.start_all()

    def start(self, name: str, c: dict):
        self.state[name] = {"status": "connecting", "error": "", "tools": [], "started": time.time()}
        conn = None
        try:
            conn = HttpConn(name, c) if c.get("url") else StdioConn(name, c)
            init = conn.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                               "clientInfo": {"name": "jarvis", "version": "1.0"}},
                                timeout=float(c.get("start_timeout", 120)))      # npx при первом запуске качает пакет
            conn.notify("notifications/initialized")
            tools, cursor = [], None
            for _ in range(20):
                res = conn.request("tools/list", {"cursor": cursor} if cursor else {}, timeout=60)
                tools += res.get("tools") or []
                cursor = res.get("nextCursor")
                if not cursor:
                    break
            self.conns[name] = conn
            srv = (init.get("serverInfo") or {}).get("name", "")
            self.state[name] = {"status": "ok", "error": "", "started": time.time(), "server": srv,
                                "tools": [_tool_info(t) for t in tools]}
            log(f"{name}: подключён ({srv}), инструментов {len(tools)}")
        except Exception as e:  # noqa: BLE001
            msg = _err_text(e)
            if isinstance(conn, StdioConn) and conn.last_err() and conn.last_err() not in msg:
                msg += " · " + conn.last_err()
            log(f"{name}: {msg}")
            self.state[name] = {"status": "error", "error": msg[:500], "tools": []}
            if conn:
                conn.close()
        self._write_cache()

    def stop(self, name: str):
        conn = self.conns.pop(name, None)
        if conn:
            conn.close()
        if name in self.state and self.state[name].get("status") in ("ok", "connecting"):
            self.state[name]["status"] = "off"

    def tools(self) -> dict[str, list]:
        return {n: s.get("tools", []) for n, s in self.state.items() if s.get("status") == "ok"}

    def find(self, server: str, tool: str) -> dict | None:
        return next((t for t in self.state.get(server, {}).get("tools", []) if t["name"] == tool), None)

    def call(self, server: str, tool: str, args: dict, timeout: float = 120) -> str:
        conn = self.conns.get(server)
        if not conn or not conn.alive():
            st = self.state.get(server)
            raise McpError(f"MCP-сервер «{server}» не подключён" + (f": {st['error']}" if st and st.get("error") else ""))
        res = conn.request("tools/call", {"name": tool, "arguments": args or {}}, timeout=timeout)
        return _result_text(server, tool, res)

    def status(self) -> list[dict]:
        out = []
        for name, c in servers_config().items():
            st = self.state.get(name) or {"status": "off" if c.get("enabled", True) is False else "wait",
                                          "error": "", "tools": []}
            if st["status"] == "ok" and name in self.conns and not self.conns[name].alive():
                st = dict(st, status="error", error="программа сервера закрылась — нажмите «Переподключить»")
            out.append({"name": name, "enabled": c.get("enabled", True) is not False,
                        "kind": "сеть" if c.get("url") else "программа", "status": st["status"],
                        "error": st.get("error", ""), "tools": st.get("tools", []),
                        "auto_approve": bool(c.get("auto_approve"))})
        return out

    def _write_cache(self):
        try:
            safe_io.write_text(CACHE, json.dumps({n: s.get("tools", []) for n, s in self.state.items()
                                         if s.get("tools")}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass


def _tool_info(t: dict) -> dict:
    ann = t.get("annotations") or {}
    schema = t.get("inputSchema") or {}
    props = schema.get("properties") or {} if isinstance(schema, dict) else {}
    req = set(schema.get("required") or []) if isinstance(schema, dict) else set()
    params = [{"name": k, "type": (v or {}).get("type", ""), "required": k in req,
               "description": ((v or {}).get("description") or "")[:160]} for k, v in props.items()]
    return {"name": t.get("name", ""), "description": (t.get("description") or "").strip()[:400],
            "readonly": bool(ann.get("readOnlyHint")), "params": params}


def _err_text(e) -> str:
    if isinstance(e, FileNotFoundError):
        return (f"программа «{e}» не найдена ни в PATH, ни в обычных папках (C:\\Program Files\\nodejs и др.) — "
                "для npx нужен Node.js LTS с nodejs.org (при установке оставить галочку «Add to PATH»), "
                "для uvx — uv (pip install uv)")
    return f"{e}"[:400] if isinstance(e, McpError) else f"{type(e).__name__}: {e}"[:400]


def _result_text(server, tool, res: dict) -> str:
    parts = []
    for c in res.get("content") or []:
        kind = c.get("type")
        if kind == "text":
            parts.append(c.get("text", ""))
        elif kind == "image":
            FILES.mkdir(parents=True, exist_ok=True)
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(c.get("mimeType"), ".bin")
            p = FILES / f"{server}_{tool}_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
            p.write_bytes(base64.b64decode(c.get("data") or ""))
            parts.append(f"[картинка сохранена: {p}]")
        elif kind == "resource":
            r = c.get("resource") or {}
            parts.append(r.get("text") or f"[ресурс {r.get('uri', '')}]")
        else:
            parts.append(json.dumps(c, ensure_ascii=False)[:500])
    if not parts and res.get("structuredContent"):
        parts.append(json.dumps(res["structuredContent"], ensure_ascii=False)[:20000])
    text = "\n".join(parts).strip() or "(пустой ответ)"
    if res.get("isError"):
        text = "ОШИБКА инструмента: " + text
    return text[:30000] + ("\n… [обрезано]" if len(text) > 30000 else "")


HUB = Hub()


# ====================================================================== API для окна
class McpCfgIn(BaseModel):          # на уровне модуля: с `from __future__ import annotations` FastAPI
    text: str                       # не видит классы, объявленные внутри функции (отсюда была ошибка 422)


class McpToggleIn(BaseModel):
    name: str
    enabled: bool


def register(app):
    from fastapi.responses import JSONResponse

    @app.get("/api/mcp")
    def mcp_state():
        try:
            text = CONFIG.read_text(encoding="utf-8")
        except OSError:
            text = json.dumps(load_config(), ensure_ascii=False, indent=2)
        return {"installed": True, "servers": HUB.status(), "config": text, "path": str(CONFIG)}

    @app.post("/api/mcp/config")
    def mcp_config(body: McpCfgIn):
        try:
            save_config_text(body.text)
        except ValueError as e:
            return JSONResponse({"error": f"В настройке ошибка: {e}"}, status_code=400)
        threading.Thread(target=HUB.reload, daemon=True).start()
        return {"ok": True}

    @app.post("/api/mcp/reload")
    def mcp_reload():
        threading.Thread(target=HUB.reload, daemon=True).start()
        return {"ok": True}

    @app.post("/api/mcp/toggle")
    def mcp_toggle(body: McpToggleIn):
        d = load_config()
        srv = (d.get("mcpServers") or {}).get(body.name)
        if not isinstance(srv, dict):
            return JSONResponse({"error": "нет такого сервера"}, status_code=404)
        srv["enabled"] = bool(body.enabled)
        save_config_text(json.dumps(d, ensure_ascii=False))
        threading.Thread(target=HUB.start_all, daemon=True).start()
        return {"ok": True}

    threading.Thread(target=HUB.start_all, name="mcp-start", daemon=True).start()
