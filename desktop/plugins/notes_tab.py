"""Вкладка «Заметки» в приложении (09.12.2026).

Активные заметки — как и раньше, в «Документы\\Заметки Джарвиса.txt» (одна строка «дд.мм.гггг чч:мм — текст»), поэтому
их видят окно Джарвиса, голосовое «запиши в заметки» и остальные умения. Выполненные (галочка) переезжают в архив
data/notes_archive.json — оттуда их можно вернуть.

Телефон: notes_list {archive}, notes_add {text}, notes_done {i, text}, notes_restore {id}, notes_del {i, text | id},
notes_edit {i, text, new}, notes_voice {text} — надиктовка сразу нескольких заметок (ИИ разбивает на отдельные,
время → ещё и напоминание), notes_from_screen {text, app, hint, picked} — заметка из переписки в мессенджере
(«Обвести» → «Заметка», «Поделиться → В заметки Джарвиса», голосом [[phone: note_screen; что записать]]).
Окно на ПК: static/notes_v1.js + POST /api/notes/<op> (маршрут добавляется при запуске). server.py не трогает.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

NAME = "notes_tab"
DESCRIPTION = ("заметки с галочкой «выполнено»: аргумент «done | часть текста» — отметить заметку выполненной (уйдёт в "
               "архив); «list» — назвать активные заметки; «split | надиктованный текст» — разбить надиктовку на "
               "отдельные заметки. Заметку из переписки на экране телефона — тегом [[phone: note_screen; что записать]].")
EXAMPLE = "[[notes_tab: done | позвонить поставщику]]"

ROOT = Path(__file__).resolve().parent.parent
FILE = Path.home() / "Documents" / "Заметки Джарвиса.txt"
ARCH = ROOT / "data" / "notes_archive.json"
LOCK = threading.Lock()

try:                      # на уровне модуля: FastAPI ищет тип Request среди глобальных имён (from __future__ annotations)
    from fastapi import Request
except Exception:  # noqa: BLE001
    Request = None  # type: ignore

APPS = {"whatsapp": "WhatsApp", "telegram": "Телеграм", "org.telegram": "Телеграм", "viber": "Viber", "vk": "ВК",
        "max": "MAX", "oneme": "MAX", "instagram": "Instagram", "sms": "СМС", "messaging": "СМС", "mms": "СМС"}


# ------------------------------------------------------------------ хранение
def _lines() -> list[str]:
    try:
        return [ln for ln in FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        return []


def _write(lines: list[str]):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _parse(i: int, ln: str) -> dict:
    when, sep, text = ln.partition(" — ")
    if not sep or len(when) > 20:
        when, text = "", ln
    return {"i": i, "when": when.strip(), "text": text.strip()}


def _arch() -> list[dict]:
    try:
        return json.loads(ARCH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _arch_save(items: list[dict]):
    ARCH.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(ARCH, json.dumps(items[-1000:], ensure_ascii=False, indent=1), encoding="utf-8")


def add(text: str) -> int:
    n = 0
    with LOCK:
        lines = _lines()
        for t in [x.strip() for x in str(text).split("\n") if x.strip()][:30]:
            lines.append(f"{datetime.now():%d.%m.%Y %H:%M} — {t[:1000]}")
            n += 1
        _write(lines)
    return n


def _find(lines: list[str], i, text: str) -> int:
    """Номер строки: по индексу, если текст совпадает, иначе ищем по тексту (файл могли поменять)."""
    text = (text or "").strip()
    try:
        i = int(i)
    except (TypeError, ValueError):
        i = -1
    if 0 <= i < len(lines) and (not text or _parse(i, lines[i])["text"] == text):
        return i
    if text:
        for k, ln in enumerate(lines):
            if _parse(k, ln)["text"] == text:
                return k
        low = text.lower()
        for k, ln in enumerate(lines):
            if low in ln.lower():
                return k
    return -1


def done(i, text: str) -> bool:
    with LOCK:
        lines = _lines()
        k = _find(lines, i, text)
        if k < 0:
            return False
        n = _parse(k, lines.pop(k))
        _write(lines)
        a = _arch()
        a.append({"id": f"{time.time():.6f}", "when": n["when"], "text": n["text"], "done": time.time()})
        _arch_save(a)
    return True


# ------------------------------------------------------------------ методы телефона
def m_list(p):
    if p.get("archive"):
        a = _arch()[::-1][:300]
        return {"items": [{**x, "done_s": datetime.fromtimestamp(x.get("done") or 0).strftime("%d.%m.%Y %H:%M")} for x in a]}
    lines = _lines()
    return {"items": [_parse(i, ln) for i, ln in enumerate(lines)][::-1], "archived": len(_arch())}


def m_add(p):
    n = add(str(p.get("text") or ""))
    return {"ok": n > 0, "added": n}


def m_done(p):
    return {"ok": done(p.get("i"), str(p.get("text") or ""))}


def m_restore(p):
    with LOCK:
        a = _arch()
        for k, x in enumerate(a):
            if x.get("id") == str(p.get("id")):
                a.pop(k)
                _arch_save(a)
                lines = _lines()
                lines.append(f"{x.get('when') or datetime.now().strftime('%d.%m.%Y %H:%M')} — {x.get('text')}")
                _write(lines)
                return {"ok": True}
    return {"ok": False}


def m_del(p):
    with LOCK:
        if p.get("id"):
            a = _arch()
            b = [x for x in a if x.get("id") != str(p["id"])]
            _arch_save(b)
            return {"ok": len(b) < len(a)}
        lines = _lines()
        k = _find(lines, p.get("i"), str(p.get("text") or ""))
        if k < 0:
            return {"ok": False}
        lines.pop(k)
        _write(lines)
    return {"ok": True}


def m_edit(p):
    new = str(p.get("new") or "").strip()
    if not new:
        return {"ok": False}
    with LOCK:
        lines = _lines()
        k = _find(lines, p.get("i"), str(p.get("text") or ""))
        if k < 0:
            return {"ok": False}
        n = _parse(k, lines[k])
        lines[k] = f"{n['when'] or datetime.now().strftime('%d.%m.%Y %H:%M')} — {new[:1000]}"
        _write(lines)
    return {"ok": True}


def split(text: str) -> dict:
    """Надиктовка → отдельные заметки (+ напоминания, если названо время)."""
    import llm
    now = datetime.now()
    system = ("Пользователь надиктовал сразу несколько заметок одним потоком. Сейчас " + now.strftime("%Y-%m-%d %H:%M, %A") +
              ". Раздели на отдельные самостоятельные заметки и верни JSON:\n"
              "{\"notes\": [\"каждая заметка отдельной короткой фразой, как записал бы сам человек\"],"
              " \"reminders\": [{\"when\": \"YYYY-MM-DD HH:MM\", \"text\": \"о чём напомнить\"}]}\n"
              "Покупки объединяй в одну заметку «Купить: …». Напоминание — только если назван день или время "
              "(заметку при этом тоже оставь). Ничего не выдумывай, не теряй подробностей (имена, телефоны, суммы).")
    r = llm.ask_json(system, text[:15000])
    notes = [str(x).strip() for x in r.get("notes") or [] if str(x).strip()]
    if not notes:
        notes = [text.strip()]
    add("\n".join(n.replace("\n", " ") for n in notes))
    rem = 0
    core = getattr(sys.modules.get("__main__"), "CORE", None)
    for x in r.get("reminders") or []:
        try:
            due = datetime.strptime(str(x.get("when")), "%Y-%m-%d %H:%M").timestamp()
            if due > time.time() and core is not None and str(x.get("text") or "").strip():
                core.reminders.add(due, str(x["text"]).strip())
                rem += 1
        except (ValueError, TypeError, AttributeError):
            pass
    msg = f"Записал заметок: {len(notes)}" + (f", напоминаний: {rem}" if rem else "") + "."
    return {"ok": True, "notes": notes, "reminders": rem, "text": msg}


def m_voice(p):
    t = str(p.get("text") or "").strip()
    if len(t) < 2:
        return {"ok": False, "text": "Не расслышал."}
    return split(t)


def _app_name(pkg: str) -> str:
    pkg = (pkg or "").lower()
    for k, v in APPS.items():
        if k in pkg:
            return v
    return ""


def from_screen(text: str, app: str = "", hint: str = "", picked: bool = False) -> dict:
    """Переписка/сообщение → одна заметка: кто, что хочет (запись, перенос, вопрос), когда, телефон."""
    import llm
    src = _app_name(app)
    system = ("Это текст с экрана телефона пользователя (стоматологическая клиника; часто пишут пациенты, чтобы "
              "записаться)" + (f", мессенджер {src}" if src else "") + ". " +
              ("Пользователь выделил именно этот фрагмент. " if picked else
               "На экране переписка: важны последние сообщения собеседника. ") +
              (f"Пользователь просит записать: «{hint}». " if hint else "") +
              "Сделай ОДНУ короткую заметку для себя: кто (имя как в чате), чего хочет (записаться, перенести, "
              "вопрос, оплата…), к какому врачу/процедуре, на когда, телефон если есть. Верни JSON: "
              "{\"note\": \"текст заметки\"}. Не выдумывай того, чего нет на экране.")
    r = llm.ask_json(system, (text or "")[:12000])
    note = str(r.get("note") or "").strip() or (hint or text[:300]).strip()
    if src and src.lower() not in note.lower():
        note += f" ({src})"
    add(note.replace("\n", " "))
    return {"ok": True, "note": note, "text": "📝 В заметках: " + note}


def m_from_screen(p):
    return from_screen(str(p.get("text") or ""), str(p.get("app") or ""), str(p.get("hint") or ""), bool(p.get("picked")))


METHODS = {"notes_list": m_list, "notes_add": m_add, "notes_done": m_done, "notes_restore": m_restore,
           "notes_del": m_del, "notes_edit": m_edit, "notes_voice": m_voice, "notes_from_screen": m_from_screen}


def _routes():
    """Окно Джарвиса на ПК (static/notes_v1.js): POST /api/notes/<list|add|done|restore|del|edit|voice> — то же, что телефон."""
    srv = sys.modules.get("__main__")
    app = getattr(srv, "app", None)
    if app is None or getattr(app, "_notes_tab", False):
        return
    async def route(op: str, request: Request):
        f = METHODS.get("notes_" + op)
        if f is None:
            return {"ok": False, "error": "нет такой команды"}
        try:
            p = await request.json()
        except Exception:  # noqa: BLE001
            p = {}
        import asyncio
        try:
            r = await asyncio.to_thread(f, p if isinstance(p, dict) else {})
        except Exception as e:  # noqa: BLE001
            print(f"[заметки] окно: {op} — ошибка: {e}")
            return {"ok": False, "error": str(e)[:200]}
        if op != "list":
            print(f"[заметки] окно: {op} → {r.get('ok') if isinstance(r, dict) else r}")
        return r

    app.add_api_route("/api/notes/{op}", route, methods=["POST"])
    app._notes_tab = True


def start(_ctx):
    try:
        _routes()
    except Exception as e:  # noqa: BLE001
        print(f"[заметки] окно: {e}")
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
        print("[телефон] вкладка «Заметки»: галочки, архив, надиктовка, заметка из мессенджера — готово")
    except Exception as e:  # noqa: BLE001
        print(f"[заметки] {e}")


def run(arg: str, ctx: dict):
    cmd, _, rest = (arg or "").partition("|")
    cmd, rest = cmd.strip().lower(), rest.strip()
    if cmd in ("done", "выполнено", "готово"):
        return "Отметил выполненной, она в архиве." if rest and done(-1, rest) else f"Не нашёл заметку «{rest}»."
    if cmd in ("split", "разбей"):
        return split(rest)["text"] if rest else "Надиктуйте заметки."
    items = [_parse(i, ln)["text"] for i, ln in enumerate(_lines())]
    return ("Заметки: " + "; ".join(items[-10:]) + ".") if items else "Заметок нет."
