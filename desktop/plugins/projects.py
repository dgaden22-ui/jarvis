"""Проекты в окне Джарвиса и импорт истории чатов из Claude.

Умение для голоса и текста (панель в окне работает через API в server.py):
  [[projects: list]]                  — какие проекты есть;
  [[projects: new | Название]]        — создать проект;
  [[projects: open | Название]]       — сделать проект текущим (новые разговоры пойдут в него);
  [[projects: none]]                  — вернуться к разговорам без проекта;
  [[projects: rename | Старое | Новое]];
  [[projects: delete | Название]]     — удалить проект с разговорами (ВНИМАНИЕ: вызывай, только если
                                        пользователь прямо сказал удалить, и после его «да»);
  [[projects: import | путь]]         — импорт экспорта Claude (conversations.json или zip).
Внутренние части — в projects_core.py, API окна — в server.py (/api/projects, /api/import/...).
"""
from pathlib import Path

import projects_core

NAME = "projects"
DESCRIPTION = ("проекты Джарвиса и импорт истории чатов из Claude. Аргумент: list — список проектов; "
               "new | название — создать проект; open | название — работать в проекте (новые разговоры "
               "попадут в него); none — без проекта; rename | старое | новое; delete | название — удалить "
               "проект вместе с разговорами; import | путь к conversations.json или zip — импортировать "
               "чаты из экспорта данных Claude.")
EXAMPLE = "[[projects: list]]"


def _get(ctx: dict) -> projects_core.Projects:
    """Один общий список проектов на весь Джарвис (создаётся при первом обращении)."""
    core = ctx["core"]
    obj = getattr(core, "projects", None)
    if obj is None:
        obj = projects_core.Projects(core.conversations)
        core.projects = obj
    return obj


def _by_name(projects, name: str):
    key = (name or "").strip().lower()
    return next((p for p in projects.items if p["name"].strip().lower() == key), None)


def run(arg: str, ctx: dict):
    projects = _get(ctx)
    conv = ctx["core"].conversations
    cmd, _, rest = (s.strip() for s in (arg or "").partition("|"))
    cmd = cmd.lower()

    if cmd in ("list", "список", ""):
        items = projects.list()
        if not items:
            return "Проектов пока нет. Скажите «создай проект …» или импортируйте чаты из Claude."
        cur = conv.current.get("project")
        lines = []
        for p in items:
            mark = " (текущий)" if p["id"] == cur else ""
            lines.append(f"{p['name']} — разговоров {p['count']}{mark}")
        return "Проекты: " + "; ".join(lines) + "."

    if cmd in ("new", "создай", "create"):
        name = rest.split("|")[0].strip()
        if not name:
            return "Не понял название проекта."
        if _by_name(projects, name):
            return f"Проект «{name}» уже есть."
        p = projects.create(name)
        return f"Создал проект «{p['name']}»."

    if cmd in ("open", "открой"):
        name = rest.split("|")[0].strip()
        p = _by_name(projects, name)
        if not p:
            return f"Проекта «{name}» нет. Создать?"
        conv.current_folder = projects.dir_for(p["id"])
        conv.new()
        return f"Работаю в проекте «{p['name']}»."

    if cmd in ("none", "без", "безпроекта"):
        conv.current_folder = None
        conv.new()
        return "Новые разговоры — без проекта."

    if cmd in ("rename", "переименуй"):
        old_name, _, new_name = (s.strip() for s in rest.partition("|"))
        p = _by_name(projects, old_name)
        if not p:
            return f"Проекта «{old_name}» нет."
        if not new_name:
            return "Скажите новое название."
        projects.rename(p["id"], new_name)
        return f"Переименовал в «{new_name}»."

    if cmd in ("delete", "удали"):
        name = rest.split("|")[0].strip()
        p = _by_name(projects, name)
        if not p:
            return f"Проекта «{name}» нет."
        n = len(list(projects.dir_for(p["id"]).glob("*.json")))
        projects.delete(p["id"])
        if conv.current_folder == projects.convdir.joinpath(p["code"]):
            conv.current_folder = None
            conv.new()
        return f"Удалил проект «{p['name']}» вместе с {n} разговорами (папка в Корзине)."

    if cmd in ("import", "импорт"):
        path = Path(rest.strip().strip('"'))
        if not path.is_file():
            # путь мог прийти без кавычек и с пробелами
            path = Path(arg.partition("|")[2].strip().strip('"'))
            if not path.is_file():
                return f"Файл не найден: {rest.strip()}"
        try:
            res = projects_core.import_export(path, projects)
        except Exception as e:  # noqa: BLE001
            return f"Импорт не получился: {e}"
        return (f"Импортировал {res['conversations']} разговоров, {res['messages']} сообщений"
                + (f", новых проектов: {', '.join(res['projects'])}" if res["projects"] else "")
                + (f". Пропущено (уже были): {res['skipped']}" if res["skipped"] else "") + ".")

    return "Не понял, что сделать с проектами."
