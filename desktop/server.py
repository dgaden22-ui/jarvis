"""
J.A.R.V.I.S. — голосовой ассистент для Windows.
Запуск: start.bat (или: python server.py)
"""
from __future__ import annotations

import asyncio
import importlib.util
import inspect
import json
import os
import re
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKGROUND = "--background" in sys.argv or sys.stdout is None
if BACKGROUND:
    # Без окна (pythonw): всё, что обычно видно в чёрном окне, пишем в файл
    (ROOT / "data").mkdir(exist_ok=True)
    # Журнал не стираем при запуске: прошлые сохраняются как jarvis.log.1 … .5, чтобы после сбоя была видна причина
    _lp = ROOT / "data" / "jarvis.log"
    try:
        for _i in range(4, 0, -1):
            _old = _lp.with_name(f"jarvis.log.{_i}")
            if _old.exists():
                _old.replace(_lp.with_name(f"jarvis.log.{_i + 1}"))
        if _lp.exists() and _lp.stat().st_size:
            _lp.replace(_lp.with_name("jarvis.log.1"))
    except OSError:
        pass
    _log = open(_lp, "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

import httpx
import safe_io
from dotenv import load_dotenv
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from brain import Brain, check_cli_login
from jarvis_core import Core, UNSAFE_SCHEDULED
from fast_commands import try_fast
from speech_fixes import SpeechFixer
import agent
import attachments

load_dotenv(ROOT / "keys.env", override=True)
def _read_config() -> dict:
    """config.json; если путь Windows вписан с одиночными «\\» (C:\\Users\\…) — исправляем сами и сохраняем."""
    p = ROOT / "config.json"
    text = p.read_text(encoding="utf-8-sig")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        fixed = re.sub(r'"([A-Za-z]):[\\/]+([^"\n]*)"',
                       lambda m: '"' + m.group(1) + ":\\\\" + re.sub(r"[\\/]+", r"\\\\", m.group(2)) + '"', text)
        try:
            cfg = json.loads(fixed)
        except json.JSONDecodeError as e:
            print(f"\n[настройки] В config.json ошибка: строка {e.lineno}, позиция {e.colno}. Обычно это лишняя или "
                  "пропущенная запятая или кавычка. Можно вернуть прошлую версию из config.json.bak.\n")
            raise
        p.with_suffix(".json.bak").write_text(text, encoding="utf-8")
        p.write_text(fixed, encoding="utf-8")
        print("[настройки] Исправил путь в config.json: в путях Windows нужны двойные «\\\\» — поставил их сам.")
        return cfg


CONFIG = _read_config()
import jarvis_tz                                   # свой часовой пояс Джарвиса (config.json → timezone)
_tz_msg = jarvis_tz.apply(CONFIG)
if _tz_msg:
    print(_tz_msg)
CORE = Core(CONFIG)   # напоминания, память, голосовые события
FIXER = SpeechFixer(CONFIG)   # исправление неверно услышанных слов («ю гил» → YouGile)


# ----------------------------------------------------------------- части сервера (18.12.2026)
# server.py разрезан на части по темам, они лежат в папке server_parts. Каждая часть выполняется ЗДЕСЬ, в общем
# пространстве имён server.py, по порядку — ровно так, как раньше шёл один большой файл: CONFIG, CORE, BRAIN, CONV,
# app и все функции по-прежнему общие, из plugins и других модулей всё доступно как раньше (через __main__).
# Править нужно файл части; новый маршрут или функцию кладите в часть по теме. Порядок частей менять нельзя.
SERVER_PARTS = (
    "actions.py",          # умения: загрузка, метки [[умение: …]], выполнение действий, понятные ошибки
    "brain_tasks.py",      # мозг, поручения без пользователя, режим сна, новый разговор по времени
    "voice.py",            # весь голос: Silero, Yandex, Microsoft, Piper, ElevenLabs, кэш, потоковая речь, живой разговор
    "chat.py",             # приложение FastAPI, загрузка файлов, /api/chat, handle_text, вопрос мозгу, список разговоров
    "projects.py",         # проекты, база знаний проекта, импорт чатов Claude, /api/tts
    "dashboard.py",        # правая панель окна, умения, диктовка, самопроверка
    "browser.py",          # встроенный браузер и /ws/browser
    "home.py",             # подключение Chrome, MCP, расписания, финансов, настроения, камер; календарь; сводка; камера
    "team_settings.py",    # команда агентов, музыка, настройки, выбор голоса, раскладка окна, кнопки управления
    "look.py",             # новый вид окна: поиск Ctrl+K, прогноз для карточки погоды
    "devices.py",          # мини-шар, перезапуск, события для окна, второй ПК, телефон и его чаты
)


def _load_part(name: str):
    path = ROOT / "server_parts" / name
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), globals())


for _part in SERVER_PARTS:
    _load_part(_part)


# ----------------------------------------------------------------- start
def banner():
    port = CONFIG.get("port", 8765)
    print("=" * 60)
    print("  J.A.R.V.I.S. — голосовой ассистент")
    print("=" * 60)
    print(f"  Мозг:     {BRAIN.describe()}")
    if BRAIN.mode == "subscription":
        logged = check_cli_login(BRAIN.claude_path)
        if logged is False:
            print("  !!! Claude Code не авторизован. Откройте новое окно PowerShell,")
            print("      выполните команду  claude  и войдите в подписку Pro.")
    elif BRAIN.mode == "none":
        print("  !!! Мозг не найден: установите Claude Code (см. ИНСТРУКЦИЯ.md)")
        print("      или впишите ANTHROPIC_API_KEY в keys.env")
    print(f"  Голос:    {voice_label()}")
    print(f"  Умения:   {', '.join(PLUGINS) or 'нет'}")
    print(f"  Адрес:    http://localhost:{port}")
    print("  Чтобы выключить — закройте это окно." if not BACKGROUND else "  Работаю в фоне. Выключить — «Выключить Джарвиса.bat»")
    print("=" * 60)


def find_app_browser() -> str | None:
    """Chrome или Edge — только они распознают речь."""
    env = os.environ.get
    candidates = [
        Path(env("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(env("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(env("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        Path(env("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(env("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def open_ui(port: int):
    """Открывает шар отдельным окном-приложением (без вкладок и адресной строки)."""
    url = f"http://localhost:{port}/?auto=1"
    browser = find_app_browser() if CONFIG.get("app_window", True) else None
    if browser:
        import subprocess
        profile = Path.home() / ".jarvis" / "browser_profile"   # свой профиль: не мешает вашему браузеру
        profile.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([
            browser, f"--app={url}", f"--user-data-dir={profile}",
            "--autoplay-policy=no-user-gesture-required",   # чтобы Джарвис мог говорить сразу
            "--no-first-run", "--no-default-browser-check",
            # окно поменьше: левая панель с чатами и проектами должна быть видна целиком
            # (было 1280,820 — окно упиралось в правый край экрана и панель уходила за него)
            "--window-size=2150,1240",
            # не «усыплять» свёрнутое окно: Джарвис должен слышать и отвечать и в свёрнутом виде
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
        ])
    else:
        webbrowser.open(f"http://localhost:{port}")


def already_running(port: int) -> bool:
    import socket
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    import uvicorn

    port = int(CONFIG.get("port", 8765))
    want_ui = CONFIG.get("open_browser", True) and "--no-browser" not in sys.argv
    if already_running(port):
        # Джарвис уже работает (например, запущен при включении) — просто покажем его окно
        print("Джарвис уже запущен — открываю его окно.")
        if want_ui:
            open_ui(port)
        sys.exit(0)
    banner()
    CORE.start()
    for _mod in PLUGINS.values():            # умения с фоновой работой (напоминания календаря и т.п.)
        if hasattr(_mod, "start"):
            try:
                _mod.start(plugin_ctx())
            except Exception as e:  # noqa: BLE001
                print(f"[умения] start {getattr(_mod, 'NAME', '?')}: {e}")
    BRAIN.warmup()   # «мозг» запускается заранее, пока вы молчите
    remote_link.start({"config": CONFIG, "handle_text": handle_text, "synthesize": synthesize,
                       "dashboard": dashboard, "run_action": run_action, "plugins": PLUGINS,
                       "brain": BRAIN, "core": CORE, "restart": restart_self,
                       "summary": summary_get, "control": lambda a, arg="": control(ControlIn(action=a, arg=arg)),
                       "sleep": _sleep_command, "chats": phone_chats, "in_chat": phone_in_chat,
                       "live_start": live_start, "talks": TALKS, "voice_mime": voice_mime,
                       "strip_marks": strip_marks, "live_setup": live_setup,
                       "live_log": live_log})   # связь с приложением на телефоне
    threading.Thread(target=_auto_new_loop, daemon=True).start()   # новый разговор раз в несколько суток
    threading.Thread(target=_restart_file_loop, daemon=True, name="restart-file").start()   # data/restart.request → перезапуск
    threading.Timer(4, warm_voice_cache).start()
    threading.Timer(20, piper_install).start()      # голос без интернета — скачается один раз в фоне
    if PROVIDER == "silero" or silero_tts.installed():
        threading.Timer(3, silero_tts.install).start()   # Silero: запустить (или доустановить) в фоне
    if want_ui:
        threading.Timer(1.5, open_ui, args=(port,)).start()
    threading.Timer(3, start_mini_orb, args=(port,)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
