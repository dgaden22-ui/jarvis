"""Прозрачный слой поверх всех окон и экстренная пауза агента (18.12.2026).

Отдельный фоновый процесс (pythonw overlay.py), один на компьютер. Его запускает overlay_client.py по первой просьбе.
Что умеет:
  • рисует поверх любых программ рамки, стрелки, кружки и подписи — показать пользователю, куда нажать, или что
    сейчас делает агент. Клики мышью проходят сквозь слой (WS_EX_TRANSPARENT), программы работают как обычно;
    в снимки экрана слой не попадает (SetWindowDisplayAffinity), а где Windows этого не умеет — прячется на время снимка;
  • пока агент работает с экраном (screen_* в screen_core.py), вверху плашка «Джарвис работает на экране» и
    включена охрана: пользователь двинул мышью, щёлкнул, покрутил колесо или нажал клавишу (Esc и любую другую) —
    агент сразу на паузе. Свои действия агент делает через SendInput, Windows помечает их «injected» — их охрана
    не считает. Появляется панель «Продолжить / Остановить агента».
Связь: TCP 127.0.0.1:8768, одна строка JSON на соединение, в ответ одна строка JSON. Команды — см. handle().
Только стандартный Python (tkinter + ctypes): новых библиотек не нужно.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import queue
import socket
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

VERSION = 1
PORT = 8768
ROOT = Path(__file__).resolve().parent
LOG = ROOT / "data" / "overlay.log"
KEY = "#010203"                       # «прозрачный» цвет окна-слоя
ORANGE, DARK, WHITE, GREEN = "#FF7A00", "#1B1B1F", "#FFFFFF", "#22C55E"
ACTIVE_TTL = 120.0                    # нет действий агента столько секунд — охрана выключается сама
MOVE_PX = 25                          # на сколько пикселей пользователь должен сдвинуть мышь, чтобы это была пауза
RESUME_GRACE = 3.0                    # после «Продолжить» — столько секунд не следим (рука уходит с мыши)

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
u32.SetWindowsHookExW.restype = ctypes.c_void_p
u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
u32.CallNextHookEx.restype = LRESULT
u32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
u32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
u32.GetAncestor.restype = wintypes.HWND
u32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
u32.PostThreadMessageW.argtypes = [wintypes.DWORD, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, ctypes.c_uint, ctypes.c_uint]
k32.GetModuleHandleW.restype = wintypes.HMODULE
k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]


class MSLL(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class KBLL(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


def log(msg: str):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%d.%m %H:%M:%S')} {msg}\n")
    except OSError:
        pass


# ====================================================================== охрана: мышь и клавиатура пользователя
class Guard:
    """Низкоуровневые хуки Windows в своём потоке. Включены только пока агент работает с экраном."""

    def __init__(self, on_user):
        self.on_user = on_user            # вызывается (из потока хука) с причиной: «мышь», «Esc», «клавиша»
        self.tid = 0
        self.thread: threading.Thread | None = None
        self.mute_until = 0.0             # до этого времени события не считаем
        self.anchor = None                # (x, y, t) — откуда началось движение
        self._procs = []

    @property
    def on(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self):
        if self.on:
            return
        self.anchor = None
        self.thread = threading.Thread(target=self._loop, daemon=True, name="guard")
        self.thread.start()

    def stop(self):
        if self.on and self.tid:
            u32.PostThreadMessageW(self.tid, 0x0012, 0, 0)        # WM_QUIT
            self.thread.join(1.0)
        self.thread, self.tid = None, 0

    def mute(self, sec: float):
        self.mute_until = max(self.mute_until, time.time() + sec)
        self.anchor = None

    def _fire(self, why: str):
        try:
            self.on_user(why)
        except Exception as e:  # noqa: BLE001
            log(f"охрана: {e}")

    def _mouse(self, code, wp, lp):
        try:
            if code == 0:
                m = ctypes.cast(lp, ctypes.POINTER(MSLL)).contents
                if not (m.flags & 0x3) and time.time() >= self.mute_until:      # LLMHF_INJECTED | LOWER_IL_INJECTED
                    if wp == 0x0200:                                             # WM_MOUSEMOVE
                        now = time.time()
                        a = self.anchor
                        if not a or now - a[2] > 1.0:
                            self.anchor = (m.x, m.y, now)
                        elif abs(m.x - a[0]) + abs(m.y - a[1]) >= MOVE_PX:
                            self.anchor = None
                            self._fire("мышь")
                    elif wp in (0x0201, 0x0204, 0x0207, 0x020A, 0x020E):         # кнопки и колесо
                        self._fire("мышь")
        except Exception:  # noqa: BLE001
            pass
        return u32.CallNextHookEx(None, code, wp, lp)

    def _key(self, code, wp, lp):
        try:
            if code == 0 and wp in (0x0100, 0x0104):                             # WM_KEYDOWN, WM_SYSKEYDOWN
                k = ctypes.cast(lp, ctypes.POINTER(KBLL)).contents
                if not (k.flags & 0x10) and time.time() >= self.mute_until:      # LLKHF_INJECTED
                    self._fire("Esc" if k.vk == 0x1B else "клавиша")
        except Exception:  # noqa: BLE001
            pass
        return u32.CallNextHookEx(None, code, wp, lp)

    def _loop(self):
        self.tid = k32.GetCurrentThreadId()
        mp, kp = HOOKPROC(self._mouse), HOOKPROC(self._key)
        self._procs = [mp, kp]                                   # держим ссылки, иначе сборщик мусора их удалит
        hm = u32.SetWindowsHookExW(14, mp, k32.GetModuleHandleW(None), 0)     # WH_MOUSE_LL
        hk = u32.SetWindowsHookExW(13, kp, k32.GetModuleHandleW(None), 0)     # WH_KEYBOARD_LL
        if not hm or not hk:
            log(f"охрана: не смог поставить хуки ({ctypes.get_last_error()})")
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for h in (hm, hk):
            if h:
                u32.UnhookWindowsHookEx(h)


# ====================================================================== окно-слой
class Overlay:
    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.q: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.items: list[dict] = []            # что нарисовать: {type, ..., until}
        self.active_until = 0.0                # агент работает с экраном до этого времени
        self.action = ""                       # что агент делает сейчас (для плашки)
        self.paused = False
        self.pause_why = ""
        self.stop_req = False                  # пользователь нажал «Остановить агента»
        self.resume_at = 0.0                   # отсчёт «Продолжить через 3…2…1»
        self.hold = False                      # окно-вопрос агента: пользователь отвечает мышью — это не пауза
        self.hidden_for_capture = 0.0
        self.excluded = False                  # слой не попадает в снимки сам (Windows 10 2004+)
        self.guard = Guard(self._user_moved)

        self.root = tk.Tk()
        self.root.withdraw()
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        self.vx, self.vy, self.vw, self.vh = vx, vy, vw, vh

        # 1) прозрачный слой во весь (виртуальный) экран
        self.layer = tk.Toplevel(self.root)
        self.layer.overrideredirect(True)
        self.layer.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.layer.configure(bg=KEY)
        self.layer.attributes("-transparentcolor", KEY)
        self.layer.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.layer, bg=KEY, highlightthickness=0, width=vw, height=vh)
        self.canvas.pack(fill="both", expand=True)
        self.layer.withdraw()

        # 2) панель паузы — её можно нажимать
        self.panel = tk.Toplevel(self.root)
        self.panel.overrideredirect(True)
        self.panel.attributes("-topmost", True)
        self.panel.configure(bg=DARK, highlightbackground=ORANGE, highlightthickness=2)
        self.p_text = tk.Label(self.panel, text="", bg=DARK, fg=WHITE, font=("Segoe UI", -18, "bold"),
                               justify="left", padx=16, pady=10)
        self.p_text.pack(side="top", anchor="w")
        row = tk.Frame(self.panel, bg=DARK)
        row.pack(side="top", fill="x", padx=12, pady=(0, 12))
        tk.Button(row, text="▶  Продолжить", command=self._resume, bg=GREEN, fg=WHITE, relief="flat",
                  font=("Segoe UI", -16, "bold"), padx=14, pady=6, cursor="hand2").pack(side="left")
        tk.Button(row, text="■  Остановить агента", command=self._stop_agent, bg="#E5484D", fg=WHITE, relief="flat",
                  font=("Segoe UI", -16, "bold"), padx=14, pady=6, cursor="hand2").pack(side="left", padx=(10, 0))
        self.panel.withdraw()

        self.root.update_idletasks()
        self._setup_layer_styles()
        self.phase = 0.0
        self.root.after(50, self._tick)

    # ---------------------------------------------------------------- стили окон Windows
    def _hwnd(self, w) -> int:
        return u32.GetAncestor(w.winfo_id(), 2) or w.winfo_id()             # GA_ROOT

    def _setup_layer_styles(self):
        self.layer.deiconify()
        self.layer.update_idletasks()
        h = self._hwnd(self.layer)
        ex = u32.GetWindowLongW(h, -20)
        # LAYERED | TRANSPARENT (клики насквозь) | TOOLWINDOW (нет на панели задач) | NOACTIVATE | TOPMOST
        u32.SetWindowLongW(h, -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000 | 0x8)
        try:
            self.excluded = bool(u32.SetWindowDisplayAffinity(h, 0x11))      # WDA_EXCLUDEFROMCAPTURE
        except Exception:  # noqa: BLE001
            self.excluded = False
        ph = self._hwnd(self.panel)
        self.panel.deiconify()
        self.panel.update_idletasks()
        ph = self._hwnd(self.panel)
        u32.SetWindowLongW(ph, -20, u32.GetWindowLongW(ph, -20) | 0x80 | 0x08000000)
        try:
            u32.SetWindowDisplayAffinity(ph, 0x11)
        except Exception:  # noqa: BLE001
            pass
        self.panel.withdraw()
        self.layer.withdraw()
        log(f"слой готов: экран {self.vw}×{self.vh}{'' if self.excluded else ', в снимки попадает — буду прятаться'}")

    # ---------------------------------------------------------------- охрана
    def _user_moved(self, why: str):
        """Из потока хука: пользователь взялся за мышь/клавиатуру."""
        with self.lock:
            if self.paused or self.hold or time.time() > self.active_until:
                return
            self.paused, self.pause_why, self.resume_at = True, why, 0.0
        log(f"пауза: {why}")
        self.q.put(("refresh", None))

    def _resume(self):
        with self.lock:
            self.resume_at = time.time() + RESUME_GRACE
        self.guard.mute(RESUME_GRACE + 0.5)

    def _stop_agent(self):
        with self.lock:
            self.stop_req, self.paused, self.resume_at = True, False, 0.0
            self.active_until = 0.0
        log("пользователь остановил агента")
        threading.Thread(target=_stop_jarvis_agent, daemon=True).start()

    # ---------------------------------------------------------------- команды
    def handle(self, m: dict) -> dict:
        cmd = m.get("cmd")
        now = time.time()
        if cmd == "hello":
            return {"ok": True, "version": VERSION, "excluded": self.excluded}
        if cmd == "status":
            with self.lock:
                if self.resume_at and now >= self.resume_at:
                    self.paused, self.resume_at = False, 0.0
                return {"ok": True, "paused": self.paused, "why": self.pause_why, "stopped": self.stop_req,
                        "active": now < self.active_until, "excluded": self.excluded}
        if cmd == "agent":                          # агент начал/продолжает (state=active) или закончил (idle)
            with self.lock:
                if m.get("state") == "idle":
                    self.active_until, self.paused, self.resume_at, self.stop_req = 0.0, False, 0.0, False
                    self.action = ""
                else:
                    if not (now < self.active_until):
                        self.stop_req = False       # новая работа — прежний «стоп» уже отработан
                    self.active_until = now + ACTIVE_TTL
                    self.action = str(m.get("action") or "")[:120]
                if m.get("inject_ms"):              # агент сейчас сам двинет мышь/нажмёт — не считать это пользователем
                    self.guard.mute(float(m["inject_ms"]) / 1000)
            self.q.put(("refresh", None))
            return self.handle({"cmd": "status"})
        if cmd == "hold":                          # окно-вопрос: пользователь отвечает мышью
            with self.lock:
                self.hold = bool(m.get("on"))
            if not self.hold:
                self.guard.mute(1.5)
            return {"ok": True}
        if cmd == "show":
            sec = float(m.get("seconds") or 8)
            new = []
            for it in m.get("items") or []:
                if isinstance(it, dict) and it.get("type") in ("box", "arrow", "dot"):
                    it = dict(it)
                    it["until"] = now + sec
                    new.append(it)
            with self.lock:
                if not m.get("add"):
                    self.items = []
                self.items += new
            self.q.put(("refresh", None))
            return {"ok": True, "shown": len(new)}
        if cmd == "clear":
            with self.lock:
                self.items = []
            self.q.put(("refresh", None))
            return {"ok": True}
        if cmd in ("capture_begin", "capture_end"):
            if self.excluded:
                return {"ok": True}
            ev = threading.Event()
            self.q.put((cmd, ev))
            ev.wait(0.6)
            return {"ok": True}
        if cmd == "quit":
            self.q.put(("quit", None))
            return {"ok": True}
        return {"ok": False, "error": f"нет команды {cmd}"}

    # ---------------------------------------------------------------- рисование
    def _tick(self):
        try:
            while True:
                what, ev = self.q.get_nowait()
                if what == "quit":
                    self.guard.stop()
                    self.root.destroy()
                    return
                if what == "capture_begin":
                    self.hidden_for_capture = time.time() + 3       # клиент пропал — через 3 с покажемся сами
                    self.layer.withdraw()
                    self.root.update_idletasks()
                    self.root.after(60, ev.set)
                elif what == "capture_end":
                    self.hidden_for_capture = 0.0
                    ev.set()
        except queue.Empty:
            pass
        except Exception as e:  # noqa: BLE001
            log(f"tick: {e}")
        try:
            self._draw()
        except Exception as e:  # noqa: BLE001
            log(f"draw: {e}")
        busy = bool(self.items) or time.time() < self.active_until
        self.root.after(60 if busy else 200, self._tick)

    def _draw(self):
        now = time.time()
        with self.lock:
            self.items = [i for i in self.items if i["until"] > now]
            items = list(self.items)
            active = now < self.active_until
            if not active and (self.paused or self.resume_at):
                self.paused, self.resume_at = False, 0.0
            if self.resume_at and now >= self.resume_at:
                self.paused, self.resume_at = False, 0.0
            paused, resume_at, action, why = self.paused, self.resume_at, self.action, self.pause_why
        # охрана включена, пока агент работает с экраном
        if active and not self.guard.on:
            self.guard.start()
        elif not active and self.guard.on:
            self.guard.stop()

        c = self.canvas
        c.delete("all")
        self.phase = (self.phase + 0.18) % (2 * math.pi)
        pulse = (math.sin(self.phase) + 1) / 2                     # 0..1
        for it in items:
            self._item(it, pulse)
        if active:
            if paused:
                txt = "❚❚  Агент на паузе — компьютер ваш"
            else:
                txt = "◉  Джарвис работает на экране" + (f": {action}" if action else "") + \
                      "   ·   двиньте мышью или Esc — пауза"
            self._banner(txt, paused)
        show_layer = (items or active) and now >= self.hidden_for_capture
        if show_layer:
            if self.layer.state() == "withdrawn":
                self.layer.deiconify()
                self.layer.lift()
                self.layer.attributes("-topmost", True)
        elif self.layer.state() != "withdrawn":
            self.layer.withdraw()

        # панель паузы
        if active and (paused or resume_at):
            left = max(0, math.ceil(resume_at - now)) if resume_at else 0
            self.p_text.configure(text=(f"Продолжаю через {left}… уберите руку с мыши" if resume_at else
                                        f"❚❚  Агент на паузе: вы взялись за {'мышь' if why == 'мышь' else 'клавиатуру'}.\n"
                                        "Работайте спокойно. Когда закончите — нажмите «Продолжить»."))
            if self.panel.state() == "withdrawn":
                self.panel.update_idletasks()
                pw = self.panel.winfo_reqwidth()
                sw = u32.GetSystemMetrics(0)
                self.panel.geometry(f"+{max(0, (sw - pw) // 2)}+64")      # под плашкой вверху экрана
                self.panel.deiconify()
                self.panel.lift()
                self.panel.attributes("-topmost", True)
        elif self.panel.state() != "withdrawn":
            self.panel.withdraw()

    def _xy(self, x, y):
        return float(x) - self.vx, float(y) - self.vy

    def _label(self, x, y, text, anchor="sw", color=ORANGE):
        if not text:
            return
        c = self.canvas
        t = c.create_text(x, y, text=str(text)[:80], anchor=anchor, fill=WHITE, font=("Segoe UI", -20, "bold"))
        b = c.bbox(t)
        if b:
            bg = c.create_rectangle(b[0] - 10, b[1] - 6, b[2] + 10, b[3] + 6, fill=DARK, outline=color, width=2)
            c.tag_lower(bg, t)

    def _item(self, it: dict, pulse: float):
        c = self.canvas
        color = str(it.get("color") or ORANGE)
        if it["type"] == "box":
            l, t, r, b = (float(v) for v in it["rect"])
            (l, t), (r, b) = self._xy(l, t), self._xy(r, b)
            g = 4 + 6 * pulse
            c.create_rectangle(l - g - 3, t - g - 3, r + g + 3, b + g + 3, outline=DARK, width=7)
            c.create_rectangle(l - g, t - g, r + g, b + g, outline=color, width=4)
            if it.get("arrow", True):
                top = t < 170                                     # у верхнего края — стрелка снизу
                self._arrow((l + r) / 2, (b + g + 4) if top else (t - g - 4), it, color, below=top)
            elif it.get("label"):
                self._label(l - g, t - g - 8, it["label"], "sw", color)
        elif it["type"] == "dot":
            x, y = self._xy(*it["at"])
            rad = 14 + 10 * pulse
            c.create_oval(x - rad - 3, y - rad - 3, x + rad + 3, y + rad + 3, outline=DARK, width=6)
            c.create_oval(x - rad, y - rad, x + rad, y + rad, outline=color, width=4)
            c.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline=DARK)
            if it.get("arrow"):
                self._arrow(x, y - rad - 4, it, color, below=(y < 200))
            elif it.get("label"):
                self._label(x + rad + 8, y - rad, it["label"], "sw", color)
        elif it["type"] == "arrow":
            x, y = self._xy(*it["to"])
            self._arrow(x, y, it, color, frm=self._xy(*it["from"]) if it.get("from") else None)

    def _arrow(self, x, y, it, color, below=False, frm=None):
        """Стрелка, упирающаяся остриём в (x, y). По умолчанию приходит сверху-слева (снизу, если цель у верха)."""
        bob = 8 * math.sin(self.phase)                           # стрелка «кивает» к цели
        if frm:
            fx, fy = frm
        else:
            dx = -110 if x > 260 else 110
            fx, fy = x + dx, (y + 130) if below else (y - 130)
        vx, vy = x - fx, y - fy
        n = math.hypot(vx, vy) or 1
        tx, ty = x - vx / n * bob, y - vy / n * bob
        c = self.canvas
        c.create_line(fx, fy, tx, ty, fill=DARK, width=12, arrow="last", arrowshape=(30, 36, 14), capstyle="round")
        c.create_line(fx, fy, tx, ty, fill=color, width=7, arrow="last", arrowshape=(26, 31, 11), capstyle="round")
        if it.get("label"):
            self._label(fx + (-6 if vx > 0 else 6), fy + (-6 if not below else 6),
                        it["label"], ("se" if vx > 0 else "sw") if not below else ("ne" if vx > 0 else "nw"), color)

    def _banner(self, text: str, paused: bool):
        c = self.canvas
        sw = u32.GetSystemMetrics(0)                             # основной монитор
        x, y = sw / 2 - self.vx, 18 - self.vy
        t = c.create_text(x, y, text=text, anchor="n", fill=WHITE, font=("Segoe UI", -17, "bold"))
        b = c.bbox(t)
        if b:
            bg = c.create_rectangle(b[0] - 16, b[1] - 8, b[2] + 16, b[3] + 8, fill=DARK,
                                    outline=("#E5484D" if paused else ORANGE), width=2)
            c.tag_lower(bg, t)

    def run(self):
        self.root.mainloop()


def _stop_jarvis_agent():
    """«Остановить агента» на панели — то же, что «агент, стоп»."""
    try:
        import urllib.request
        port = 8765
        try:
            port = int(json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("port", 8765))
        except Exception:  # noqa: BLE001
            pass
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/browser/stop", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        log(f"стоп агента: {e}")


def serve(ov: Overlay, srv: socket.socket):
    def one(conn):
        try:
            conn.settimeout(3)
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < 200000:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
            try:
                ans = ov.handle(json.loads(buf.decode("utf-8") or "{}"))
            except Exception as e:  # noqa: BLE001
                ans = {"ok": False, "error": str(e)[:200]}
            conn.sendall((json.dumps(ans, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError:
            pass
        finally:
            conn.close()

    while True:
        try:
            conn, _ = srv.accept()
        except OSError:
            return
        threading.Thread(target=one, args=(conn,), daemon=True).start()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)        # настоящие пиксели — как у screen_core и UI Automation
    except Exception:  # noqa: BLE001
        try:
            u32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind(("127.0.0.1", PORT))
    except OSError:
        return                                                # уже запущен
    srv.listen(16)
    try:
        ov = Overlay()
    except Exception as e:  # noqa: BLE001
        log(f"не запустился: {e!r}")
        srv.close()
        return
    threading.Thread(target=serve, args=(ov, srv), daemon=True).start()
    log(f"запущен (v{VERSION}, pid {os.getpid()})")
    ov.run()
    srv.close()


if __name__ == "__main__":
    if "--test" in sys.argv:                                  # проверка руками: рамка, стрелка и плашка на 6 секунд
        import overlay_client as oc
        oc.show([{"type": "box", "rect": [300, 300, 600, 380], "label": "Вот здесь"},
                 {"type": "dot", "at": [900, 500], "label": "И тут", "arrow": True}], seconds=6)
    else:
        main()
