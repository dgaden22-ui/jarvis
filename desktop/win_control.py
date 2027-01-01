"""Окна Windows — один умный инструмент для мозга (plugins/window.py) и агента (screen_core: screen_window, screen_ui,
screen_press). 13.12.2026: раньше Джарвис не видел свёрнутых окон, искал окна по буквальному заголовку («Джарвис» ≠
«J.A.R.V.I.S.») и после первой неудачи говорил «не вижу». Теперь:
  • видит все окна, включая свёрнутые, знает программу (exe) и состояние окна;
  • ищет по-человечески: русские и английские названия, транслит, имя программы, «своё окно», похожие слова;
  • после каждого действия ПРОВЕРЯЕТ результат и, если не вышло, пробует следующий способ;
  • кнопки и пункты меню нажимает по названию через UI Automation Windows (без картинок и координат).
Только ctypes и встроенный PowerShell — новых библиотек не нужно.
"""
from __future__ import annotations

import ctypes
import difflib
import json
import os
import re
import subprocess
import time
from ctypes import wintypes

IS_WIN = os.name == "nt"
JARVIS_TITLE = "J.A.R.V.I.S."
APP_EXES = ("chrome.exe", "msedge.exe")          # главное окно Джарвиса — Chrome/Edge в режиме приложения
CONSOLE_EXES = ("cmd.exe", "conhost.exe", "windowsterminal.exe", "python.exe", "pythonw.exe", "py.exe")

if IS_WIN:
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        dwm = None
    H = wintypes.HWND
    for _fn, _args in {"GetWindowTextLengthW": [H], "IsWindowVisible": [H], "IsIconic": [H], "IsZoomed": [H],
                       "IsWindow": [H], "SetForegroundWindow": [H], "BringWindowToTop": [H], "ShowWindow": [H, ctypes.c_int],
                       "GetWindowLongW": [H, ctypes.c_int], "GetWindow": [H, ctypes.c_uint],
                       "SwitchToThisWindow": [H, wintypes.BOOL]}.items():
        getattr(u32, _fn).argtypes = _args
    u32.GetWindowTextW.argtypes = [H, wintypes.LPWSTR, ctypes.c_int]
    u32.GetWindowThreadProcessId.argtypes = [H, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    u32.GetForegroundWindow.restype = H
    u32.GetWindow.restype = H
    u32.PostMessageW.argtypes = [H, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    u32.SetWindowPos.argtypes = [H, H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    if dwm:
        dwm.DwmGetWindowAttribute.argtypes = [H, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

# Как люди называют программы -> что бывает в заголовке окна или имени exe
ALIASES = {
    "хром": ["chrome"], "гугл хром": ["chrome"], "браузер": ["chrome", "msedge", "browser", "firefox", "opera"],
    "телеграм": ["telegram"], "телеграмм": ["telegram"], "тг": ["telegram"], "стим": ["steam"], "дискорд": ["discord"],
    "спотифай": ["spotify"], "ворд": ["winword", "word"], "эксель": ["excel"], "блокнот": ["notepad", "блокнот"],
    "проводник": ["explorer", "проводник"], "папка": ["explorer"], "эдж": ["msedge"], "опера": ["opera"],
    "яндекс": ["browser", "yandex"], "яндекс браузер": ["browser", "yandex"], "файрфокс": ["firefox"], "зум": ["zoom"],
    "вскод": ["code"], "vs code": ["code"], "ватсап": ["whatsapp"], "вотсап": ["whatsapp"], "обс": ["obs"],
    "калькулятор": ["calculator", "калькулятор"], "пэйнт": ["mspaint"], "паинт": ["mspaint"], "фотошоп": ["photoshop"],
    "вк": ["vk"], "аутлук": ["outlook"], "пауэрпоинт": ["powerpnt"], "1с": ["1cv8", "1с:предприятие", "1c"],
    "один эс": ["1cv8", "1с"], "одинэс": ["1cv8", "1с"], "термиус": ["termius"], "макс": ["max"],
    "диспетчер задач": ["taskmgr", "диспетчер задач"], "терминал": ["windowsterminal", "terminal", "powershell"],
    "ютуб": ["youtube"], "почта": ["gmail", "mail", "почта"], "музыка": ["music", "музыка"], "кинопоиск": ["kinopoisk"],
    "энидеск": ["anydesk"], "эни деск": ["anydesk"], "тимвьюер": ["teamviewer"], "клод": ["claude"],
}
SELF_WORDS = ("джарвис", "jarvis", "j.a.r.v.i.s", "себя", "свое", "своё", "твое", "твоё", "главное окно",
              "основное окно", "сам себя")
NOISE = re.compile(r"\b(окно|окна|окошко|программу|программа|программы|приложение|приложения|мне|пожалуйста|"
                   r"на весь экран|на панели задач)\b")

_TR = dict(zip("абвгдеёзийклмнопрстуфхцы", ["a", "b", "v", "g", "d", "e", "e", "z", "i", "y", "k", "l", "m", "n", "o",
                                           "p", "r", "s", "t", "u", "f", "h", "ts", "y"]))
_TR.update({"ж": "zh", "ч": "ch", "ш": "sh", "щ": "sch", "ю": "yu", "я": "ya", "ь": "", "ъ": "", "э": "e"})


def _translit(s: str) -> str:
    return "".join(_TR.get(c, c) for c in s)


def _norm(s: str) -> str:
    s = (s or "").lower().replace("ё", "е").strip().strip("«»\"'")
    return re.sub(r"\s+", " ", NOISE.sub(" ", s)).strip()


# ------------------------------------------------------------------ какие окна есть
class Win:
    __slots__ = ("hwnd", "title", "exe", "pid")

    def __init__(self, hwnd, title, exe, pid):
        self.hwnd, self.title, self.exe, self.pid = hwnd, title, exe, pid

    @property
    def state(self) -> str:
        if u32.IsIconic(self.hwnd):
            return "свёрнуто"
        if u32.IsZoomed(self.hwnd):
            return "на весь экран"
        return "открыто"

    @property
    def is_jarvis(self) -> bool:
        return self.title.startswith(JARVIS_TITLE) and self.exe in APP_EXES

    def label(self) -> str:
        return f"«{self.title[:90]}» ({self.exe or '?'}, {self.state})"


def _title(h) -> str:
    n = u32.GetWindowTextLengthW(h)
    if not n:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, buf, n + 1)
    return buf.value


def _pid(h) -> int:
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def _exe(pid: int) -> str:
    h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        k32.CloseHandle(h)


def _cloaked(h) -> bool:
    """Скрытые системой окна (фоновые UWP-приложения) — их нет на экране и на панели задач."""
    if not dwm:
        return False
    v = ctypes.c_int(0)
    try:
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(v), ctypes.sizeof(v))   # DWMWA_CLOAKED
    except Exception:  # noqa: BLE001
        return False
    return bool(v.value)


def windows() -> list[Win]:
    """Окна как на панели задач: видимые (в т.ч. свёрнутые), с заголовком, не служебные."""
    out: list[Win] = []
    if not IS_WIN:
        return out

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u32.IsWindowVisible(h):
            t = _title(h).strip()
            ex = u32.GetWindowLongW(h, -20)                       # GWL_EXSTYLE
            tool = bool(ex & 0x80) and not (ex & 0x40000)         # WS_EX_TOOLWINDOW без WS_EX_APPWINDOW
            if t and not tool and t not in ("Program Manager", "Пуск", "Start") and not _cloaked(h):
                pid = _pid(h)
                out.append(Win(h, t, _exe(pid), pid))
        return True
    u32.EnumWindows(cb, 0)
    return out


def listing(ws: list[Win] | None = None, limit: int = 30) -> str:
    ws = windows() if ws is None else ws
    return "\n".join("- " + w.label() for w in ws[:limit]) or "(открытых окон нет)"


# ------------------------------------------------------------------ поиск окна по-человечески
def wants_self(query: str) -> bool:
    q = (query or "").lower().replace("ё", "е")
    return any(s.replace("ё", "е") in q for s in SELF_WORDS)


def find(query: str, ws: list[Win] | None = None) -> list[Win]:
    """Подходящие окна, лучшие первыми. Пустой список — ничего похожего."""
    ws = windows() if ws is None else ws
    if wants_self(query):
        return [w for w in ws if w.is_jarvis]
    q = _norm(query)
    if not q:
        return []
    terms = {q, _translit(q)}
    for k, v in ALIASES.items():
        if q == k or q.startswith(k + " ") or q.endswith(" " + k):
            terms.update(v)
    terms = {t for t in terms if t}
    scored = []
    for w in ws:
        if w.is_jarvis or (w.title == JARVIS_TITLE and w.exe in CONSOLE_EXES):
            continue                                       # своё окно — только когда просят «себя»
        title, exe = w.title.lower().replace("ё", "е"), w.exe.rsplit(".", 1)[0]
        s = 0.0
        for t in terms:
            if title == t:
                s = max(s, 100)
            elif t in title:
                s = max(s, 80 + min(len(t), 15))
            if exe and (t == exe or t.replace(" ", "") == exe):
                s = max(s, 95)
            elif exe and len(t) >= 3 and (t in exe or exe in t.replace(" ", "")):
                s = max(s, 75)
            words = re.findall(r"[\wа-я]+", title) + ([exe] if exe else [])
            best = max((difflib.SequenceMatcher(None, t, x).ratio() for x in words), default=0)
            if best >= 0.78:
                s = max(s, 50 + 20 * best)
        if s:
            scored.append((s, not u32.IsIconic(w.hwnd), w))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [w for _, _, w in scored]


# ------------------------------------------------------------------ действия с проверкой
def _front(h) -> bool:
    """Вывести окно вперёд. Windows часто запрещает это фоновым программам — пробуем по очереди несколько способов."""
    if u32.GetForegroundWindow() == h:
        return True
    cur = k32.GetCurrentThreadId()
    fg = u32.GetForegroundWindow()
    threads = {u32.GetWindowThreadProcessId(fg, None) if fg else 0, u32.GetWindowThreadProcessId(h, None)}
    attached = [t for t in threads if t and t != cur and u32.AttachThreadInput(cur, t, True)]
    try:
        u32.keybd_event(0x12, 0, 0, 0)                   # короткий Alt снимает запрет на смену окна
        u32.keybd_event(0x12, 0, 2, 0)
        u32.BringWindowToTop(h)
        u32.SetForegroundWindow(h)
    finally:
        for t in attached:
            u32.AttachThreadInput(cur, t, False)
    time.sleep(0.15)
    if u32.GetForegroundWindow() == h:
        return True
    u32.SwitchToThisWindow(h, True)
    time.sleep(0.2)
    if u32.GetForegroundWindow() == h:
        return True
    flags = 0x0001 | 0x0002 | 0x0040                      # «на миг поверх всех» — окно хотя бы будет видно сверху
    u32.SetWindowPos(h, H(-1), 0, 0, 0, 0, flags)
    u32.SetWindowPos(h, H(-2), 0, 0, 0, 0, flags)
    time.sleep(0.1)
    return u32.GetForegroundWindow() == h


def _wait(cond, sec: float = 1.5) -> bool:
    end = time.time() + sec
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return cond()


def _sys(h, cmd: int):
    u32.PostMessageW(h, 0x0112, cmd, 0)                   # WM_SYSCOMMAND, как кнопки в заголовке окна


ACTIONS = {
    "show": "show", "focus": "show", "restore": "show", "open": "show", "развернуть": "show", "показать": "show",
    "minimize": "minimize", "min": "minimize", "hide": "minimize", "свернуть": "minimize",
    "maximize": "maximize", "max": "maximize", "full": "maximize", "на весь экран": "maximize",
    "close": "close", "закрыть": "close", "list": "list", "список": "list",
}


def act(action: str, query: str = "") -> tuple[bool, str]:
    """Выполнить действие с окном и проверить результат. Возвращает (получилось, что сделано/что мешает)."""
    if not IS_WIN:
        return False, "Окна доступны только на Windows."
    a = ACTIONS.get((action or "").strip().lower())
    if not a:
        return False, f"Не знаю действие «{action}». Есть: show, minimize, maximize, close, list."
    ws = windows()
    if a == "list":
        return True, "Открытые окна:\n" + listing(ws)
    if query.strip():
        found = find(query, ws)
        if not found:
            what = "своё окно (похоже, оно закрыто)" if wants_self(query) else f"окно «{query}»"
            return False, f"Не нашёл {what}. Открытые окна:\n" + listing(ws)
    else:
        fg = u32.GetForegroundWindow()
        found = [w for w in ws if w.hwnd == fg] or [Win(fg, _title(fg), _exe(_pid(fg)), _pid(fg))]
    w = found[0]
    h = w.hwnd

    if a == "show":
        if u32.IsIconic(h):
            u32.ShowWindow(h, 9)                                    # SW_RESTORE: вернуть прежний размер
            if not _wait(lambda: not u32.IsIconic(h), 0.8):
                _sys(h, 0xF120)                                     # SC_RESTORE — второй способ
                _wait(lambda: not u32.IsIconic(h), 1.0)
        else:
            u32.ShowWindow(h, 5)
        if u32.IsIconic(h):
            return False, f"Не смог развернуть {w.label()}: окно осталось свёрнутым."
        on_top = _front(h)
        return True, f"Показал {w.label()}" + ("" if on_top else " (развернул, но Windows не дал сделать его активным)") + "."

    if a == "minimize":
        u32.ShowWindow(h, 6)                                        # SW_MINIMIZE
        if not _wait(lambda: u32.IsIconic(h), 0.8):
            _sys(h, 0xF020)                                         # SC_MINIMIZE
            if not _wait(lambda: u32.IsIconic(h), 1.0):
                return False, f"Не смог свернуть {w.label()}."
        return True, f"Свернул «{w.title[:80]}»."

    if a == "maximize":
        u32.ShowWindow(h, 3)                                        # SW_MAXIMIZE
        if not _wait(lambda: u32.IsZoomed(h), 0.8):
            _sys(h, 0xF030)                                         # SC_MAXIMIZE
            if not _wait(lambda: u32.IsZoomed(h), 1.0):
                return False, f"Не смог развернуть на весь экран {w.label()}."
        _front(h)
        return True, f"Развернул на весь экран «{w.title[:80]}»."

    if a == "close":
        if w.is_jarvis:
            u32.ShowWindow(h, 6)
            return True, "Своё окно не закрываю (я бы перестал отвечать) — свернул его."
        targets = found if query.strip() and len({x.exe for x in found[:5]}) == 1 else [w]
        for x in targets[:5]:
            u32.PostMessageW(x.hwnd, 0x0010, 0, 0)                  # WM_CLOSE — как крестик
        if _wait(lambda: not any(u32.IsWindow(x.hwnd) and u32.IsWindowVisible(x.hwnd) for x in targets[:5]), 2.5):
            return True, f"Закрыл «{w.title[:80]}»."
        # не закрылось — обычно программа спрашивает «Сохранить изменения?»: покажем её окно, решает пользователь
        dialogs = [x for x in windows() if x.pid == w.pid and x.hwnd != h]
        show = dialogs[0].hwnd if dialogs else h
        if u32.IsIconic(show):
            u32.ShowWindow(show, 9)
        _front(show)
        q = f" Она спрашивает: «{dialogs[0].title[:80]}»." if dialogs else ""
        return False, (f"Окно «{w.title[:80]}» не закрылось — программа, похоже, ждёт ответа (например, сохранить ли "
                       f"файл).{q} Вывел её вперёд; силой не закрываю, чтобы не потерять данные.")
    return False, "Не понял, что сделать с окном."


# ------------------------------------------------------------------ кнопки по названию (UI Automation)
_PS_HEAD = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$root = $A::FromHandle([IntPtr]::new(__HWND__))
$cond = New-Object System.Windows.Automation.PropertyCondition($A::IsOffscreenProperty, $false)
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
$kinds = 'button','menu item','tab item','list item','hyperlink','check box','radio button','combo box','tree item','split button','menu bar item','edit'
"""

_PS_LIST = _PS_HEAD + r"""
$seen = @{}; $out = @()
foreach ($e in $all) {
  $c = $e.Current; $n = $c.Name; $t = $c.LocalizedControlType
  if ($n -and $n.Length -lt 80 -and ($kinds -contains $t) -and -not $seen.ContainsKey("$t|$n")) {
    $seen["$t|$n"] = 1; $out += "$t`t$n"
    if ($out.Count -ge 150) { break }
  }
}
$out -join "`n"
"""

_PS_PRESS = _PS_HEAD + r"""
$want = '__NAME__'.ToLower()
$best = $null
foreach ($e in $all) {
  $n = $e.Current.Name
  if (-not $n) { continue }
  $l = $n.ToLower()
  if ($l -eq $want) { $best = $e; break }
  if (-not $best -and $l.Contains($want) -and ($kinds -contains $e.Current.LocalizedControlType)) { $best = $e }
}
if (-not $best) { 'NOTFOUND'; exit }
$p = $null
$name = $best.Current.Name; $kind = $best.Current.LocalizedControlType
$r = $best.Current.BoundingRectangle; $rr = $root.Current.BoundingRectangle
"GEOM`t$([int]$r.X)`t$([int]$r.Y)`t$([int]$r.Width)`t$([int]$r.Height)`t$([int]$rr.X)`t$([int]$rr.Y)`t$([int]$rr.Width)`t$([int]$rr.Height)"
if ($best.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$p)) { $p.Invoke(); "OK`t$kind`t$name"; exit }
if ($best.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$p)) { $p.Toggle(); "OK`t$kind`t$name"; exit }
if ($best.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $p.Select(); "OK`t$kind`t$name"; exit }
if ($best.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$p)) { $p.Expand(); "OK`t$kind`t$name"; exit }
"RECT`t$kind`t$name`t$([int]($r.X + $r.Width / 2))`t$([int]($r.Y + $r.Height / 2))"
"""


def _ps(script: str, timeout: int = 25) -> str:
    flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=flags)
    if p.returncode != 0 and not p.stdout.strip():
        raise RuntimeError((p.stderr or "ошибка PowerShell").strip()[:300])
    return p.stdout.strip()


def _target(window: str) -> Win | None:
    if window.strip():
        f = find(window)
        return f[0] if f else None
    fg = u32.GetForegroundWindow()
    return Win(fg, _title(fg), _exe(_pid(fg)), _pid(fg)) if fg else None


def ui_list(window: str = "") -> tuple[bool, str]:
    """Кнопки, пункты меню, вкладки окна — текстом (как видит их программа экранного доступа)."""
    w = _target(window)
    if not w:
        return False, f"Не нашёл окно «{window}». Открытые окна:\n" + listing()
    if u32.IsIconic(w.hwnd):
        act("show", window or w.title)
    try:
        out = _ps(_PS_LIST.replace("__HWND__", str(int(w.hwnd))))
    except Exception as e:  # noqa: BLE001
        return False, f"Не удалось прочитать элементы окна: {e}"
    return True, f"Элементы окна {w.label()} (тип<TAB>название):\n" + (out or "(программа не сообщает свои кнопки — "
                                                                       "используй снимок экрана)")


LAST_PRESS_RECT: list | None = None             # где был последний нажатый элемент (пиксели экрана)


def ui_press(name: str, window: str = "", win: Win | None = None) -> tuple[bool, str]:
    """Нажать кнопку/пункт меню/вкладку по названию в окне (без координат)."""
    w = win or _target(window)
    if not w:
        return False, f"Не нашёл окно «{window}». Открытые окна:\n" + listing()
    if u32.IsIconic(w.hwnd) or u32.GetForegroundWindow() != w.hwnd:
        if win is not None:
            if u32.IsIconic(w.hwnd):
                u32.ShowWindow(w.hwnd, 9)
            _front(w.hwnd)
        else:
            act("show", window or w.title)
    safe = (name or "").strip().replace("'", "''")[:80]
    if not safe:
        return False, "Не сказано, что нажать."
    global LAST_PRESS_RECT
    LAST_PRESS_RECT = None
    try:
        out = _ps(_PS_PRESS.replace("__HWND__", str(int(w.hwnd))).replace("__NAME__", safe))
    except Exception as e:  # noqa: BLE001
        return False, f"UI Automation не сработал: {e}"
    lines = out.splitlines()
    if lines and lines[0].startswith("GEOM"):            # где был элемент — для подсветки (18.12)
        try:
            g = [int(v) for v in lines[0].split("\t")[1:9]]
            LAST_PRESS_RECT = _to_screen(w, g[4:8], g[0:4])
        except (ValueError, IndexError):
            pass
        out = "\n".join(lines[1:]).strip()
    if out.startswith("RECT") and LAST_PRESS_RECT:
        r = LAST_PRESS_RECT
        parts = out.split("\t")
        out = "\t".join(parts[:3] + [str((r[0] + r[2]) // 2), str((r[1] + r[3]) // 2)])
    if out.startswith("OK"):
        _, kind, nm = (out.split("\t") + ["", ""])[:3]
        return True, f"Нажал «{nm}» ({kind}) в окне «{w.title[:60]}»."
    if out.startswith("RECT"):
        parts = out.split("\t")
        return False, (f"Нашёл «{parts[2]}» ({parts[1]}), но программа не даёт нажать его так. Он примерно в точке "
                       f"({parts[3]}, {parts[4]}) экрана — сделай screen_look и щёлкни по нему мышью.")
    return False, f"В окне «{w.title[:60]}» нет элемента «{name}». Посмотри список: screen_ui."


# ------------------------------------------------------------------ где элемент на экране (для подсветки, 18.12.2026)
_PS_FIND = _PS_HEAD + r"""
$rr = $root.Current.BoundingRectangle
"ROOT`t$([int]$rr.X)`t$([int]$rr.Y)`t$([int]$rr.Width)`t$([int]$rr.Height)"
$n = 0
foreach ($e in $all) {
  $c = $e.Current; $nm = $c.Name
  if (-not $nm -or $nm.Length -gt 120) { continue }
  $r = $c.BoundingRectangle
  if ($r.IsEmpty -or $r.Width -lt 2 -or $r.Height -lt 2) { continue }
  $nm = $nm -replace "[`t`r`n]", ' '
  "EL`t$($c.LocalizedControlType)`t$nm`t$([int]$r.X)`t$([int]$r.Y)`t$([int]$r.Width)`t$([int]$r.Height)"
  $n++; if ($n -ge 700) { break }
}
"""

if IS_WIN:
    class _RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
    u32.GetWindowRect.argtypes = [H, ctypes.POINTER(_RECT)]


def _to_screen(w: Win, root: list | None, r: list) -> list:
    """Прямоугольник UI Automation (x, y, ширина, высота) → [l, t, r, b] в настоящих пикселях экрана.
    UI Automation отдаёт координаты в масштабе PowerShell (бывает без учёта 125–150 %) — пересчитываем по рамке
    самого окна, которую процесс с включённым DPI знает точно."""
    wr = _RECT()
    u32.GetWindowRect(w.hwnd, ctypes.byref(wr))
    if root and root[2] > 0 and root[3] > 0:
        kx, ky, ox, oy = (wr.r - wr.l) / root[2], (wr.b - wr.t) / root[3], root[0], root[1]
    else:
        kx, ky, ox, oy = 1.0, 1.0, wr.l, wr.t
    x, y, ww, hh = r
    return [round(wr.l + (x - ox) * kx), round(wr.t + (y - oy) * ky),
            round(wr.l + (x + ww - ox) * kx), round(wr.t + (y + hh - oy) * ky)]


def _score(want: str, name: str, kind: str) -> float:
    tw = _translit(_norm(want))                       # «ок» ~ «OK», «сейв» ~ «Save»
    return max(_score1(want, name, kind), _score1(tw, name, kind) if tw != _norm(want) else 0.0)


def _score1(want: str, name: str, kind: str) -> float:
    w, n = _norm(want), _norm(name)
    if not w or not n:
        return 0.0
    if n == w:
        s = 1.0
    elif n.startswith(w) or w in n.split():
        s = 0.85
    elif w in n and (len(w) >= 4 or w in re.findall(r"\w+", n)):   # «ок» не должно находиться внутри «Поиск»
        s = 0.7
    elif len(w) >= 4 and any(x.startswith(w[:max(4, len(w) - 2)]) or w.startswith(x[:max(4, len(x) - 2)])
                             for x in n.split() if len(x) >= 4):
        s = 0.68                                      # «поиска» ~ «Поиск», «отправки» ~ «Отправить» (падежи)
    else:
        s = difflib.SequenceMatcher(None, w, n).ratio() * 0.8
        if s < 0.55:
            return 0.0
    if kind in ("button", "кнопка", "menu item", "пункт меню", "hyperlink", "гиперссылка", "tab item", "split button"):
        s += 0.05                                     # при прочих равных — то, что нажимается
    return s


def behind_jarvis() -> Win | None:
    """Окно, с которым работает пользователь: активное, а если активно окно Джарвиса — первое под ним."""
    fg = u32.GetForegroundWindow()
    ws = windows()
    for w in ws:
        if w.hwnd == fg and not w.is_jarvis and w.exe not in CONSOLE_EXES:
            return w
    for w in ws:                                          # EnumWindows идёт сверху вниз
        if not w.is_jarvis and not u32.IsIconic(w.hwnd) and w.exe not in CONSOLE_EXES:
            return w
    return None


def ui_find(name: str, window: str = "", win: Win | None = None) -> tuple[bool, str, list[dict]]:
    """Где на экране элемент окна по названию (UI Automation). Возвращает (нашёл, текст, совпадения) — у совпадений
    rect [l, t, r, b] в настоящих пикселях экрана (вызывать из процесса с включённым DPI, как screen_core)."""
    w = win or _target(window)
    if not w:
        return False, f"Не нашёл окно «{window}». Открытые окна:\n" + listing(), []
    if u32.IsIconic(w.hwnd):
        u32.ShowWindow(w.hwnd, 9)                         # SW_RESTORE
        time.sleep(0.3)
    if u32.GetForegroundWindow() != w.hwnd:
        _front(w.hwnd)
        time.sleep(0.25)
    try:
        out = _ps(_PS_FIND.replace("__HWND__", str(int(w.hwnd))))
        if out.count("\nEL\t") < 15:
            # Chrome, Edge, Claude, VS Code и другие Electron-программы включают дерево элементов страницы только
            # после первого обращения программы экранного доступа — спрашиваем ещё раз
            time.sleep(1.2)
            out2 = _ps(_PS_FIND.replace("__HWND__", str(int(w.hwnd))))
            if out2.count("\nEL\t") > out.count("\nEL\t"):
                out = out2
    except Exception as e:  # noqa: BLE001
        return False, f"UI Automation не сработал: {e}", []
    root, els = None, []
    for line in out.splitlines():
        p = line.split("\t")
        try:
            if p[0] == "ROOT" and len(p) >= 5:
                root = [int(v) for v in p[1:5]]
            elif p[0] == "EL" and len(p) >= 7:
                els.append((p[1], p[2], [int(v) for v in p[3:7]]))
        except ValueError:
            continue

    def phys(r):
        return _to_screen(w, root, r)

    scored = sorted(((_score(name, nm, kind), kind, nm, r) for kind, nm, r in els), key=lambda t: -t[0])
    hits = [{"name": nm, "kind": kind, "rect": phys(r), "score": round(sc, 2)} for sc, kind, nm, r in scored if sc > 0][:5]
    if not hits:
        sample = ", ".join(f"«{nm}»" for _, nm, _ in els[:40] if nm)
        return False, (f"В окне «{w.title[:60]}» нет элемента «{name}»." +
                       (f" Есть, например: {sample}." if sample else
                        " Программа не сообщает свои кнопки — нужен снимок экрана.")), []
    h = hits[0]
    return True, f"Нашёл «{h['name']}» ({h['kind']}) в окне «{w.title[:60]}».", hits


def win_by_hwnd(hwnd: int) -> Win | None:
    """Окно по номеру (запомненное раньше), если оно ещё живо."""
    hwnd = int(hwnd or 0)
    if not hwnd or not IS_WIN or not u32.IsWindow(hwnd):
        return None
    return Win(hwnd, _title(hwnd), _exe(_pid(hwnd)), _pid(hwnd))
