"""Silero TTS — живой русский голос без интернета, прямо на этом компьютере.

Ставится сам, один раз (≈ 1 ГБ на диске, нужен интернет только для установки):
  1) uv — установщик Python (в окружение Джарвиса);
  2) отдельный Python 3.12 и PyTorch для процессора → data/silero/venv;
  3) модель голоса v5_ru (≈ 140 МБ, если нет — v4_ru) → data/silero/models.
Озвучка идёт в отдельном процессе (silero_worker.py): Джарвис не тяжелеет, а модель держится в памяти,
поэтому фраза готова за доли секунды. Ход установки — data/silero/install.log.
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIR = ROOT / "data" / "silero"
VENV = DIR / "venv"
MODELS = DIR / "models"
OUT = DIR / "out"
LOG = DIR / "install.log"
WORKER = ROOT / "silero_worker.py"
MODEL_URLS = [("v5_ru", "https://models.silero.ai/models/tts/ru/v5_ru.pt"),
              ("v4_ru", "https://models.silero.ai/models/tts/ru/v4_ru.pt")]
VPN_PROXY = "http://127.0.0.1:12334"           # локальный VPN-прокси — если напрямую не скачивается
SPEAKERS = {"eugene": "Евгений", "aidar": "Айдар", "xenia": "Ксения", "kseniya": "Ксения (другая)",
            "baya": "Бая"}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

STATE = {"status": "none", "msg": "", "version": "", "speakers": []}
_install_lock = threading.Lock()
_req_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_ids = 0


def _log(msg: str):
    STATE["msg"] = msg
    print(f"[Silero] {msg}")
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def _py() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _host_python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    return str(exe)


def _vpn_up() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 12334), timeout=0.5):
            return True
    except OSError:
        return False


def _run(cmd: list[str], timeout: int = 1800, proxy: bool = False) -> bool:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["UV_HTTP_TIMEOUT"] = "300"
    if proxy:
        env["HTTPS_PROXY"] = env["HTTP_PROXY"] = VPN_PROXY
    else:
        for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            env.pop(k, None)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, creationflags=NOWIN)
    except Exception as e:  # noqa: BLE001
        _log(f"  ошибка запуска {cmd[2:5]}: {e}")
        return False
    tail = (r.stdout + r.stderr).strip()[-600:]
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"$ {' '.join(cmd)}\n  код {r.returncode}\n  {tail}\n")
    return r.returncode == 0


def _run2(cmd: list[str], timeout: int = 1800) -> bool:
    """Сначала напрямую, не вышло — через VPN."""
    return _run(cmd, timeout) or (_vpn_up() and _run(cmd, timeout, proxy=True))


def _model_path() -> Path | None:
    for name, _ in MODEL_URLS:
        p = MODELS / f"{name}.pt"
        if p.exists() and p.stat().st_size > 10_000_000:
            return p
    return None


def _torch_ok() -> bool:
    if not _py().exists():
        return False
    return (VENV / ".torch_ok").exists()


def installed() -> bool:
    return _torch_ok() and _model_path() is not None and WORKER.exists()


def _download_model() -> bool:
    import httpx
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, url in MODEL_URLS:
        for proxy in (None, VPN_PROXY):
            if proxy and not _vpn_up():
                continue
            part = MODELS / f"{name}.pt.part"
            try:
                _log(f"скачиваю модель голоса {name} (≈140 МБ){' через VPN' if proxy else ''}…")
                kw = dict(trust_env=False, follow_redirects=True, timeout=httpx.Timeout(60, read=120))
                try:
                    client = httpx.Client(proxy=proxy, **kw)
                except TypeError:                               # старый httpx
                    client = httpx.Client(proxies=proxy, **kw)
                with client as c:
                    with c.stream("GET", url) as r:
                        if r.status_code != 200:
                            _log(f"  {name}: ответ {r.status_code}")
                            continue
                        with open(part, "wb") as f:
                            for chunk in r.iter_bytes(1 << 20):
                                f.write(chunk)
                if part.stat().st_size < 10_000_000:
                    _log(f"  {name}: файл слишком маленький — пропускаю")
                    part.unlink(missing_ok=True)
                    continue
                part.replace(MODELS / f"{name}.pt")
                _log(f"модель {name} скачана")
                return True
            except Exception as e:  # noqa: BLE001
                _log(f"  {name}: не скачалась ({type(e).__name__}: {str(e)[:120]})")
                part.unlink(missing_ok=True)
    return False


def _install_torch() -> bool:
    host = _host_python()
    _log("ставлю установщик uv…")
    if not _run2([host, "-m", "pip", "install", "-q", "--disable-pip-version-check", "uv"], 600):
        _log("uv не установился — подробности в data/silero/install.log")
        return False
    uv = [host, "-m", "uv"]
    made = False
    for ver in ("3.12", "3.11", "3.13"):
        _log(f"готовлю отдельный Python {ver} для голоса…")
        if _run2(uv + ["python", "install", ver], 900) and \
                _run2(uv + ["venv", "--clear", "--python", ver, str(VENV)], 300):
            made = True
            break
    if not made:
        _log("отдельный Python не скачался — пробую на Python Джарвиса")
        if not _run(uv + ["venv", "--clear", "--python", host, str(VENV)], 300):
            return False
    _log("скачиваю PyTorch для процессора (≈200 МБ, несколько минут)…")
    ok = _run2(uv + ["pip", "install", "--python", str(_py()), "torch", "numpy", "scipy"], 2400) or \
        _run2(uv + ["pip", "install", "--python", str(_py()), "torch", "numpy",
                    "--index-url", "https://download.pytorch.org/whl/cpu"], 2400)
    if not ok:
        _log("PyTorch не установился — подробности в data/silero/install.log")
        return False
    if not _run([str(_py()), "-c", "import torch; print(torch.__version__)"], 300):
        _log("PyTorch установился, но не запускается — подробности в data/silero/install.log")
        return False
    (VENV / ".torch_ok").write_text(time.strftime("%Y-%m-%d"), encoding="utf-8")
    _log("PyTorch готов")
    return True


def install():
    """Поставить всё, что нужно, и запустить голос. Безопасно вызывать сколько угодно раз."""
    if os.name != "nt":
        return
    if not _install_lock.acquire(blocking=False):
        return
    try:
        if _proc and _proc.poll() is None and STATE["status"] == "ready":
            return
        STATE["status"] = "installing"
        if not _torch_ok() and not _install_torch():
            STATE["status"] = "error"
            return
        if _model_path() is None and not _download_model():
            STATE["status"] = "error"
            _log("модель голоса не скачалась — проверьте интернет и нажмите «Прослушать» ещё раз")
            return
        for _ in range(4):
            if start_worker():
                break
            miss = re.search(r"No module named '([\w.]+)'", STATE["msg"] or "")
            if not miss:
                break
            pkg = miss.group(1).split(".")[0]
            pkg = {"yaml": "pyyaml", "sklearn": "scikit-learn", "PIL": "pillow"}.get(pkg, pkg)
            _log(f"доставляю компонент {pkg}…")
            if not _run2([_host_python(), "-m", "uv", "pip", "install", "--python", str(_py()), pkg], 1200):
                _log(f"компонент {pkg} не установился — подробности в data/silero/install.log")
                STATE["status"] = "error"
                break
    finally:
        _install_lock.release()


def start_worker() -> bool:
    global _proc
    if _proc and _proc.poll() is None:
        return STATE["status"] == "ready"
    mp = _model_path()
    if not (mp and _torch_ok()):
        return False
    STATE["status"] = "starting"
    _log("загружаю голос в память…")
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    _proc = subprocess.Popen([str(_py()), "-u", str(WORKER), str(mp)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", cwd=str(DIR), env=env, creationflags=NOWIN)
    t0 = time.time()
    while time.time() - t0 < 180:
        line = _proc.stdout.readline()
        if not line:
            break
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("ready"):
            STATE.update(status="ready", version=msg.get("version", ""), speakers=msg.get("speakers", []))
            _log(f"голос готов: {STATE['version']}, загрузка {time.time() - t0:.1f} с")
            return True
        if msg.get("ready") is False:
            _log(f"голос не запустился: {msg.get('error')}")
            break
    STATE["status"] = "error"
    try:
        _proc.kill()
    except Exception:  # noqa: BLE001
        pass
    _proc = None
    return False


def ready() -> bool:
    return STATE["status"] == "ready" and _proc is not None and _proc.poll() is None


def status_text() -> str:
    s = STATE["status"]
    if s == "ready":
        return "Silero готов"
    if s in ("installing", "starting"):
        return "Silero устанавливается: " + (STATE["msg"] or "…") + " Нажмите «Прослушать» чуть позже."
    if s == "error":
        return "Silero не установился: " + (STATE["msg"] or "см. data/silero/install.log")
    return "Silero ещё не установлен — начинаю установку (около 10 минут, нужен интернет)."


def synth(text: str, speaker: str = "eugene", rate: str = "medium", sr: int = 48000,
          timeout: float = 60) -> bytes:
    """Готовый WAV."""
    global _ids, _proc
    if not ready():
        if installed() and not _install_lock.locked():
            threading.Thread(target=install, daemon=True).start()
        raise RuntimeError("Silero ещё не готов")
    with _req_lock:
        _ids += 1
        rid = _ids
        out = OUT / f"{rid}.wav"
        req = {"id": rid, "text": text, "speaker": speaker, "rate": rate, "sr": sr, "out": str(out)}
        try:
            _proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            _proc.stdin.flush()
        except (OSError, ValueError, AttributeError) as e:
            STATE["status"] = "error"
            raise RuntimeError(f"Silero упал: {e}") from e
        result: dict = {}

        def read():
            while True:
                line = _proc.stdout.readline()
                if not line:
                    return
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if m.get("id") == rid:
                    result.update(m)
                    return
        th = threading.Thread(target=read, daemon=True)
        th.start()
        th.join(timeout)
        if th.is_alive():                    # завис — перезапускаем процесс
            try:
                _proc.kill()
            except Exception:  # noqa: BLE001
                pass
            STATE["status"] = "error"
            raise RuntimeError("Silero не успел")
        if not result.get("ok"):
            if _proc.poll() is not None:
                STATE["status"] = "error"
            raise RuntimeError(f"Silero: {result.get('error', 'нет ответа')}")
        data = out.read_bytes()
        out.unlink(missing_ok=True)
        return data


def stop():
    global _proc
    if _proc and _proc.poll() is None:
        try:
            _proc.stdin.close()
            _proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            _proc.kill()
    _proc = None
