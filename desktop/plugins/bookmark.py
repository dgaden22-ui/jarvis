"""Голосовые закладки (08.12.2026): поток мыслей до 3 минут → Джарвис раскладывает по полкам.

Покупки — в «Список покупок» (data/shopping.json, видно во вкладке «Сегодня» как заметка), задачи и идеи — в заметки
с пометкой проекта, напоминания со временем — в напоминания, мысли — в «Дневник Джарвиса.txt» (Документы),
факты о себе — в автопамять (если включена). Телефон: команда bookmark {text}; голосом/в живом разговоре:
[[bookmark: текст]]. Ничего не отправляет и не удаляет.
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
import time
from datetime import datetime
from pathlib import Path

NAME = "bookmark"
DESCRIPTION = ("голосовая закладка: длинная надиктовка «потоком» — разложить по полкам (покупки, задачи и идеи по "
               "проектам, напоминания со временем, дневник). Аргумент — весь надиктованный текст как есть.")
EXAMPLE = "[[bookmark: купить молоко, завтра в 10 позвонить поставщику, идея для сайта клиники — отзывы с фото]]"

ROOT = Path(__file__).resolve().parent.parent
SHOP = ROOT / "data" / "shopping.json"
DIARY = Path.home() / "Documents" / "Дневник Джарвиса.txt"
NOTES = Path.home() / "Documents" / "Заметки Джарвиса.txt"


def _note(text: str):
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    with NOTES.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%d.%m.%Y %H:%M} — {text.strip()}\n")


def sort(text: str, core=None) -> dict:
    import llm
    now = datetime.now()
    system = ("Разложи надиктованный поток мыслей по полкам. Сейчас " + now.strftime("%Y-%m-%d %H:%M, %A") +
              ". Верни JSON:\n{\"shopping\": [\"что купить\"], \"tasks\": [{\"text\": \"…\", \"project\": \"проект или пусто\"}],"
              " \"ideas\": [{\"text\": \"…\", \"project\": \"…\"}], \"reminders\": [{\"when\": \"YYYY-MM-DD HH:MM\", \"text\": \"…\"}],"
              " \"diary\": \"мысли и настроение связным текстом или пусто\", \"facts\": [\"устойчивые факты о пользователе\"],"
              " \"summary\": \"одна фраза: что куда разложено\"}\n"
              "Напоминание — только если названо время или день. Ничего не выдумывай, пиши кратко, по-русски.")
    r = llm.ask_json(system, text[:15000])
    done = []
    shop = [str(x).strip() for x in r.get("shopping") or [] if str(x).strip()]
    if shop:
        try:
            cur = json.loads(SHOP.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = []
        cur += [{"text": s, "ts": time.time()} for s in shop]
        SHOP.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(SHOP, json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
        _note("Купить: " + ", ".join(shop))
        done.append(f"покупки: {len(shop)}")
    for kind, label in (("tasks", "Задача"), ("ideas", "Идея")):
        items = [x for x in r.get(kind) or [] if isinstance(x, dict) and str(x.get("text") or "").strip()]
        for x in items:
            pr = str(x.get("project") or "").strip()
            _note(f"{label}{' (' + pr + ')' if pr else ''}: {x['text'].strip()}")
        if items:
            done.append(f"{'задачи' if kind == 'tasks' else 'идеи'}: {len(items)}")
    rem = 0
    for x in r.get("reminders") or []:
        try:
            due = datetime.strptime(str(x.get("when")), "%Y-%m-%d %H:%M").timestamp()
            if due > time.time() and core is not None and str(x.get("text") or "").strip():
                core.reminders.add(due, str(x["text"]).strip())
                rem += 1
        except (ValueError, TypeError, AttributeError):
            pass
    if rem:
        done.append(f"напоминания: {rem}")
    diary = str(r.get("diary") or "").strip()
    if diary:
        DIARY.parent.mkdir(parents=True, exist_ok=True)
        with DIARY.open("a", encoding="utf-8") as f:
            f.write(f"\n{now:%d.%m.%Y %H:%M}\n{diary}\n")
        done.append("дневник")
    facts = [str(x).strip() for x in r.get("facts") or [] if str(x).strip()]
    if facts:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("jarvis_memory_auto_bm", ROOT / "plugins" / "memory_auto.py")
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            n = sum(1 for f in facts if m.add(f, "закладка", "голосовая закладка"))
            if n:
                done.append(f"в память: {n}")
        except Exception as e:  # noqa: BLE001
            print(f"[закладка] память: {e}")
    return {"summary": str(r.get("summary") or ""), "done": done, "raw": r}


def m_bookmark(p):
    import sys
    srv = sys.modules.get("__main__")
    core = getattr(srv, "CORE", None)
    res = sort(str(p.get("text") or ""), core)
    res.pop("raw", None)
    return res


METHODS = {"bookmark": m_bookmark}


def start(_ctx):
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
    except Exception as e:  # noqa: BLE001
        print(f"[закладка] {e}")


def run(arg: str, ctx: dict):
    if len((arg or "").strip()) < 3:
        return "Надиктуйте, что запомнить."
    try:
        r = sort(arg, ctx.get("core"))
    except Exception as e:  # noqa: BLE001
        return f"Не разложил: {e}"
    return ("Разложил: " + ", ".join(r["done"]) + ".") if r["done"] else "Ничего не нашёл, что разложить."
