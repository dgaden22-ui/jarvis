"""Глаза и руки агента: снимок экрана, клик, ввод текста, клавиши, окна — в любой программе Windows.

Работает в ОТДЕЛЬНОМ процессе (tools/screen_mcp.py): Claude Code запускает его как MCP-сервер, DeepSeek/Gemini-агент
вызывает «python tools/screen_mcp.py --call имя JSON». Так настройка чёткости (DPI) не задевает самого Джарвиса.

Безопасность:
  • Enter в терминале (Termius, PowerShell, cmd, PuTTY, Windows Terminal…) — только после «Да» в окне-вопросе
    на экране: в нём видна набранная команда. Нет ответа 2 минуты — «нет».
  • Всё, что похоже на отправку, оплату, удаление, установку, выключение (по тексту, по «зачем» и по заголовку окна), —
    тоже через вопрос. Агент сам может спросить: screen_ask_user.
  • Пароли агент не печатает: если в тексте похоже на пароль/ключ — отказ (вводит пользователь сам).
"""
from __future__ import annotations

import safe_io
import base64
import ctypes
import io
import json
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "data" / "screen_state.json"           # масштаб последнего снимка и набранная строка терминала
MAX_W = 1366
ASK_SECONDS = 120

TERMINAL = re.compile(r"termius|powershell|командная строка|command prompt|cmd\.exe|windows terminal|terminal|"
                      r"putty|kitty|mobaxterm|ssh|bash|wsl|ubuntu|git bash|консоль|mintty", re.I)
RISKY = re.compile(r"(оплат|купить|куплю|заказ|подтверд|отправ|удал|стер|очист|формат|перевест|перевод|подпис|списа|"
                   r"установ|переустан|обнов|выключ|перезагр|\bpay\b|buy|checkout|purchase|\bsend\b|delete|remove|"
                   r"erase|format|install|uninstall|upgrade|update|shutdown|reboot|restart|drop\s+table|truncate|"
                   r"\brm\s|\bdel\s|rmdir|mkfs|\bdd\s|chmod\s+-r|chown\s+-r|kill\s|systemctl|docker\s+(rm|stop|compose\s+down)|"
                   r"git\s+push|reset\s+--hard)", re.I)
SECRET = re.compile(r"(парол|password|passwd|пин-?код|\bpin\b|token|api[_ -]?key|secret|seed|мнемон|фраза восстановл|"
                    r"BEGIN [A-Z ]*PRIVATE KEY)", re.I)

u32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None


def _dpi_aware():
    """Координаты в настоящих пикселях экрана (иначе на 125–150 % клики «уезжают»)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            u32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


if os.name == "nt":                               # DPI включается в call() — только в отдельном процессе экрана
    u32.GetForegroundWindow.restype = wintypes.HWND
    for _fn in ("GetWindowTextLengthW", "IsWindowVisible", "IsIconic", "ShowWindow", "SetForegroundWindow"):
        getattr(u32, _fn).argtypes = [wintypes.HWND] + ([ctypes.c_int] if _fn == "ShowWindow" else [])
    u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]


# ------------------------------------------------------------------ состояние между вызовами
def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(**kw):
    st = _state()
    st.update(kw)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(STATE, json.dumps(st, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------ окна
def _title(h) -> str:
    n = u32.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, buf, n + 1)
    return buf.value


def _rect(h) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _windows() -> list[tuple[int, str, tuple]]:
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u32.IsWindowVisible(h) and not u32.IsIconic(h):
            t = _title(h).strip()
            l, tp, r, b = _rect(h)
            if t and r - l > 80 and b - tp > 60 and t not in ("Program Manager",):
                out.append((h, t, (l, tp, r, b)))
        return True
    u32.EnumWindows(cb, 0)
    return out


def _find(title: str):
    t = (title or "").strip().lower()
    if not t:
        return None
    ws = _windows()
    hit = next((w for w in ws if w[1].lower() == t), None) or next((w for w in ws if t in w[1].lower()), None)
    if hit:
        return hit
    # 13.12: умный поиск (свёрнутые окна, «телеграм» → Telegram, «себя» → окно Джарвиса) — разворачиваем и берём его
    import win_control
    found = win_control.find(title)
    if not found:
        return None
    win_control.act("show", title)
    time.sleep(0.3)
    h = found[0].hwnd
    return next((w for w in _windows() if w[0] == h), None)


def _front_title() -> str:
    return _title(u32.GetForegroundWindow())


def _focus(h) -> bool:
    if u32.IsIconic(h):
        u32.ShowWindow(h, 9)                       # SW_RESTORE
    _key_raw(0x12, False)                          # «Alt» снимает запрет Windows на смену активного окна
    _key_raw(0x12, True)
    u32.SetForegroundWindow(h)
    time.sleep(0.25)
    return u32.GetForegroundWindow() == h


# ------------------------------------------------------------------ ввод (SendInput)
class _KI(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _HI(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI), ("hi", _HI)]


class _IN(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _send(*inputs):
    arr = (_IN * len(inputs))(*inputs)
    u32.SendInput(len(inputs), arr, ctypes.sizeof(_IN))


def _key_raw(vk: int, up: bool):
    ext = vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B)
    _send(_IN(1, _U(ki=_KI(vk, 0, (2 if up else 0) | (1 if ext else 0), 0, 0))))


def _uni(ch: str):
    data = ch.encode("utf-16-le")
    for i in range(0, len(data), 2):
        code = int.from_bytes(data[i:i + 2], "little")
        _send(_IN(1, _U(ki=_KI(0, code, 4, 0, 0))), _IN(1, _U(ki=_KI(0, code, 4 | 2, 0, 0))))


VK = {"enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "backspace": 0x08, "space": 0x20,
      "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
      "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "ctrl": 0x11, "control": 0x11, "shift": 0x10,
      "alt": 0x12, "win": 0x5B, **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def _vk(name: str) -> int:
    n = name.strip().lower()
    if n in VK:
        return VK[n]
    if len(n) == 1 and n.isascii() and n.isalnum():
        return ord(n.upper())
    raise ValueError(f"не знаю клавишу «{name}»")


# ------------------------------------------------------------------ вопрос пользователю
def ask(question: str) -> bool:
    """Окно «Да/Нет» поверх всех окон. Нет ответа ASK_SECONDS — значит «нет»."""
    MB_YESNO, MB_ICONQUESTION, MB_TOPMOST, MB_SETFOREGROUND, IDYES = 0x4, 0x20, 0x40000, 0x10000, 6
    flags = MB_YESNO | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND
    text = question.strip()[:1500] + f"\n\n(Нет ответа {ASK_SECONDS // 60} мин — будет «Нет».)"
    oc = _oc()
    if oc:
        oc.hold(True)                          # ответ мышью в этом окне — не пауза агента
    try:
        return _ask_box(text, flags, IDYES)
    finally:
        if oc:
            oc.hold(False)


def _ask_box(text: str, flags: int, IDYES: int) -> bool:
    try:
        fn = u32.MessageBoxTimeoutW
        fn.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT, wintypes.WORD, wintypes.DWORD]
        r = fn(None, text, "Джарвис — агент просит разрешения", flags, 0, ASK_SECONDS * 1000)
    except AttributeError:
        r = u32.MessageBoxW(None, text, "Джарвис — агент просит разрешения", flags)
    return r == IDYES


def _need_ok(what: str, *texts: str) -> str | None:
    """None — можно; иначе причина отказа (пользователь сказал «нет»)."""
    joined = " ".join(t for t in texts if t)
    if RISKY.search(joined):
        if not ask(f"Агент хочет: {what}\n\nОкно: {_front_title()[:120]}\n\nРазрешить?"):
            return "Пользователь не разрешил это действие (или не ответил). Не повторяй его без нового разрешения."
    return None


# ------------------------------------------------------------------ слой поверх экрана и экстренная пауза (18.12)
def _oc():
    try:
        import overlay_client
        return overlay_client
    except Exception:  # noqa: BLE001
        return None


PAUSE_WAIT = 150                                  # сколько секунд действие ждёт, пока пользователь работает сам


def _guard(action: str, coords: bool = False) -> tuple[str | None, str]:
    """Перед каждым действием агента: плашка «Джарвис работает на экране» и охрана мыши/клавиатуры (overlay.py).
    Пользователь двинул мышью или нажал Esc — пауза: ждём, пока он нажмёт «Продолжить» (до PAUSE_WAIT с).
    Возвращает (отказ или None, примечание для агента)."""
    oc = _oc()
    if not oc:
        return None, ""
    try:
        st = oc.agent_active(action, inject_ms=900)
    except Exception:  # noqa: BLE001
        return None, ""
    if not st or not st.get("paused"):
        return (_STOPPED if st and st.get("stopped") else None), ""
    end = time.time() + PAUSE_WAIT
    while time.time() < end:
        time.sleep(0.5)
        st = oc.status()
        if not st or st.get("stopped") or not st.get("paused"):
            break
    if st and st.get("stopped"):
        return _STOPPED, ""
    if st and st.get("paused"):
        return ("Пользователь сейчас сам работает за компьютером (он двинул мышью или нажал клавишу — агент на "
                f"паузе уже {PAUSE_WAIT // 60} мин). Не трогай экран. Повтори это действие позже — оно снова подождёт, "
                "или закончи то, что можно без экрана, и отчитайся."), ""
    oc.agent_active(action, inject_ms=900)
    if coords:                                    # за время паузы экран мог измениться — старые координаты неверны
        return ("Была пауза: пользователь сам работал мышью, экран мог измениться. Действие НЕ выполнено. "
                "Сделай screen_look заново и повтори по новому снимку."), ""
    return None, " (До этого была пауза — пользователь сам работал за компьютером; проверь экран: screen_look.)"


_STOPPED = ("Пользователь ОСТАНОВИЛ агента кнопкой на экране. Больше ничего не делай на экране; коротко отчитайся, "
            "что успел сделать.")


def _show(items: list, seconds: float = 1.5):
    oc = _oc()
    if oc:
        try:
            oc.show(items, seconds=seconds)
        except Exception:  # noqa: BLE001
            pass


def _virt() -> tuple[int, int, int, int]:
    return u32.GetSystemMetrics(76), u32.GetSystemMetrics(77), u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)


def _move(x: int, y: int):
    """Курсор в точку через SendInput (Windows помечает это как действие программы, а не пользователя — охрана
    паузы его не считает; SetCursorPos так не помечается)."""
    vx, vy, vw, vh = _virt()
    ax = int((x - vx) * 65535 / max(1, vw - 1))
    ay = int((y - vy) * 65535 / max(1, vh - 1))
    _send(_IN(0, _U(mi=_MI(ax, ay, 0, 0x0001 | 0x8000 | 0x4000, 0, 0))))   # MOVE | ABSOLUTE | VIRTUALDESK
    time.sleep(0.03)
    if os.name == "nt":
        pt = wintypes.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        if abs(pt.x - x) > 2 or abs(pt.y - y) > 2:
            u32.SetCursorPos(x, y)


# ------------------------------------------------------------------ быстрый снимок (dxcam, 18.12)
_DXCAM = None


def _grab(bbox):
    """Снимок через dxcam (Desktop Duplication: прямо из видеопамяти, ~10 мс) — для основного монитора;
    не установлен, другой монитор или ошибка — через Pillow ImageGrab, как раньше."""
    global _DXCAM
    from PIL import Image, ImageGrab
    try:
        import dxcam
        if _DXCAM is None:
            _DXCAM = dxcam.create(output_color="RGB")
        cam = _DXCAM
        if cam is not None:
            W, H = cam.width, cam.height
            reg = None
            if bbox:
                l, t, r, b = max(0, bbox[0]), max(0, bbox[1]), min(W, bbox[2]), min(H, bbox[3])
                if r - l >= 50 and b - t >= 50 and bbox[0] < W and bbox[1] < H:
                    reg = (l, t, r, b)
                else:
                    raise ValueError("окно не на основном мониторе")
            frame = None
            for _ in range(3):
                frame = cam.grab(region=reg) if reg else cam.grab()
                if frame is not None:
                    break
                time.sleep(0.05)
            if frame is not None:
                img = Image.fromarray(frame)
                return img, (reg[0], reg[1]) if reg else (0, 0)
    except Exception:  # noqa: BLE001
        pass
    img = ImageGrab.grab(bbox=bbox)
    return img, ((bbox[0], bbox[1]) if bbox else (0, 0))


# ------------------------------------------------------------------ инструменты
def look(window: str = "") -> dict:
    oc = _oc()
    if oc:
        try:
            oc.agent_active("смотрю на экран")
        except Exception:  # noqa: BLE001
            pass
    bbox, label = None, "весь экран"
    if window:
        w = _find(window)
        if not w:
            return {"text": f"Окно «{window}» не найдено. Открытые окна:\n" + windows()["text"]}
        _focus(w[0])
        l, t, r, b = w[2]
        bbox, label = (max(l, 0), max(t, 0), r, b), f"окно «{w[1]}»"
    oc = _oc()
    if oc:
        with oc.capture():                     # рамки и плашка слоя не должны попасть в снимок
            img, (ox, oy) = _grab(bbox)
    else:
        img, (ox, oy) = _grab(bbox)
    s = min(1.0, MAX_W / img.width)
    if s < 1:
        img = img.resize((int(img.width * s), int(img.height * s)))
    _save(ox=ox, oy=oy, scale=s)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=70)
    return {"text": f"Снимок: {label}, {img.width}×{img.height}. Координаты для screen_click — в пикселях ЭТОГО снимка. "
                    f"Активное окно: «{_front_title()[:100]}».",
            "image": base64.b64encode(buf.getvalue()).decode("ascii")}


def windows() -> dict:
    import win_control                       # 13.12: и свёрнутые окна, с программой и состоянием
    return {"text": win_control.listing(limit=40)}


def focus(title: str) -> dict:
    import win_control
    ok, msg = win_control.act("show", title)
    return {"text": msg, "error": not ok}


def window(action: str, target: str = "") -> dict:
    import win_control
    note = ""
    if win_control.ACTIONS.get(action.lower()) != "list":
        deny, note = _guard(f"окно {target or ''}".strip())
        if deny:
            return {"text": deny}
    if win_control.ACTIONS.get(action.lower()) == "close":
        deny = _need_ok(f"закрыть окно «{target or _front_title()}»", "закрыть")
        if deny:
            return {"text": deny}
    ok, msg = win_control.act(action, target)
    return {"text": msg + note, "error": not ok}


def ui(window_: str = "") -> dict:
    import win_control
    ok, msg = win_control.ui_list(window_)
    return {"text": msg, "error": not ok}


def press(name: str, window_: str = "", why: str = "") -> dict:
    deny, note = _guard(f"нажимаю «{name[:40]}»")
    if deny:
        return {"text": deny}
    deny = _need_ok(f"нажать «{name}»: {why or '(без пояснения)'}", name, why)
    if deny:
        return {"text": deny}
    import win_control
    ok, msg = win_control.ui_press(name, window_)
    if win_control.LAST_PRESS_RECT:               # показать пользователю, что именно нажато
        _show([{"type": "box", "rect": win_control.LAST_PRESS_RECT, "arrow": False}], 1.5)
    if not ok and "нет элемента" in msg:
        msg += " Если кнопка видна на экране — найди её надпись через screen_parse и нажми screen_click."
    return {"text": msg + note + ("" if not ok else " Проверь результат: screen_look или screen_ui."), "error": not ok}


def click(x: float, y: float, button: str = "left", double: bool = False, why: str = "") -> dict:
    deny, _ = _guard((why or "щёлкаю мышью")[:60], coords=True)
    if deny:
        return {"text": deny}
    deny = _need_ok(f"нажать мышью: {why or '(без пояснения)'}", why)
    if deny:
        return {"text": deny}
    st = _state()
    s = float(st.get("scale") or 1)
    rx, ry = int(st.get("ox", 0) + float(x) / s), int(st.get("oy", 0) + float(y) / s)
    _show([{"type": "dot", "at": [rx, ry]}], 1.2)   # кружок: куда сейчас нажмёт агент
    time.sleep(0.25)
    _move(rx, ry)
    time.sleep(0.05)
    down, up = (0x0008, 0x0010) if button == "right" else (0x0002, 0x0004)
    for _ in range(2 if double else 1):
        _send(_IN(0, _U(mi=_MI(0, 0, 0, down, 0, 0))), _IN(0, _U(mi=_MI(0, 0, 0, up, 0, 0))))
        time.sleep(0.08)
    time.sleep(0.3)
    return {"text": f"Нажал {'дважды ' if double else ''}{'правой' if button == 'right' else 'левой'} в ({rx}, {ry}). "
                    "Посмотри результат: screen_look."}


def type_text(text: str, why: str = "") -> dict:
    text = str(text or "")
    if "\n" in text or "\r" in text:
        return {"text": "Переводы строк в screen_type нельзя: набери строку, потом screen_key «enter» отдельно."}
    if SECRET.search(text) or SECRET.search(why or ""):
        return {"text": "Пароли, ключи и токены агент не вводит — попроси пользователя ввести их самому."}
    deny, note = _guard("печатаю текст")
    if deny:
        return {"text": deny}
    term = bool(TERMINAL.search(_front_title()))
    if not term:                                     # в терминале спросим один раз — перед Enter, с видом всей команды
        deny = _need_ok(f"напечатать «{text[:300]}» ({why or 'без пояснения'})", text, why)
        if deny:
            return {"text": deny}
    for ch in text:
        _uni(ch)
        time.sleep(0.004)
    if term:
        _save(line=(_state().get("line", "") + text)[-2000:])
    return {"text": f"Напечатал {len(text)} символов в окно «{_front_title()[:80]}». Enter не нажат.{note}"}


def key(keys: str, why: str = "") -> dict:
    parts = [p for p in re.split(r"\s*\+\s*", str(keys or "").strip()) if p]
    if not parts:
        return {"text": "Не указана клавиша."}
    try:
        vks = [_vk(p) for p in parts]
    except ValueError as e:
        return {"text": str(e)}
    deny, note = _guard(f"жму {keys[:20]}")
    if deny:
        return {"text": deny}
    front = _front_title()
    if vks[-1] == 0x0D and TERMINAL.search(front):
        line = _state().get("line", "").strip() or "(не знаю, что набрано — посмотри снимок)"
        if not ask(f"Агент хочет выполнить в терминале «{front[:80]}» команду:\n\n{line[:1200]}\n\n"
                   f"Зачем: {why or '(не пояснил)'}\n\nВыполнить?"):
            return {"text": "Пользователь не разрешил выполнить команду (или не ответил). Enter не нажат."}
        _save(line="")
    else:
        deny = _need_ok(f"нажать {keys} ({why or 'без пояснения'})", why)
        if deny:
            return {"text": deny}
    for v in vks:
        _key_raw(v, False)
    for v in reversed(vks):
        _key_raw(v, True)
    time.sleep(0.3)
    return {"text": f"Нажал {keys}.{note}"}


def scroll(x: float, y: float, amount: int = -3) -> dict:
    deny, _ = _guard("прокручиваю", coords=True)
    if deny:
        return {"text": deny}
    st = _state()
    s = float(st.get("scale") or 1)
    _move(int(st.get("ox", 0) + float(x) / s), int(st.get("oy", 0) + float(y) / s))
    _send(_IN(0, _U(mi=_MI(0, 0, ctypes.c_uint32(int(amount) * 120).value, 0x0800, 0, 0))))
    time.sleep(0.2)
    return {"text": f"Прокрутил на {amount} (минус — вниз)."}


def show_on_screen(target: str = "", window_: str = "", x=None, y=None, w=None, h=None, label: str = "",
                   seconds: float = 10, clear: bool = False, vision_only: bool = False) -> dict:
    """Показать пользователю место на экране: рамка + стрелка + подпись поверх всех окон (клики проходят насквозь).
    target — название кнопки/поля/пункта (ищется через UI Automation в окне window_); или x, y (w, h) — точка или
    область последнего снимка screen_look."""
    oc = _oc()
    if not oc:
        return {"text": "Слой подсветки недоступен.", "error": True}
    if clear:
        oc.clear()
        return {"text": "Убрал подсветку с экрана."}
    seconds = max(2.0, min(float(seconds or 10), 120.0))
    if target:
        import win_control
        win = None if window_ else win_control.behind_jarvis()
        if vision_only:                           # проверка зрения без UI Automation
            ok, msg, hits = False, "(только зрение)", []
        else:
            ok, msg, hits = win_control.ui_find(target, window_, win=win)
        if not ok and "Не нашёл окно" not in msg:
            # 18.12, этап 2: UI Automation не видит — ищем по снимку локальным зрением (текст на экране)
            found = _vision_find(target, win or win_control._target(window_))
            if found.get("hits"):
                hit = found["hits"][0]
                if not oc.show([{"type": "box", "rect": hit["rect"], "label": label or hit["text"]}], seconds):
                    return {"text": "Не смог показать подсветку (слой поверх экрана не запустился).", "error": True}
                _remember(hit["rect"], hit["text"], "vision", found.get("win"))
                return {"text": f"Нашёл по снимку экрана «{hit['text']}». Показал рамкой и стрелкой на {int(seconds)} с. "
                                "Нажать её — «нажми на неё»."}
            msg += f" По снимку тоже не нашёл: {found.get('why')}."
        if not ok:
            return {"text": msg + " Можно показать по снимку: screen_look, потом screen_show с x, y.", "error": True}
        hit = hits[0]
        if not oc.show([{"type": "box", "rect": hit["rect"], "label": label or hit["name"]}], seconds):
            return {"text": "Не смог показать подсветку (слой поверх экрана не запустился).", "error": True}
        _remember(hit["rect"], hit["name"], "uia", win or win_control._target(window_))
        more = ""
        if len(hits) > 1 and hits[1]["score"] >= hit["score"] - 0.05:
            more = " Похожие: " + ", ".join(f"«{x['name']}»" for x in hits[1:4]) + "."
        return {"text": f"{msg} Показал рамкой и стрелкой на {int(seconds)} с.{more}"}
    if x is None or y is None:
        return {"text": "Скажи, что показать: target (название) или x, y со снимка.", "error": True}
    st = _state()
    k = float(st.get("scale") or 1)
    px, py = int(st.get("ox", 0) + float(x) / k), int(st.get("oy", 0) + float(y) / k)
    if w and h:
        item = {"type": "box", "rect": [px, py, int(px + float(w) / k), int(py + float(h) / k)], "label": label}
    else:
        item = {"type": "dot", "at": [px, py], "label": label, "arrow": True}
    if not oc.show([item], seconds):
        return {"text": "Не смог показать подсветку (слой поверх экрана не запустился).", "error": True}
    _remember(item.get("rect") or [px - 6, py - 6, px + 6, py + 6], label or "это место", "xy", None)
    return {"text": f"Показал на экране ({px}, {py}) на {int(seconds)} с."}


# ------------------------------------------------------------------ зрение: текст и значки по снимку (18.12, этап 2)
def _win_rect(w) -> tuple | None:
    if w is None:
        return None
    r = wintypes.RECT()
    u32.GetWindowRect(w.hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _vision_snap(bbox) -> tuple[Path, int, int, object]:
    """Снимок в полном разрешении (зрению нужен мелкий шрифт) → data/vision/snap.png."""
    oc = _oc()
    if oc:
        with oc.capture():
            img, (ox, oy) = _grab(bbox)
    else:
        img, (ox, oy) = _grab(bbox)
    p = ROOT / "data" / "vision" / "snap.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(p, "PNG", compress_level=1)
    return p, ox, oy, img


def _vision_find(target: str, win) -> dict:
    try:
        import vision_client as vc
    except Exception:  # noqa: BLE001
        return {"why": "зрение не подключено"}
    bbox = _win_rect(win)
    if bbox:
        bbox = (max(bbox[0], 0), max(bbox[1], 0), bbox[2], bbox[3])
    p, ox, oy, _ = _vision_snap(bbox)
    res = vc.parse(p, icons=False)
    if res is None:
        return {"why": vc.why_not()}
    hits = vc.find_text(res, target)
    if not hits or hits[0]["score"] < 0.6:
        seen = ", ".join(f"«{t['text']}»" for t in (res.get("texts") or [])[:25])
        return {"why": "такого текста на экране нет" + (f"; видно: {seen}" if seen else "")}
    for h in hits:
        l, t, r, b = h["box"]
        h["rect"] = [ox + l - 4, oy + t - 3, ox + r + 4, oy + b + 3]
    return {"hits": hits, "win": win}


def parse_screen(window_: str = "", icons: bool = True) -> dict:
    """Все надписи и значки на экране/в окне с координатами в пикселях снимка (как у screen_look) + картинка
    с номерами. Для окон, где screen_ui ничего не видит: браузер, картинки, удалённый стол, игры."""
    try:
        import vision_client as vc
    except Exception:  # noqa: BLE001
        return {"text": "Зрение не подключено.", "error": True}
    oc = _oc()
    if oc:
        try:
            oc.agent_active("разглядываю экран")
        except Exception:  # noqa: BLE001
            pass
    bbox, label = None, "весь экран"
    if window_:
        w = _find(window_)
        if not w:
            return {"text": f"Окно «{window_}» не найдено. Открытые окна:\n" + windows()["text"], "error": True}
        _focus(w[0])
        l, t, r, b = w[2]
        bbox, label = (max(l, 0), max(t, 0), r, b), f"окно «{w[1]}»"
    p, ox, oy, img = _vision_snap(bbox)
    res = vc.parse(p, icons=icons)
    if res is None:
        return {"text": f"Не получилось: {vc.why_not()}. Пока используй screen_look.", "error": True}
    s = min(1.0, MAX_W / img.width)
    _save(ox=ox, oy=oy, scale=s)                  # координаты ниже — как у screen_look (для screen_click/screen_show)

    def sc(b):
        return [int(b[0] * s), int(b[1] * s), int((b[2] - b[0]) * s), int((b[3] - b[1]) * s)]

    from PIL import ImageDraw
    view = img.convert("RGB").resize((int(img.width * s), int(img.height * s))) if s < 1 else img.convert("RGB")
    d = ImageDraw.Draw(view)
    lines, n = [], 0
    # 1–2 «буквы» без цифр — обычно это значок, который распознавание приняло за букву (×, <, ф) — в значки
    junk = [tx for tx in res.get("texts") or [] if len(tx["text"].strip()) <= 2 and not tx["text"].strip().isdigit()]
    res["texts"] = [tx for tx in res.get("texts") or [] if tx not in junk]
    res["icons"] = (res.get("icons") or []) + [{"box": tx["box"], "score": 0.5} for tx in junk]
    for tx in res.get("texts") or []:
        n += 1
        x, y, w_, h_ = sc(tx["box"])
        lines.append(f"{n}. «{tx['text']}» x={x} y={y} w={w_} h={h_}")
        d.rectangle([x, y, x + w_, y + h_], outline=(0, 160, 255), width=1)
    icon_lines, used = [], []
    for ic in res.get("icons") or []:
        b = ic["box"]
        if any(max(0, min(b[2], u[2]) - max(b[0], u[0])) * max(0, min(b[3], u[3]) - max(b[1], u[1]))
               > 0.5 * (b[2] - b[0]) * (b[3] - b[1]) for u in used):
            continue                                  # тот же значок уже есть
        used.append(b)
        x, y, w_, h_ = sc(ic["box"])
        inside = any(tx["box"][0] <= ic["box"][0] + 2 and tx["box"][2] >= ic["box"][2] - 2 and
                     tx["box"][1] <= ic["box"][1] + 2 and tx["box"][3] >= ic["box"][3] - 2 for tx in res.get("texts") or [])
        if inside:
            continue                                  # это сама надпись — уже есть выше
        n += 1
        icon_lines.append(f"{n}. [значок] x={x} y={y} w={w_} h={h_}")
        d.rectangle([x, y, x + w_, y + h_], outline=(255, 122, 0), width=2)
        d.text((x + 1, max(0, y - 11)), str(n), fill=(255, 60, 0))
    buf = io.BytesIO()
    view.save(buf, "JPEG", quality=72)
    ms = res.get("ms") or {}
    head = (f"Зрение: {label}, снимок {view.width}×{view.height} ({res.get('device')}, текст {ms.get('text', '?')} мс"
            + (f", значки {ms.get('icons')} мс" if "icons" in ms else "") + "). Координаты — в пикселях этого снимка, "
            "центр элемента = x + w/2, y + h/2: для screen_click и screen_show. Голубые рамки — текст, оранжевые с "
            "номером — значки без подписи (что это — смотри на картинке).")
    body = "\n".join(lines[:250]) + ("\n" + "\n".join(icon_lines[:150]) if icon_lines else "")
    return {"text": head + "\n" + (body or "(ничего не нашёл)"), "image": base64.b64encode(buf.getvalue()).decode("ascii")}


# ------------------------------------------------------------------ «нажми» после «покажи» (18.12)
SHOWN_TTL = 600                                   # сколько секунд помним показанную кнопку


def _remember(rect, name: str, src: str, win=None):
    _save(last_shown={"rect": [int(v) for v in rect], "name": str(name)[:120], "src": src, "t": time.time(),
                      "hwnd": _hv(getattr(win, "hwnd", 0)) if win is not None else 0})


def _hv(h) -> int:
    """Номер окна числом (бывает int, бывает ctypes HWND)."""
    v = getattr(h, "value", h)
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _click_at(x: int, y: int, double: bool = False):
    _move(x, y)
    time.sleep(0.05)
    for _ in range(2 if double else 1):
        _send(_IN(0, _U(mi=_MI(0, 0, 0, 0x0002, 0, 0))), _IN(0, _U(mi=_MI(0, 0, 0, 0x0004, 0, 0))))
        time.sleep(0.08)


def press_shown(target: str = "", window_: str = "") -> dict:
    """Нажать по просьбе пользователя: target пусто — то, что только что показали («нажми на неё»);
    иначе найти по названию (UI Automation, потом зрение) и нажать."""
    import win_control as wc
    st = _state().get("last_shown") or {}
    fresh = st and time.time() - float(st.get("t") or 0) < SHOWN_TTL
    if not target:
        if not fresh:
            return {"text": "Не знаю, что нажать: сначала попросите показать кнопку, или назовите её.", "error": True}
        name, rect, src = st.get("name") or "", st.get("rect"), st.get("src")
        win = wc.win_by_hwnd(int(st.get("hwnd") or 0))
    else:
        name, rect, src = target, None, ""
        win = wc._target(window_) if window_ else wc.behind_jarvis()
        if fresh and wc._score(target, st.get("name") or "", "") >= 0.68:     # та же кнопка, что показывали
            name, rect, src = st.get("name") or target, st.get("rect"), st.get("src")
            win = wc.win_by_hwnd(int(st.get("hwnd") or 0)) or win
    deny = _need_ok(f"нажать «{name}»", name)
    if deny:
        return {"text": deny}
    if win is not None:
        if u32.IsIconic(win.hwnd):
            u32.ShowWindow(win.hwnd, 9)
        wc._front(win.hwnd)
        time.sleep(0.2)
    # 1) UI Automation по точному названию — надёжнее клика (окно могло сдвинуться)
    if src in ("uia", "") and win is not None:
        if not rect:                               # названо словами — сначала найдём точное название
            ok, _msg, hits = wc.ui_find(name, win=win)
            if ok:
                name, rect = hits[0]["name"], hits[0]["rect"]
        ok, msg = wc.ui_press(name, win=win)
        if ok:
            if wc.LAST_PRESS_RECT:
                _show([{"type": "box", "rect": wc.LAST_PRESS_RECT, "arrow": False}], 1.5)
            return {"text": msg}
        if wc.LAST_PRESS_RECT and not rect:
            rect = wc.LAST_PRESS_RECT
    # 2) по снимку экрана (зрение), если места ещё не знаем
    if not rect:
        found = _vision_find(name, win)
        if not found.get("hits"):
            return {"text": f"Не нашёл «{name}» на экране: {found.get('why', 'нет такого')}.", "error": True}
        rect, name = found["hits"][0]["rect"], found["hits"][0]["text"]
    # 3) щелчок в центр
    x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    _show([{"type": "dot", "at": [x, y]}], 1.2)
    time.sleep(0.2)
    _click_at(x, y)
    _remember(rect, name, src or "vision", win)
    return {"text": f"Нажал «{name}»."}


def ask_user(question: str) -> dict:
    return {"text": "Пользователь ответил: ДА." if ask(str(question)) else "Пользователь ответил: НЕТ (или не ответил)."}


def _obj(props: dict, req: list) -> dict:
    return {"type": "object", "properties": props, "required": req}


_WHY = {"type": "string", "description": "зачем это действие (видит пользователь в вопросе-разрешении)"}
TOOL_SPECS = [
    {"name": "screen_window", "description": (
        "Окна по-человечески (видит и СВЁРНУТЫЕ): action = show (развернуть/показать/переключиться), minimize, "
        "maximize, close, list. target — как называет пользователь: «телеграм», «1С», «хром», «себя» (окно Джарвиса); "
        "пусто — активное окно. Сам проверяет результат. Начинай с него, а не с кликов по панели задач."),
     "parameters": _obj({"action": {"type": "string", "enum": ["show", "minimize", "maximize", "close", "list"]},
                         "target": {"type": "string"}}, ["action"])},
    {"name": "screen_ui", "description": (
        "Кнопки, пункты меню, вкладки и поля окна ТЕКСТОМ (UI Automation Windows) — быстрее и точнее снимка. "
        "window — как в screen_window; пусто — активное окно."),
     "parameters": _obj({"window": {"type": "string"}}, [])},
    {"name": "screen_press", "description": (
        "Нажать кнопку/пункт меню/вкладку ПО НАЗВАНИЮ (из screen_ui), без координат. Если программа не даёт нажать — "
        "вернёт точку для screen_click."),
     "parameters": _obj({"name": {"type": "string"}, "window": {"type": "string"}, "why": _WHY}, ["name", "why"])},
    {"name": "screen_look", "description": (
        "Порядок для задач на экране: 1) screen_window / screen_ui / screen_press; 2) если не помогло — screen_parse "
        "(надписи и значки с координатами) или снимок, и клик; "
        "3) ПОСЛЕ действия проверь результат и только потом отчитывайся; не вышло — попробуй другой способ. "
        "Посмотреть на экран компьютера пользователя (снимок). window — часть заголовка окна: тогда окно выводится "
        "вперёд и снимается только оно. ПРАВИЛА: делай снимок перед каждым кликом и после важных действий; координаты "
        "кликов — в пикселях последнего снимка. Для серверов лучше SSH-команды (Bash), чем печать в окно терминала. "
        "Пароли не вводи — проси пользователя. Отправку, оплату, удаление, установку согласуй (screen_ask_user). "
        "Пока ты работаешь с экраном, пользователь видит плашку; если он двинет мышью или нажмёт Esc — ты на паузе: "
        "действие подождёт его «Продолжить». После паузы смотри экран заново."),
     "parameters": _obj({"window": {"type": "string"}}, [])},
    {"name": "screen_windows", "description": "Список открытых окон, включая свёрнутые (заголовок, программа, состояние).",
     "parameters": _obj({}, [])},
    {"name": "screen_focus", "description": "Вывести окно вперёд (и развернуть из свёрнутого) по названию или программе.",
     "parameters": _obj({"title": {"type": "string"}}, ["title"])},
    {"name": "screen_click", "description": "Клик мышью в точку последнего снимка screen_look.",
     "parameters": _obj({"x": {"type": "number"}, "y": {"type": "number"},
                         "button": {"type": "string", "enum": ["left", "right"]}, "double": {"type": "boolean"},
                         "why": _WHY}, ["x", "y", "why"])},
    {"name": "screen_type", "description": ("Напечатать текст в активное окно (одной строкой, без Enter). "
                                            "Enter — отдельно screen_key; в терминале Enter требует разрешения пользователя."),
     "parameters": _obj({"text": {"type": "string"}, "why": _WHY}, ["text", "why"])},
    {"name": "screen_key", "description": "Нажать клавишу или сочетание: enter, tab, esc, ctrl+c, ctrl+v, alt+tab, f5, up…",
     "parameters": _obj({"keys": {"type": "string"}, "why": _WHY}, ["keys", "why"])},
    {"name": "screen_scroll", "description": "Прокрутить колесом в точке снимка (amount: минус — вниз, плюс — вверх).",
     "parameters": _obj({"x": {"type": "number"}, "y": {"type": "number"}, "amount": {"type": "integer"}}, ["x", "y"])},
    {"name": "screen_show", "description": (
        "ПОКАЗАТЬ пользователю место на экране: рамка, стрелка и подпись поверх всех окон (ничего не нажимает, клики "
        "проходят сквозь). Для «покажи, куда нажать», обучения и объяснений. target — название кнопки/поля/пункта меню "
        "(ищется через UI Automation в окне window; пусто — окно пользователя); или x, y (и w, h для области) — в "
        "пикселях последнего screen_look. label — короткая подпись у стрелки. clear=true — убрать."),
     "parameters": _obj({"target": {"type": "string"}, "window": {"type": "string"}, "x": {"type": "number"},
                         "y": {"type": "number"}, "w": {"type": "number"}, "h": {"type": "number"},
                         "label": {"type": "string"}, "seconds": {"type": "number"}, "clear": {"type": "boolean"}},
                        [])},
    {"name": "screen_parse", "description": (
        "ЗРЕНИЕ: все надписи и значки на экране (или в окне window) с координатами — локальной моделью на видеокарте, "
        "бесплатно, ~0,5 с. Бери, когда screen_ui не видит кнопок (браузер, картинки, удалённый рабочий стол, игры, "
        "нестандартные программы): найди нужную надпись в списке и щёлкни в её центр (screen_click) или покажи "
        "(screen_show с x, y, w, h). Значки без подписи пронумерованы на картинке."),
     "parameters": _obj({"window": {"type": "string"}, "icons": {"type": "boolean"}}, [])},
    {"name": "screen_ask_user", "description": "Спросить пользователя «Да/Нет» окном на экране (подождёт до 2 минут).",
     "parameters": _obj({"question": {"type": "string"}}, ["question"])},
]


def call(name: str, args: dict) -> dict:
    if os.name != "nt":
        return {"text": "Экран доступен только на Windows.", "error": True}
    _dpi_aware()
    a = args or {}
    try:
        if name == "screen_look":
            return look(str(a.get("window") or ""))
        if name == "screen_windows":
            return windows()
        if name == "screen_focus":
            return focus(str(a.get("title") or ""))
        if name == "screen_window":
            return window(str(a.get("action") or "show"), str(a.get("target") or ""))
        if name == "screen_ui":
            return ui(str(a.get("window") or ""))
        if name == "screen_press":
            return press(str(a.get("name") or ""), str(a.get("window") or ""), str(a.get("why") or ""))
        if name == "screen_click":
            return click(a.get("x", 0), a.get("y", 0), str(a.get("button") or "left"), bool(a.get("double")),
                         str(a.get("why") or ""))
        if name == "screen_type":
            return type_text(str(a.get("text") or ""), str(a.get("why") or ""))
        if name == "screen_key":
            return key(str(a.get("keys") or ""), str(a.get("why") or ""))
        if name == "screen_scroll":
            return scroll(a.get("x", 0), a.get("y", 0), int(a.get("amount") or -3))
        if name == "screen_show":
            return show_on_screen(str(a.get("target") or ""), str(a.get("window") or ""), a.get("x"), a.get("y"),
                                  a.get("w"), a.get("h"), str(a.get("label") or ""), a.get("seconds") or 10,
                                  bool(a.get("clear")), bool(a.get("vision_only")))
        if name == "screen_press_shown":               # для мозга (plugins/pointer.py), не для агента
            return press_shown(str(a.get("target") or ""), str(a.get("window") or ""))
        if name == "screen_parse":
            return parse_screen(str(a.get("window") or ""), a.get("icons") is not False)
        if name == "screen_ask_user":
            return ask_user(str(a.get("question") or "Продолжить?"))
    except Exception as e:  # noqa: BLE001
        return {"text": f"Ошибка экрана: {e}", "error": True}
    return {"text": f"Нет инструмента {name}", "error": True}
