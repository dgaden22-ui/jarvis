"""
Общие помощники для плагинов под Windows: нажатия клавиш, окна, буфер обмена, PowerShell.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import time
from ctypes import wintypes

IS_WIN = os.name == "nt"
if IS_WIN:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

JARVIS_TITLE = "J.A.R.V.I.S."

# Коды клавиш
VK = {
    "win": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "tab": 0x09, "space": 0x20,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "d": 0x44, "m": 0x4D, "v": 0x56,
    "vol_up": 0xAF, "vol_down": 0xAE, "vol_mute": 0xAD,
}
EXTENDED = {0x26, 0x28, 0x25, 0x27, 0x5B}

# Русские названия -> как программа называется в заголовке окна или в имени файла
ALIASES = {
    "хром": "chrome", "гугл хром": "chrome", "браузер": "chrome", "телеграм": "telegram",
    "телеграмм": "telegram", "стим": "steam", "дискорд": "discord", "спотифай": "spotify",
    "ворд": "winword", "word": "winword", "эксель": "excel", "блокнот": "notepad",
    "проводник": "explorer", "эдж": "msedge", "edge": "msedge", "опера": "opera",
    "яндекс": "browser", "яндекс браузер": "browser", "файрфокс": "firefox", "зум": "zoom",
    "вскод": "code", "vs code": "code", "ватсап": "whatsapp", "вотсап": "whatsapp",
    "обс": "obs", "калькулятор": "calculator", "пэйнт": "mspaint", "paint": "mspaint",
    "фотошоп": "photoshop", "вк": "vk", "аутлук": "outlook", "пауэрпоинт": "powerpnt",
}


def alias(name: str) -> str:
    n = name.strip().lower()
    return ALIASES.get(n, n)


def press(*keys: str, hold: float = 0.03):
    """Нажать сочетание клавиш, например press('win', 'd')."""
    codes = [VK[k] if isinstance(k, str) else k for k in keys]
    for c in codes:
        user32.keybd_event(c, 0, 1 if c in EXTENDED else 0, 0)
        time.sleep(0.01)
    time.sleep(hold)
    for c in reversed(codes):
        user32.keybd_event(c, 0, (1 if c in EXTENDED else 0) | 2, 0)
        time.sleep(0.01)


def tap(key: str, times: int = 1):
    for _ in range(times):
        press(key, hold=0.005)


def powershell(script: str, timeout: int = 30) -> str:
    flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
    p = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=flags,
    )
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip()[:400] or "ошибка PowerShell")
    return p.stdout.strip()


# ------------------------------------------------------------------ окна
def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _exe(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def list_windows() -> list[tuple[int, str, str]]:
    """Видимые окна: (hwnd, заголовок, exe)."""
    out = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            t = _title(hwnd)
            if t:
                out.append((hwnd, t, _exe(hwnd)))
        return True

    user32.EnumWindows(proc(cb), 0)
    return out


def find_windows(query: str) -> list[tuple[int, str, str]]:
    q = alias(query)
    res = []
    for hwnd, title, exe in list_windows():
        if title == JARVIS_TITLE or title in ("Program Manager", "Пуск", "Start"):
            continue
        if q in title.lower() or q in exe:
            res.append((hwnd, title, exe))
    return res


def focus(hwnd: int):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # Windows не всегда даёт переключить окно — помогает короткое нажатие Alt
    user32.keybd_event(VK["alt"], 0, 0, 0)
    user32.keybd_event(VK["alt"], 0, 2, 0)
    user32.SetForegroundWindow(hwnd)


def close_window(hwnd: int):
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE — как нажать крестик


def foreground_title() -> str:
    return _title(user32.GetForegroundWindow())


def leave_jarvis_window():
    """Если сейчас активно окно Джарвиса — вернуться в предыдущее окно."""
    if foreground_title() == JARVIS_TITLE:
        press("alt", "tab")
        time.sleep(0.4)


def _endpoint_volume():
    """Громкость Windows напрямую (без «нажатий» клавиш). Нужен пакет pycaw; если его нет — None."""
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    except Exception:  # noqa: BLE001
        return None
    try:
        comtypes.CoInitialize()
    except Exception:  # noqa: BLE001
        pass
    dev = AudioUtilities.GetSpeakers()
    ev = getattr(dev, "EndpointVolume", None)          # новые версии pycaw
    if ev is not None:
        return ev
    from ctypes import POINTER, cast
    iface = dev.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def get_volume() -> dict | None:
    """{"level": 0..100, "muted": bool} или None, если узнать нельзя."""
    try:
        ev = _endpoint_volume()
        if ev is None:
            return None
        return {"level": round(ev.GetMasterVolumeLevelScalar() * 100), "muted": bool(ev.GetMute())}
    except Exception:  # noqa: BLE001
        return None


def set_volume(level: int) -> bool:
    try:
        ev = _endpoint_volume()
        if ev is None:
            return False
        ev.SetMasterVolumeLevelScalar(max(0, min(100, int(level))) / 100, None)
        if level > 0 and ev.GetMute():
            ev.SetMute(0, None)
        return True
    except Exception:  # noqa: BLE001
        return False


def wake_screen(keep_awake_sec: int = 300):
    """После пробуждения по будильнику: включить монитор и не дать Windows снова уснуть.
    (Проснувшись по таймеру без человека, Windows держит экран выключенным и засыпает через ~2 минуты.)"""
    if not IS_WIN:
        return
    ES_CONTINUOUS, ES_SYSTEM, ES_DISPLAY = 0x80000000, 0x00000001, 0x00000002

    def hold():
        kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM | ES_DISPLAY)
        time.sleep(keep_awake_sec)
        kernel32.SetThreadExecutionState(ES_CONTINUOUS)

    import threading
    threading.Thread(target=hold, daemon=True).start()
    # лёгкое движение мыши «на месте» — Windows считает, что пришёл человек, и включает экран
    user32.mouse_event(0x0001, 1, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0001, -1, 0, 0, 0)


# ------------------------------------------------------------------ буфер обмена
def set_clipboard(text: str):
    CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]

    data = text.encode("utf-16-le") + b"\x00\x00"
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("буфер обмена занят")
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        ptr = kernel32.GlobalLock(h)
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        user32.CloseClipboard()


def get_clipboard() -> str:
    CF_UNICODETEXT = 13
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("буфер обмена занят")
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        ptr = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(ptr) if ptr else ""
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()

# ---------------------------------------------------------------- Корзина
class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", wintypes.LPVOID), ("lpszProgressTitle", wintypes.LPCWSTR)]


def recycle(path) -> bool:
    """Убрать файл или папку в Корзину Windows (можно восстановить)."""
    path = os.path.abspath(str(path)).replace("/", "\\")
    if not os.path.exists(path):
        return False
    op = _SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = 3                  # FO_DELETE
    op.pFrom = path + "\0\0"     # список путей: каждый заканчивается нулём, весь список — ещё одним
    op.pTo = None
    op.fFlags = 0x0040 | 0x0010 | 0x0004   # ALLOWUNDO | NOCONFIRMATION | NOUI
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return res == 0 and not op.fAnyOperationsAborted
