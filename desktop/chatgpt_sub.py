"""ChatGPT по подписке (Plus/Pro) через Codex CLI — вход аккаунтом ChatGPT, без ключа API и без доплаты.

Как Claude по подписке (Claude Code со своей папкой входа), только у OpenAI: программа Codex CLI (codex.exe)
однажды входит в аккаунт ChatGPT («Подключить ChatGPT по подписке.bat»), а Джарвис потом зовёт её без окна
(`codex exec`). Расход идёт из лимитов подписки ChatGPT.

Кто пользуется:
- мозг (кнопка «ИИ: ChatGPT») — backup_ai.py, провайдер chatgpt_sub → chat();
- агент (кнопка «Агент: ChatGPT · подписка») — agent.py → run_agent();
- служебные умения (llm.py, engine chatgpt_sub) → chat();
- репетитор Учёбы (study/tutor.py, модель "chatgpt-sub") → chat(). Только стандартная библиотека — study
  импортирует этот файл напрямую: sys.path.insert(0, JARVIS); import chatgpt_sub.

Контракт для всех:
    ready() -> bool                     вход по подписке сделан и codex найден
    chat(messages, json_mode=False, max_tokens=1500, timeout=180, images=None, model=None, effort=None)
        -> (text, usage)                messages — формат OpenAI (system/user/assistant; content строкой или
                                        списком частей с image_url data:base64). usage — {"prompt_tokens",
                                        "completion_tokens", "prompt_cache_hit_tokens"} (денег не стоит).
    AIError(RuntimeError)               сбой / лимит подписки / нет входа

OpenAI из России не пускает (403 unsupported_country), поэтому как для Claude: сами находим прокси VPN
(GEMINI_PROXY из keys.env — немецкий сервер, HTTPS_PROXY, открытые порты VPN-программ) и отдаём его codex
через HTTPS_PROXY. Ключи API (OPENAI_API_KEY, CODEX_API_KEY) из окружения убираем — иначе было бы платно.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "data" / "chatgpt_sub"          # пустая рабочая папка для разговоров (без файлов Джарвиса)
TMP = WORK / "tmp"
TITLE = "ChatGPT (подписка)"
SHORT = "ChatGPT"
API_VARS = ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE", "OPENAI_ORG_ID",
            "OPENAI_PROJECT_ID")
PROXY_PORTS = (12334, 12335, 2080, 2081, 10808, 10809, 7890, 7897, 1080, 8080, 8888)   # как brain.PROXY_PORTS
TEST_URL = "https://api.openai.com/v1/models"
_NET = {"proxy": "", "checked": 0.0, "ok": False, "why": ""}
_LAST = {"error": "", "at": 0.0}


class AIError(RuntimeError):
    pass


# ------------------------------------------------------------------ где codex и вход
def codex_home() -> Path:
    v = os.environ.get("CODEX_HOME", "").strip()
    return Path(v) if v else Path.home() / ".codex"


def find_codex() -> str | None:
    for name in ("codex", "codex.exe", "codex.cmd"):
        f = shutil.which(name)
        if f:
            return f
    if os.name == "nt":
        la = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        ra = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        cands = [la / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe",      # официальный install.ps1
                 *sorted((ra / "npm" / "node_modules" / "@openai" / "codex").glob("**/codex.exe")),   # npm (сам exe)
                 ra / "npm" / "codex.cmd",                                          # npm i -g @openai/codex
                 la / "Microsoft" / "WinGet" / "Links" / "codex.exe",              # winget install OpenAI.Codex
                 *sorted((la / "Microsoft" / "WinGet" / "Packages").glob("OpenAI.Codex*/**/codex.exe"))]
    else:
        cands = [Path.home() / ".local" / "bin" / "codex", Path("/usr/local/bin/codex")]
    for c in cands:
        if c.exists():
            return str(c)
    return None


_STATUS = {"at": 0.0, "mode": ""}


def _login_status() -> str:
    """Вход хранится не в auth.json (а в хранилище Windows) — спросим `codex login status` (раз в 10 минут)."""
    if time.time() - _STATUS["at"] < 600:
        return _STATUS["mode"]
    mode = ""
    codex = find_codex()
    if codex:
        try:
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            p = subprocess.run([codex, "login", "status"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=20, env=env_nonet(), creationflags=flags)
            out = ((p.stdout or "") + (p.stderr or "")).lower()
            if p.returncode == 0 and "chatgpt" in out:
                mode = "chatgpt"
            elif p.returncode == 0 and "api key" in out:
                mode = "apikey"
        except Exception:  # noqa: BLE001
            mode = ""
    _STATUS.update(at=time.time(), mode=mode)
    return mode


def env_nonet(base: dict | None = None) -> dict:
    base = dict(os.environ if base is None else base)
    return {k: v for k, v in base.items() if k.upper() not in API_VARS}


def login_mode() -> str:
    """'chatgpt' — вход аккаунтом ChatGPT (подписка), 'apikey' — вход ключом (платно), '' — входа нет."""
    try:
        d = json.loads((codex_home() / "auth.json").read_text(encoding="utf-8"))
    except OSError:
        return _login_status()
    except ValueError:
        return ""
    tokens = d.get("tokens") if isinstance(d, dict) else None
    mode = str(d.get("auth_mode") or "").lower() if isinstance(d, dict) else ""
    if (isinstance(tokens, dict) and (tokens.get("access_token") or tokens.get("refresh_token"))) or mode == "chatgpt":
        return "chatgpt"
    if isinstance(d, dict) and d.get("OPENAI_API_KEY"):
        return "apikey"
    return ""


def ready() -> bool:
    return bool(find_codex()) and login_mode() == "chatgpt"


def reset_cache():
    _STATUS.update(at=0.0, mode="")


def state() -> dict:
    """Для окна и проверок: найдена ли программа, вход, связь, последняя ошибка."""
    return {"installed": bool(find_codex()), "login": login_mode(), "ready": ready(),
            "proxy": re.sub(r"//[^@/]+@", "//", _NET["proxy"]), "net_ok": _NET["ok"], "net_why": _NET["why"],
            "last_error": _LAST["error"] if time.time() - _LAST["at"] < 3600 else ""}


# ------------------------------------------------------------------ сеть (OpenAI из России — через VPN)
def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def _keys_env(name: str) -> str:
    try:
        for line in (ROOT / "keys.env").read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name and v.strip():
                return v.strip().strip('"')
    except OSError:
        pass
    return ""


def _reach(proxy: str) -> str:
    """'' — до OpenAI дошли; иначе причина."""
    h = urllib.request.ProxyHandler({"https": proxy, "http": proxy} if proxy else {})
    op = urllib.request.build_opener(h)
    try:
        op.open(urllib.request.Request(TEST_URL, headers={"User-Agent": "jarvis"}), timeout=6)
        return ""
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read(400).decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            pass
        if e.code == 403 and ("country" in body or "region" in body or "territory" in body):
            return "регион не поддерживается"
        return "" if e.code in (401, 403, 404, 429) else f"ответ {e.code}"
    except Exception as e:  # noqa: BLE001
        return f"нет связи ({type(e).__name__})"


def proxy(force: bool = False) -> str:
    """Прокси для codex ('' — напрямую). Свой — keys.env CHATGPT_PROXY; проверка раз в 10 минут."""
    own = _keys_env("CHATGPT_PROXY")
    if own:
        _NET.update(proxy=own, ok=True, checked=time.time(), why="")
        return own
    if not force and _NET["ok"] and time.time() - _NET["checked"] < 600:
        return _NET["proxy"]
    env_px = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    cands = [_NET["proxy"], ""] + ([env_px] if env_px else []) + [f"http://127.0.0.1:{p}" for p in PROXY_PORTS
                                                                  if _port_open(p)]
    de = _keys_env("GEMINI_PROXY")                 # немецкий сервер («Подключить Gemini через Германию.bat»)
    if de:
        cands.append(de)
    seen, why = [], ""
    for c in cands:
        if c in seen:
            continue
        seen.append(c)
        why = _reach(c)
        if not why:
            if c != _NET["proxy"] or not _NET["ok"]:
                print(f"[chatgpt] связь с OpenAI {'через прокси' if c else 'напрямую'}")
            _NET.update(proxy=c, ok=True, checked=time.time(), why="")
            return c
    _NET.update(ok=False, checked=time.time(), why=why or "нет связи")
    return _NET["proxy"]


def env(base: dict | None = None) -> dict:
    """Окружение codex: без ключей API (только подписка) и с прокси до OpenAI."""
    base = dict(os.environ if base is None else base)
    e = {k: v for k, v in base.items() if k.upper() not in API_VARS + ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY",
                                                                       "NO_PROXY")}
    px = proxy()
    if px:
        e["HTTPS_PROXY"] = e["HTTP_PROXY"] = px
        e["NO_PROXY"] = "localhost,127.0.0.1"
    e.setdefault("PYTHONIOENCODING", "utf-8")
    return e


# ------------------------------------------------------------------ запуск codex
def kill_tree(p: subprocess.Popen | None):
    if not p or p.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, timeout=15,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            p.kill()
    except Exception:  # noqa: BLE001
        try:
            p.kill()
        except Exception:  # noqa: BLE001
            pass


def _explain(text: str) -> str:
    t = (text or "").strip()
    low = t.lower()
    if "usage limit" in low or "rate limit" in low or "429" in low or "quota" in low:
        return "лимит подписки ChatGPT исчерпан — подождите, пока обновится"
    if "unsupported_country" in low or "region" in low and "support" in low:
        return "OpenAI не пускает из России — включите VPN (нужен прокси)"
    if "login" in low or "401" in low or "unauthorized" in low or "not logged" in low or "sign in" in low:
        return "вход в ChatGPT слетел — запустите «Подключить ChatGPT по подписке.bat»"
    return t[-300:] or "Codex завершился без ответа"


def build_cmd(codex: str, *, sandbox: str = "read-only", model: str | None = None, effort: str | None = None,
              cwd: Path | None = None, images: list[str] | None = None, out_file: Path | None = None,
              extra: list[str] | None = None, persist: bool = False, resume: str = "") -> list[str]:
    cmd = [codex, "exec"] + (["resume"] if resume else []) + ["--json", "--skip-git-repo-check"]
    if not persist:
        cmd += ["--ephemeral"]                   # тред агента (23.12): сеанс сохраняем, чтобы продолжить с того же места
    if sandbox == "full":
        cmd += ["--dangerously-bypass-approvals-and-sandbox"]
    elif not resume:                             # у resume нет --sandbox и -C: они берутся из сеанса
        cmd += ["--sandbox", sandbox]
    if model:
        cmd += ["-m", model]
    if effort:
        cmd += ["-c", f'model_reasoning_effort="{effort}"']
    if cwd and not resume:
        cmd += ["-C", str(cwd)]
    for im in images or []:
        cmd += [f"--image={im}"]
    if out_file:
        cmd += ["-o", str(out_file)]
    cmd += list(extra or [])
    if resume:
        cmd += [resume, "-"]
    return cmd                                   # задача — через stdin (без аргумента-подсказки)


def _items(ev: dict) -> dict:
    return ev.get("item") if isinstance(ev.get("item"), dict) else {}


def step_text(ev: dict) -> str:
    """Короткая строка шага агента для окна (по событиям codex --json)."""
    if ev.get("type") != "item.started" and ev.get("type") != "item.completed":
        return ""
    it = _items(ev)
    t = it.get("type") or it.get("item_type") or ""
    if t == "command_execution" and ev.get("type") == "item.started":
        return "⚙ " + str(it.get("command") or "")[:160]
    if t == "file_change" and ev.get("type") == "item.completed":
        ch = it.get("changes") or []
        names = [Path(str(c.get("path", ""))).name for c in ch if isinstance(c, dict)][:3]
        return "✎ " + (", ".join(names) or "файлы")
    if t == "mcp_tool_call" and ev.get("type") == "item.started":
        tool = str(it.get("tool") or it.get("name") or "")
        return "" if tool.endswith("progress_plan") else "🔧 " + tool[:80]      # этапы видны списком, это не шаг
    if t == "web_search" and ev.get("type") == "item.started":
        return "🔎 " + str(it.get("query") or "")[:120]
    return ""


def _usage(u: dict) -> dict:
    u = u or {}
    return {"prompt_tokens": int(u.get("input_tokens") or 0), "completion_tokens": int(u.get("output_tokens") or 0),
            "prompt_cache_hit_tokens": int(u.get("cached_input_tokens") or 0)}


def run(prompt: str, *, sandbox: str = "read-only", model: str | None = None, effort: str | None = None,
        cwd: Path | None = None, images: list[str] | None = None, timeout: float = 180,
        on_event=None, log=None, job: dict | None = None, extra: list[str] | None = None,
        persist: bool = False, resume: str = "") -> tuple[str, dict, bool]:
    """Один запуск codex exec. → (итоговый текст, usage, ok). on_event(ev) — каждое событие JSON."""
    codex = find_codex()
    if not codex:
        raise AIError("Codex не установлен — запустите «Подключить ChatGPT по подписке.bat»")
    if login_mode() != "chatgpt":
        raise AIError("ChatGPT по подписке не подключён — запустите «Подключить ChatGPT по подписке.bat»")
    cwd = cwd or WORK
    cwd.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    fd, out_name = tempfile.mkstemp(prefix="out-", suffix=".txt", dir=str(TMP))
    os.close(fd)
    out_file = Path(out_name)
    cmd = build_cmd(codex, sandbox=sandbox, model=model, effort=effort, cwd=cwd, images=images,
                    out_file=out_file, extra=extra, persist=persist, resume=resume)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    p = subprocess.Popen(cmd, cwd=str(cwd), env=env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         creationflags=flags)
    if job is not None:
        job["proc"] = p
    timer = threading.Timer(timeout, kill_tree, args=(p,))
    timer.daemon = True
    timer.start()
    t0 = time.time()
    text, usage, errs, other = "", {}, [], []
    try:
        try:
            p.stdin.write(prompt)
            p.stdin.close()
        except OSError:
            pass
        for line in p.stdout:
            line = line.rstrip("\n")
            if not line.startswith("{"):
                if line.strip():
                    other.append(line.strip())
                    if log:
                        log.write(line + "\n")
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            typ = ev.get("type", "")
            if typ == "item.completed" and (_items(ev).get("type") or _items(ev).get("item_type")) == "agent_message":
                text = str(_items(ev).get("text") or "") or text
            elif typ == "turn.completed":
                usage = _usage(ev.get("usage") or {})
            elif typ in ("turn.failed", "error"):
                msg = ev.get("message") or (ev.get("error") or {}).get("message") if isinstance(ev.get("error"), dict) \
                    else ev.get("message") or ev.get("error")
                errs.append(str(msg or line)[:500])
            if on_event:
                try:
                    on_event(ev)
                except Exception:  # noqa: BLE001
                    pass
        p.wait()
    finally:
        timer.cancel()
        if job is not None:
            job["proc"] = None
    try:
        final = out_file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        final = ""
    try:
        out_file.unlink()
    except OSError:
        pass
    text = final or text.strip()
    timed_out = time.time() - t0 >= timeout - 1 and p.returncode not in (0, None)
    ok = p.returncode == 0 and bool(text)
    if not text:
        why = "ChatGPT думал слишком долго" if timed_out else _explain(" ".join(errs) or "\n".join(other[-8:]))
        _LAST.update(error=why, at=time.time())
        if errs or p.returncode or timed_out:
            raise AIError(why)
    return text, usage, ok


# ------------------------------------------------------------------ разговор (мозг, умения, репетитор)
CHAT_RULES = ("[Как отвечать] Это разговор, а не задача по программированию. Не запускай команды, не читай и не "
              "создавай файлы, не ищи в папке. Сразу дай ответ по существу.")


def _part_text(c) -> tuple[str, list[str]]:
    """content OpenAI → (текст, data:-картинки)."""
    if isinstance(c, str):
        return c, []
    txt, ims = [], []
    for p in c or []:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "text":
            txt.append(str(p.get("text") or ""))
        elif p.get("type") in ("image_url", "input_image"):
            u = p.get("image_url")
            u = u.get("url") if isinstance(u, dict) else u
            if isinstance(u, str):
                ims.append(u)
    return "\n".join(txt), ims


def _save_image(src: str) -> str | None:
    """data:image/...;base64 или путь к файлу → путь к файлу для --image."""
    if not src.startswith("data:"):
        return src if Path(src).exists() else None
    m = re.match(r"data:image/(\w+);base64,(.*)$", src, re.S)
    if not m:
        return None
    ext = {"jpeg": "jpg"}.get(m.group(1).lower(), m.group(1).lower())
    TMP.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="img-", suffix="." + ext, dir=str(TMP))
    with os.fdopen(fd, "wb") as f:
        f.write(base64.b64decode(m.group(2)))
    return name


def chat(messages: list, json_mode: bool = False, max_tokens: int = 1500, timeout: float = 180,
         images: list | None = None, model: str | None = None, effort: str | None = None) -> tuple[str, dict]:
    """Один ответ ChatGPT по подписке на переписку в формате OpenAI. → (текст, usage)."""
    system, lines, pics = [], [], []
    for m in messages or []:
        t, ims = _part_text(m.get("content"))
        pics += ims
        role = m.get("role")
        if role == "system":
            system.append(t)
        elif role == "assistant":
            lines.append("Ассистент: " + t)
        else:
            lines.append("Пользователь: " + t)
    pics += [str(x) for x in images or []]
    files = [f for f in (_save_image(x) for x in pics) if f]
    prompt = ""
    if system:
        prompt += "[Инструкции]\n" + "\n\n".join(system) + "\n\n"
    prompt += CHAT_RULES + "\n\n"
    if len(lines) > 1:
        prompt += "[Переписка до сих пор]\n" + "\n".join(lines[:-1]) + "\n\n[Последнее сообщение — ответь на него]\n"
    prompt += (lines[-1].split(": ", 1)[-1] if lines else "")
    if files:
        prompt += f"\n\n(К сообщению приложено изображений: {len(files)}.)"
    if json_mode:
        prompt += "\n\nОтветь ТОЛЬКО одним JSON-объектом, без пояснений и без ```."
    if max_tokens and max_tokens < 1200:
        prompt += "\n\nОтвечай коротко."
    try:
        text, usage, _ = run(prompt, sandbox="read-only", model=model, effort=effort or "low", images=files,
                             timeout=timeout)
    finally:
        for f in files:
            if str(f).startswith(str(TMP)):
                try:
                    os.unlink(f)
                except OSError:
                    pass
    if not text:
        raise AIError("ChatGPT вернул пустой ответ")
    if json_mode:
        s, e = text.find("{"), text.rfind("}")
        if s >= 0 and e > s:
            text = text[s:e + 1]
    _LAST.update(error="", at=time.time())
    return text, usage


def ask(system: str, user: str, json_mode: bool = False, timeout: float = 180, **kw) -> str:
    return chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                json_mode=json_mode, timeout=timeout, **kw)[0]


# ------------------------------------------------------------------ агент (задачи на компьютере)
def mcp_args(servers: dict) -> list[str]:
    """MCP-серверы Джарвиса → -c mcp_servers.<имя>.command=… для codex (значения — JSON = TOML-совместимо)."""
    out = []
    for name, s in (servers or {}).items():
        if not s.get("command"):
            continue                                  # http-серверы (Context7) codex описывает иначе — пропускаем
        out += ["-c", f"mcp_servers.{name}.command={json.dumps(str(s['command']))}"]
        out += ["-c", f"mcp_servers.{name}.args={json.dumps([str(a) for a in s.get('args') or []])}"]
        for k, v in (s.get("env") or {}).items():
            out += ["-c", f"mcp_servers.{name}.env.{k}={json.dumps(str(v))}"]
    return out


def run_agent(job: dict, system_prompt: str, task: str, lf, limit: float, on_step=None, cwd: Path | None = None,
              servers: dict | None = None, model: str | None = None, effort: str | None = None,
              persist: bool = False, resume: str = "") -> str:
    """Задача агента целиком (полный доступ к компьютеру). Шаги — в job['steps'] и on_step; итог — текст."""
    prompt = ("[Твоя роль и правила — соблюдай их]\n" + system_prompt + "\n\n[Задача пользователя]\n" + task)
    if resume:                                   # роль и правила сеанс уже помнит
        prompt = task

    def ev_cb(ev):
        if job.get("stopped"):
            kill_tree(job.get("proc"))
            return
        if ev.get("type") == "thread.started" and persist:
            import agent_threads
            agent_threads.set_session(job.get("thread"), "chatgpt_sub", str(ev.get("thread_id") or ""))
        s = step_text(ev)
        it = _items(ev)
        if (it.get("type") or "") == "todo_list":           # 20.12: план Codex → этапы в окне «Работа агента»
            try:
                import agent
                agent.set_plan(job, [{"text": x.get("text"), "status": "completed" if x.get("completed") else "pending"}
                                     for x in it.get("items") or [] if isinstance(x, dict)], auto_current=True)
            except Exception:  # noqa: BLE001
                pass
            return
        if ev.get("type") == "item.completed" and (_items(ev).get("type") or "") == "agent_message":
            lf.write(str(_items(ev).get("text") or "").strip() + "\n")
        if ev.get("type") == "turn.completed":
            u = _usage(ev.get("usage") or {})
            lf.write(f"Токены: вход {u['prompt_tokens']}, выход {u['completion_tokens']} (по подписке не списывается)\n")
        if not s:
            return
        job["steps"].append(s)
        lf.write(s + "\n")
        print(f"[агент] {s}")
        if on_step:
            try:
                on_step(s)
            except Exception:  # noqa: BLE001
                pass

    lf.write(f"Вход Codex: аккаунт ChatGPT (подписка), прокси: {'да' if proxy() else 'нет'}\n")
    try:
        text, _, ok = run(prompt, sandbox="full", model=model, effort=effort, cwd=cwd or Path.home(),
                          timeout=limit, on_event=ev_cb, log=lf, job=job, extra=mcp_args(servers or {}),
                          persist=persist, resume=resume)
    except AIError as e:
        job["ok"] = False
        return f"Агент ChatGPT не справился: {e}"
    if job.get("stopped"):
        job["ok"] = False
        return "Агент остановлен пользователем."
    if not ok:
        job["ok"] = False
    return text or "Готово."
