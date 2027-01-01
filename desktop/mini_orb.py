"""
Мини-шар Джарвиса: маленький шар из частиц поверх всех окон, на прозрачном фоне.

Появляется, когда окно Джарвиса свёрнуто или закрыто другими окнами, и показывает, что он делает:
  голубой — ждёт, бирюзовый — слушает, оранжевый — думает, синий пульсирующий — говорит, серый — микрофон выключен.

Мышью:  клик — сказать команду (как пробел),  двойной клик — открыть окно Джарвиса,
        перетаскивание — переместить,  правая кнопка — меню.

Запускается сервером Джарвиса сам (config.json → "mini_orb"). Только стандартная библиотека Python.
"""
from __future__ import annotations

import safe_io
import ctypes
import json
import math
import os
import random
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POS_FILE = ROOT / "data" / "mini_orb.json"
JARVIS_TITLE = "J.A.R.V.I.S."
MY_TITLE = "Jarvis mini"
IS_WIN = os.name == "nt"

try:
    import tkinter as tk
except ImportError:        # в Python нет tkinter — мини-шар просто не появится
    sys.exit(0)

KEY = "#010203"            # этот цвет Windows делает прозрачным
SIZE = 132                 # размер шара, точек
LABEL_H = 34
W, H = 300, SIZE + LABEL_H + 6
N = 170                    # частиц

COLORS = {
    "idle": (46, 158, 255),
    "listening": (64, 255, 224),
    "thinking": (255, 168, 64),
    "speaking": (102, 209, 255),
    "off": (110, 130, 150),
}
STATUS = {"listening": "Слушаю…", "thinking": "Думаю…", "speaking": ""}


def http(path: str, body: dict | None = None, timeout: float = 1.5):
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


# ------------------------------------------------------------------ окна Windows
if IS_WIN:
    user32 = ctypes.windll.user32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)   # чёткий шар на экранах с масштабом
    except Exception:  # noqa: BLE001
        pass

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def jarvis_hwnd():
    if not IS_WIN:
        return None
    found = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value == JARVIS_TITLE and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
        return True

    user32.EnumWindows(proc(cb), 0)
    return found[0] if found else None


def _rect(hwnd):
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r


def jarvis_hidden(mode: str) -> bool:
    """Нужно ли показывать мини-шар: окно Джарвиса свёрнуто, закрыто или почти целиком перекрыто."""
    if mode == "always":
        return True
    hwnd = jarvis_hwnd()
    if not hwnd:
        return True                       # окна нет (закрыто или Джарвис работает в фоне)
    if user32.IsIconic(hwnd):
        return True
    if mode == "minimized":
        return False
    fg = user32.GetForegroundWindow()
    if fg == hwnd or fg == 0:
        return False
    a, b = _rect(hwnd), _rect(fg)
    ix = max(0, min(a.right, b.right) - max(a.left, b.left))
    iy = max(0, min(a.bottom, b.bottom) - max(a.top, b.top))
    area = max(1, (a.right - a.left) * (a.bottom - a.top))
    return ix * iy / area > 0.5            # активное окно закрывает больше половины Джарвиса


def show_jarvis():
    hwnd = jarvis_hwnd()
    if hwnd:
        user32.ShowWindow(hwnd, 9)         # SW_RESTORE
        user32.keybd_event(0x12, 0, 0, 0)  # короткий Alt — иначе Windows не даёт переключить окно
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
    else:
        try:
            http("/api/overlay", {"cmd": "open"})
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ шар
class MiniOrb:
    def __init__(self):
        cfg = {}
        try:
            cfg = http("/api/config").get("mini_orb_cfg") or {}
        except Exception:  # noqa: BLE001
            pass
        self.when = cfg.get("show", "auto")            # auto | minimized | always
        self.root = tk.Tk()
        self.root.title(MY_TITLE)
        self.root.overrideredirect(True)                # без рамки и заголовка
        self.root.attributes("-topmost", True)
        if IS_WIN:
            self.root.attributes("-transparentcolor", KEY)
            self.root.attributes("-toolwindow", True)    # не показывать на панели задач
        self.root.configure(bg=KEY)
        x, y = self._load_pos()
        self.root.geometry(f"{W}x{H}+{x}+{y}")
        self.cv = tk.Canvas(self.root, width=W, height=H, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack()

        # частицы на сфере (спираль Фибоначчи)
        self.pts = []
        golden = math.pi * (3 - math.sqrt(5))
        for i in range(N):
            yv = 1 - (i / (N - 1)) * 2
            r = math.sqrt(1 - yv * yv)
            th = golden * i
            self.pts.append((math.cos(th) * r, yv, math.sin(th) * r, random.random() * 6.28))
        self.dots = [self.cv.create_oval(0, 0, 0, 0, fill="#2e9eff", outline="") for _ in range(N)]
        self.ring = self.cv.create_oval(0, 0, 0, 0, outline="#123a5c", width=1)
        self.pill = self.cv.create_rectangle(0, 0, 0, 0, fill="#07131f", outline="#1b4a6e")
        self.label = self.cv.create_text(W // 2, SIZE + 4 + LABEL_H // 2, text="", fill="#bfe6f7",
                                         font=("Segoe UI", 10), width=W - 24)

        self.state = {"mode": "idle", "level": 0.0, "mic_off": False, "text": ""}
        self.level = 0.0
        self.color = list(COLORS["idle"])
        self.angle = 0.0
        self.t0 = time.time()
        self.visible = None
        self.fail_since = None
        self.drag = None
        self.text_shown_at = 0.0
        self.last_text = ""
        self.dbl_at = 0.0

        self.cv.bind("<ButtonPress-1>", self._press)
        self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<ButtonRelease-1>", self._release)
        self.cv.bind("<Double-Button-1>", self._double)
        self.cv.bind("<Button-3>", self._menu)

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Открыть Джарвиса", command=show_jarvis)
        self.menu.add_command(label="Сказать команду", command=lambda: self._cmd("ptt"))
        self.menu.add_command(label="Микрофон вкл / выкл", command=lambda: self._cmd("mic"))
        self.menu.add_separator()
        self.menu.add_command(label="Скрыть мини-шар до перезапуска", command=self.root.destroy)

        self._poll()
        self._frame()

    # ---------- позиция
    def _load_pos(self):
        try:
            p = json.loads(POS_FILE.read_text(encoding="utf-8"))
            return int(p["x"]), int(p["y"])
        except Exception:  # noqa: BLE001
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            return sw - W - 24, sh - H - 70

    def _save_pos(self):
        try:
            POS_FILE.parent.mkdir(parents=True, exist_ok=True)
            safe_io.write_text(POS_FILE, json.dumps({"x": self.root.winfo_x(), "y": self.root.winfo_y()}), encoding="utf-8")
        except OSError:
            pass

    # ---------- мышь
    def _press(self, e):
        self.drag = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y(), False)

    def _move(self, e):
        if not self.drag:
            return
        sx, sy, wx, wy, _ = self.drag
        dx, dy = e.x_root - sx, e.y_root - sy
        if abs(dx) + abs(dy) > 4:
            self.drag = (sx, sy, wx, wy, True)
            self.root.geometry(f"+{wx + dx}+{wy + dy}")

    def _release(self, e):
        moved = self.drag and self.drag[4]
        self.drag = None
        if moved:
            self._save_pos()
        else:
            # одиночный клик — «сказать команду»; чуть ждём: вдруг это двойной клик
            self.root.after(280, self._single_click)

    def _double(self, e):
        self.dbl_at = time.time()
        show_jarvis()

    def _single_click(self):
        if time.time() - self.dbl_at > 0.45:
            self._cmd("ptt")

    def _menu(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)

    def _cmd(self, cmd):
        try:
            http("/api/overlay", {"cmd": cmd})
        except Exception:  # noqa: BLE001
            pass

    # ---------- данные от Джарвиса
    def _poll(self):
        try:
            self.state = http("/api/ui_state?v=" + ("1" if self.visible else "0"), timeout=1.0)
            self.fail_since = None
        except Exception:  # noqa: BLE001
            self.fail_since = self.fail_since or time.time()
            if time.time() - self.fail_since > 20:      # Джарвис выключен — выключаемся и мы
                self.root.destroy()
                return
        try:
            want = jarvis_hidden(self.when) if IS_WIN else True
        except Exception:  # noqa: BLE001
            want = True
        if want != self.visible:
            self.visible = want
            if want:
                self.root.deiconify()
                self.root.attributes("-topmost", True)
            else:
                self.root.withdraw()
        self.root.after(90 if self.visible else 400, self._poll)   # спрятан — спрашиваем реже

    # ---------- рисование
    def _frame(self):
        st = self.state
        mode = "off" if st.get("mic_off") and st.get("mode") in ("idle", None) else (st.get("mode") or "idle")
        t = time.time() - self.t0
        target = float(st.get("level") or 0)
        if mode == "idle" or mode == "off":
            target = 0.03 + 0.025 * math.sin(t * 1.2)
        elif mode == "thinking":
            target = 0.22 + 0.08 * math.sin(t * 5.0)
        self.level += (target - self.level) * 0.25
        goal = COLORS.get(mode, COLORS["idle"])
        self.color = [c + (g - c) * 0.12 for c, g in zip(self.color, goal)]

        spin = {"thinking": 0.05, "speaking": 0.025, "listening": 0.02}.get(mode, 0.008)
        self.angle += spin
        ca, sa = math.cos(self.angle), math.sin(self.angle)
        cx, cy = W / 2, SIZE / 2 + 4
        base = SIZE * 0.30 * (1 + self.level * 0.35)
        for (px, py, pz, ph), dot in zip(self.pts, self.dots):
            wob = 1 + 0.06 * math.sin(t * 2.0 + ph) + self.level * 0.25 * math.sin(t * 7 + ph * 3)
            x = (px * ca - pz * sa) * wob
            z = (px * sa + pz * ca) * wob
            y = py * wob
            depth = (z + 1.3) / 2.6                       # 0 — сзади, 1 — спереди
            r = 0.9 + 1.7 * depth + self.level * 1.2
            sx, sy = cx + x * base, cy + y * base
            k = 0.35 + 0.65 * depth
            col = "#%02x%02x%02x" % tuple(max(8, min(255, int(c * k))) for c in self.color)
            self.cv.coords(dot, sx - r, sy - r, sx + r, sy + r)
            self.cv.itemconfigure(dot, fill=col)
        rr = base * 1.25
        self.cv.coords(self.ring, cx - rr, cy - rr, cx + rr, cy + rr)
        ring_k = 0.18 + 0.25 * min(1, self.level)
        self.cv.itemconfigure(self.ring, outline="#%02x%02x%02x" % tuple(int(c * ring_k) + 6 for c in self.color))

        # подпись: «Слушаю…», распознанный текст, начало ответа
        text = st.get("text") or STATUS.get(mode, "")
        if mode == "off" and not text:
            text = "Микрофон выключен"
        if text != self.last_text:
            self.last_text, self.text_shown_at = text, time.time()
        if text and mode == "idle" and time.time() - self.text_shown_at > 5:
            text = ""                                       # после ответа подпись гаснет через 5 с
        if len(text) > 70:
            text = text[:68].rstrip() + "…"
        self.cv.itemconfigure(self.label, text=text)
        if text:
            bb = self.cv.bbox(self.label)
            if bb:
                self.cv.coords(self.pill, bb[0] - 10, bb[1] - 5, bb[2] + 10, bb[3] + 5)
        else:
            self.cv.coords(self.pill, 0, 0, 0, 0)
        self.root.after(33, self._frame)                    # ~30 кадров в секунду

    def run(self):
        self.root.mainloop()


def single_instance() -> bool:
    """Только один мини-шар (если Джарвиса перезапустили, а старый шар ещё жив)."""
    if not IS_WIN:
        return True
    global _MUTEX
    _MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, "JarvisMiniOrb")
    return ctypes.windll.kernel32.GetLastError() != 183      # ERROR_ALREADY_EXISTS


if __name__ == "__main__":
    if not single_instance():
        sys.exit(0)
    try:
        MiniOrb().run()
    except tk.TclError:
        pass
