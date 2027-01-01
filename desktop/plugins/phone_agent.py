"""Действия в приложениях телефона и обучение по демонстрации (08.12.2026).

Телефон (служба спецвозможностей JarvisA11y) присылает снимок экрана в виде списка элементов → app_step решает
следующий шаг (ИИ). Телефон сам НЕ нажимает «Оплатить / Подтвердить / Отправить / Перевести» — останавливается.
Записанные показом действия хранятся в data/phone_routines.json: routine_save / routine_get / routine_list.
При запуске дописывает в подсказку для телефона (PHONE_HINT в server.py) новые действия [[phone: …]].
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
import time
from pathlib import Path

NAME = "phone_routines"
DESCRIPTION = ("сохранённые показом действия на телефоне. Аргумент: list — назвать их. Повторить действие — тегом "
               "[[phone: routine; название]], показать новое — [[phone: teach_start; название]].")
EXAMPLE = "[[phone_routines: list]]"

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "phone_routines.json"

HINT = """
Джарвис поверх приложений (нужна служба спецвозможностей на телефоне):
app_do; цель — сделать в приложениях телефона самому, по шагам («закажи мой обычный кофе в ближайшей кофейне»); \
телефон остановится перед «Оплатить/Подтвердить/Отправить/Перевести» — это нажимает пользователь. \
Для переводов денег не пытайся пройти банк до конца: подготовь и остановись.
screen_read — прочитать текст на экране телефона (результат придёт следующим сообщением)
teach_start; название — начать запись показанных действий · teach_stop — закончить запись · routine; название — повторить сохранённое
call_digest — разобрать последний звонок по записи телефона (итог, договорённости, задачи); добавить найденные задачи — [[call_digest: apply]]
note_screen; что записать — заметка из того, что сейчас на экране (переписка с пациентом в мессенджере: кто, что хочет, когда); пользователь остаётся в мессенджере"""


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _names() -> list[str]:
    return list(_load().keys())


def _hint():
    srv = sys.modules.get("__main__")
    if srv is None or not hasattr(srv, "PHONE_HINT"):
        return
    base = getattr(srv, "_PHONE_HINT_BASE", None)
    if base is None:
        base = srv.PHONE_HINT
        srv._PHONE_HINT_BASE = base
    names = _names()
    extra = HINT + (("\nСохранённые действия: " + ", ".join(names[:30])) if names else "")
    srv.PHONE_HINT = base.rstrip().rstrip("]") + extra + "]"


SYSTEM = """Ты управляешь телефоном Android пользователя через службу спецвозможностей, шаг за шагом.
Цель пользователя: «{goal}».
Тебе дан список элементов текущего экрана: i — номер, t — подпись, id — идентификатор, k — что можно (click/edit/scroll/on/off), y — высота на экране.
Верни ОДИН следующий шаг JSON-объектом:
{{"action": "click|type|scroll|back|open|wait|done|confirm|fail", "i": номер элемента, "text": "текст для type / название приложения для open / up|down для scroll", "say": "что делаешь, 3-6 слов"}}
Правила:
- Нужное приложение не открыто — action open с его названием.
- Никогда не нажимай кнопки оплаты, подтверждения, отправки, перевода, оформления заказа: когда до них дошёл — action confirm и в say скажи, что осталось нажать пользователю.
- Пароли, коды из SMS, данные карт не вводи — action confirm.
- Цель достигнута — done. Застрял (3 шага без прогресса, нет нужного) — fail с причиной в say.
- Не повторяй одно и то же действие, если в истории оно уже не сработало."""


def m_step(p):
    import llm
    goal = str(p.get("goal") or "")[:500]
    screen = p.get("screen") or {}
    hist = p.get("history") or []
    nodes = (screen.get("nodes") or [])[:150]
    user = ("Приложение: " + str(screen.get("app") or "?") + "\nЭлементы экрана:\n" +
            "\n".join(json.dumps(n, ensure_ascii=False) for n in nodes) +
            "\n\nИстория шагов:\n" + "\n".join(json.dumps(h, ensure_ascii=False) for h in hist[-12:]))
    r = llm.ask_json(SYSTEM.format(goal=goal), user)
    act = str(r.get("action") or "fail")
    out = {"action": act, "i": int(r.get("i", -1) if str(r.get("i", "")).lstrip("-").isdigit() else -1),
           "text": str(r.get("text") or ""), "say": str(r.get("say") or "")}
    print(f"[телефон-агент] {goal[:60]} → {act} {out['i']} {out['say'][:60]}")
    return out


def m_save(p):
    name = " ".join(str(p.get("name") or "").split())[:80] or f"Действие {time.strftime('%d.%m %H:%M')}"
    steps = [s for s in (p.get("steps") or []) if isinstance(s, dict)][:200]
    # пароли и коды не храним: поля ввода, похожие на пароль, — без текста
    for s in steps:
        if s.get("act") == "type" and any(k in (str(s.get("id")) + str(s.get("label"))).lower()
                                          for k in ("pass", "парол", "pin", "код", "code", "cvc", "cvv")):
            s["text"] = ""
    d = _load()
    d[name] = {"steps": steps, "saved": time.time()}
    FILE.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(FILE, json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    _hint()
    return {"ok": True, "name": name, "steps": len(steps)}


def _find(name: str):
    d = _load()
    q = name.lower().strip()
    for k in d:
        if k.lower() == q:
            return k, d[k]
    for k in d:
        if q and (q in k.lower() or k.lower() in q):
            return k, d[k]
    return None, None


def m_get(p):
    k, v = _find(str(p.get("name") or ""))
    if not k:
        raise ValueError(f"нет сохранённого действия «{p.get('name')}»")
    return {"name": k, "steps": v.get("steps") or []}


def m_list(_p):
    return {"items": _names()}


METHODS = {"app_step": m_step, "routine_save": m_save, "routine_get": m_get, "routine_list": m_list}


LIVE_ADD = ("\nПоверх приложений (тоже через функцию jarvis): прочитать экран телефона, предложить три ответа на "
            "переписку, перевести, проверить мелкий шрифт и уловки, сделать действие в приложениях телефона (до кнопки "
            "оплаты — её нажимает пользователь), запомнить показанные действия и повторить их, разложить голосовую "
            "закладку (покупки, задачи, дневник), разобрать последний звонок по записи и добавить из него задачи, записать в заметки переписку с экрана (пациент хочет записаться). На компьютере — снимок активного окна и то же самое.")


def _live_wrap():
    srv = sys.modules.get("__main__")
    f = getattr(srv, "live_setup", None)
    if f is None or getattr(f, "_overlay", False):
        return

    def wrapped(client: str = ""):
        d = f(client)
        if isinstance(d, dict) and d.get("system"):
            d["system"] += LIVE_ADD
        return d
    wrapped._overlay = True
    srv.live_setup = wrapped


def start(_ctx):
    try:
        import remote_link
        remote_link.METHODS.update(METHODS)
        _hint()
        _live_wrap()
        print("[телефон] действия в приложениях и обучение показом — готово")
    except Exception as e:  # noqa: BLE001
        print(f"[телефон-агент] {e}")


def run(arg: str, ctx: dict):
    names = _names()
    return ("Сохранённые действия: " + ", ".join(names) + ".") if names else "Сохранённых действий пока нет."
