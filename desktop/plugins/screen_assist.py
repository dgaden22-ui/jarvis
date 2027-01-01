"""Джарвис поверх приложений (08.12.2026): три ответа в вашем стиле, перевод, проверка фактов и мелкого шрифта.

Телефон: экран «Обвести» присылает текст экрана → команда screen_ai {mode, text, app}.
Компьютер: Ctrl+Alt+J — снимок активного окна → Gemini читает текст → маленькое окно с кнопками
«3 ответа», «Перевести», «Проверить»; ответ можно скопировать. Голосом/из живого разговора: [[screen_assist: replies]].
Ничего не отправляет сам: ответ только копируется (или вставляется в поле на телефоне), отправляете вы.
"""
from __future__ import annotations

import base64
import ctypes
import io
import os
import threading
from pathlib import Path

NAME = "screen_assist"
DESCRIPTION = ("помощник по экрану компьютера: снимок активного окна и действие. Аргумент: replies — три варианта "
               "ответа на переписку в стиле пользователя; translate — перевести текст окна; check — проверить факты, "
               "уловки и мелкий шрифт. Результат показывается в окошке и копируется по кнопке, сам ничего не отправляет.")
EXAMPLE = "[[screen_assist: replies]]"

ROOT = Path(__file__).resolve().parent.parent
STYLE = ROOT / "data" / "reply_style.txt"      # необязательно: примеры ваших сообщений — Джарвис подстроится под стиль
HOTKEY = ("ctrl+alt+J", 0x0002 | 0x0001, ord("J"))   # MOD_CONTROL | MOD_ALT

MODES = {
    "replies": "три ответа",
    "translate": "перевод",
    "check": "проверка",
}


def _style() -> str:
    try:
        s = STYLE.read_text(encoding="utf-8").strip()
        return ("\nПримеры того, как пишет пользователь (подражай манере, длине, обращению):\n" + s[:3000]) if s else ""
    except OSError:
        return ""


def ai(mode: str, text: str, app: str = "") -> dict:
    """Сердце: по тексту экрана → {replies:[3]} | {text}."""
    import llm
    text = (text or "").strip()[:12000]
    if not text:
        raise ValueError("на экране нет текста")
    where = f" (приложение: {app})" if app else ""
    if mode == "replies":
        system = ("Ты помогаешь пользователю ответить в переписке. По тексту экрана"
                  + where + " пойми, кто что написал последним, и предложи РОВНО три разных коротких ответа от его имени: "
                  "1) по делу и коротко, 2) тепло и подробнее, 3) вежливо отложить или уточнить. Пиши по-русски "
                  "(или на языке собеседника), естественно, без канцелярита и без подписи. Не выдумывай факты: "
                  "если ответ зависит от неизвестного, оставь место вида «[время]»." + _style()
                  + '\nВерни JSON: {"replies": ["…", "…", "…"], "about": "о чём переписка, 1 фраза"}')
        r = llm.ask_json(system, "Текст на экране:\n<<<\n" + text + "\n>>>")
        reps = [str(x).strip() for x in (r.get("replies") or []) if str(x).strip()][:3]
        if not reps:
            raise RuntimeError("ИИ не предложил ответов")
        return {"replies": reps, "about": str(r.get("about") or "")}
    if mode == "translate":
        ru = sum(1 for c in text if "а" <= c.lower() <= "я" or c in "ёЁ")
        letters = sum(1 for c in text if c.isalpha()) or 1
        to = "английский" if ru / letters > 0.5 else "русский"
        out = llm.ask(f"Переведи на {to} язык. Сохрани разбивку на сообщения/абзацы. Только перевод, без пояснений.", text)
        return {"text": out}
    if mode == "check":
        system = ("Проверь текст с экрана" + where + " как внимательный юрист и фактчекер. Коротко, по-русски, пунктами:\n"
                  "• Скрытые условия и мелкий шрифт (автопродление, списания, штрафы, сроки, отказ от прав).\n"
                  "• Манипуляции и логические уловки (давление срочностью, ложная дилемма, подмена понятий, "
                  "эмоциональные крючки) — с цитатой.\n• Утверждения, которые стоит перепроверить, и почему.\n"
                  "Если ничего подозрительного — так и скажи одной фразой. Не выдумывай: опирайся только на текст.")
        return {"text": llm.ask(system, text)}
    raise ValueError("неизвестный режим")


# ------------------------------------------------------------------ телефон
def m_screen_ai(p):
    return ai(str(p.get("mode") or ""), str(p.get("text") or ""), str(p.get("app") or ""))


METHODS = {"screen_ai": m_screen_ai}


# ------------------------------------------------------------------ компьютер: снимок активного окна
def _front():
    u32 = ctypes.windll.user32
    h = u32.GetForegroundWindow()
    n = u32.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(h, buf, n + 1)
    r = ctypes.wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    return buf.value, (max(r.left, 0), max(r.top, 0), r.right, r.bottom)


def _screen_text() -> tuple[str, str]:
    """Текст активного окна: снимок → Gemini переписывает дословно."""
    import ctypes.wintypes  # noqa: F401
    from PIL import ImageGrab
    import gemini_vision
    title, box = _front()
    img = ImageGrab.grab(bbox=box if box[2] > box[0] and box[3] > box[1] else None)
    s = min(1.0, 1600 / max(img.width, 1))
    if s < 1:
        img = img.resize((int(img.width * s), int(img.height * s)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=80)
    blocks = [{"type": "image", "source": {"media_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}]
    out = gemini_vision.describe(blocks, "Перепиши дословно весь текст в окне (переписку — с указанием, кто написал). "
                                         "Без описания интерфейса.")
    if not out:
        raise RuntimeError("не удалось прочитать экран (нужен Gemini)")
    return title, out


def _clip(text: str):
    try:
        import win_utils
        win_utils.set_clipboard(text)
    except Exception:  # noqa: BLE001
        pass


def _popup(title: str, mode: str, res: dict):
    """Маленькое окно поверх всех: варианты с кнопкой «Копировать». Если tkinter нет — первый вариант в буфер."""
    items = res.get("replies") or [res.get("text") or ""]
    try:
        import tkinter as tk
    except Exception:  # noqa: BLE001
        _clip(items[0])
        return
    w = tk.Tk()
    w.title(f"Джарвис — {MODES.get(mode, mode)}")
    w.attributes("-topmost", True)
    w.configure(bg="#0A1824")
    tk.Label(w, text=(title or "")[:80], fg="#7FA6BD", bg="#0A1824").pack(anchor="w", padx=10, pady=(8, 2))
    for i, t in enumerate(items):
        f = tk.Frame(w, bg="#10283A")
        f.pack(fill="x", padx=10, pady=4)
        box = tk.Text(f, height=min(12, max(2, len(t) // 60 + t.count("\n") + 1)), width=70, wrap="word",
                      bg="#10283A", fg="white", relief="flat", font=("Segoe UI", 10))
        box.insert("1.0", t)
        box.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        tk.Button(f, text="Копировать", command=lambda t=t: (_clip(t), w.destroy()),
                  bg="#46C8FF", relief="flat").pack(side="right", padx=6)
    tk.Button(w, text="Закрыть (Esc)", command=w.destroy, relief="flat").pack(pady=(2, 8))
    w.bind("<Escape>", lambda _e: w.destroy())
    w.mainloop()


def _menu():
    """Ctrl+Alt+J: выбор действия."""
    try:
        import tkinter as tk
    except Exception:  # noqa: BLE001
        threading.Thread(target=_do, args=("replies",), daemon=True).start()
        return
    w = tk.Tk()
    w.title("Джарвис")
    w.attributes("-topmost", True)
    w.configure(bg="#0A1824")
    tk.Label(w, text="Что сделать с этим окном?", fg="white", bg="#0A1824").pack(padx=12, pady=8)
    for k, label in (("replies", "💬 3 ответа"), ("translate", "🌐 Перевести"), ("check", "🔎 Проверить")):
        tk.Button(w, text=label, width=24, relief="flat", bg="#46C8FF",
                  command=lambda k=k: (w.destroy(), threading.Thread(target=_do, args=(k,), daemon=True).start())
                  ).pack(padx=12, pady=3)
    w.bind("<Escape>", lambda _e: w.destroy())
    w.mainloop()


def _do(mode: str):
    try:
        title, text = _screen_text()
        res = ai(mode, text, title)
        _popup(title, mode, res)
    except Exception as e:  # noqa: BLE001
        print(f"[экран] {mode}: {e}")
        try:
            import ctypes as c
            c.windll.user32.MessageBoxW(0, f"Не получилось: {e}", "Джарвис", 0x40000)
        except Exception:  # noqa: BLE001
            pass


def _hotkey_loop():
    import ctypes.wintypes as wt
    u32 = ctypes.windll.user32
    if not u32.RegisterHotKey(None, 0x4A41, HOTKEY[1] | 0x4000, HOTKEY[2]):   # MOD_NOREPEAT
        print("[экран] Ctrl+Alt+J занято другой программой")
        return
    print("[экран] Ctrl+Alt+J — помощник по экрану готов")
    msg = wt.MSG()
    while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == 0x0312:                       # WM_HOTKEY
            threading.Thread(target=_menu, daemon=True).start()


def start(_ctx):
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
    except Exception as e:  # noqa: BLE001
        print(f"[экран] телефон: {e}")
    if os.name == "nt":
        threading.Thread(target=_hotkey_loop, daemon=True, name="screen-hotkey").start()


def run(arg: str, ctx: dict):
    mode = (arg or "replies").strip().lower()
    mode = {"ответ": "replies", "ответы": "replies", "перевод": "translate", "перевести": "translate",
            "проверь": "check", "проверить": "check"}.get(mode, mode)
    if mode not in MODES:
        return "Скажите: ответы, перевод или проверка."
    threading.Thread(target=_do, args=(mode,), daemon=True).start()
    return "Смотрю на экран."
