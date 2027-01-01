"""Скиллы (skills_core.py): мозг открывает нужную инструкцию сам, а пользователь создаёт и правит скиллы голосом.

Создание: «Джарвис, запомни, как мы отвечаем на отзывы: …» → черновик в окне → сохраняется после «да».
"""
from __future__ import annotations

import time

NAME = "skill"
MIN_CONFIRM_DELAY = 2.0
PENDING: dict = {}                      # {"name", "text", "t", "new": bool}

BASE = (
    "скиллы — сохранённые инструкции пользователя «как делать» определённую работу (стиль, правила, порядок, шаблоны); "
    "НЕ путать с действием skills (оно пишет новый код-умение по «научись…»): «запомни, как мы…», «сделай скилл», "
    "«добавь в скилл…» — это skill. "
    "Если задача подходит под скилл из списка ниже — СНАЧАЛА открой его: use | имя (текст придёт следующим сообщением) "
    "и делай строго по нему. show | имя — показать текст (чтобы пересказать или поправить). "
    "Создать или изменить скилл, когда пользователь просит «запомни, как…», «сделай скилл…», «добавь в скилл…»: "
    "draft | имя латиницей | одна строка — когда применять (по ней будут выбирать скилл) | полный текст инструкции "
    "(по-русски, пунктами; при правке — ВЕСЬ новый текст, а не только изменение; сначала открой старый через show). "
    "Джарвис сам покажет черновик и спросит. confirm — сохранить, ТОЛЬКО ПОСЛЕ ЯВНОГО «ДА»; cancel — не сохранять; "
    "off | имя / on | имя — выключить/включить; list — какие скиллы есть. "
    "Файлы скилла (шаблоны): files | имя скилла — список; file_show | имя скилла | путь — текст файла; "
    "file_draft | имя скилла | путь | ВЕСЬ новый текст файла (со шапкой --- title/keywords ---, если она была) — изменить или "
    "создать файл, потом confirm после «да». Шаблоны карты для диктовки — скилл dnevnik-priema, файлы templates/<имя>.md "
    "(«добавь в шаблон снятия брекетов…», «сделай новый шаблон на …» — сначала files, потом file_show, потом file_draft)."
)
EXAMPLE = "[[skill: use | otvety-na-otzyvy]]"


def describe() -> str:
    try:
        import skills_core
        cat = skills_core.catalog()
    except Exception:  # noqa: BLE001
        cat = ""
    return BASE + ("\nСкиллы сейчас:\n" + cat if cat else " Скиллов пока нет.")


DESCRIPTION = describe()


def refresh(ctx: dict | None = None):
    """Обновить список скиллов у мозга и у Claude Code."""
    global DESCRIPTION
    DESCRIPTION = describe()
    import skills_core
    skills_core.sync_claude()
    fn = (ctx or {}).get("reload_plugins")
    if fn:
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass


def pending() -> dict | None:
    if PENDING and time.time() - PENDING.get("t", 0) < 1800:
        return dict(PENDING)
    PENDING.clear()
    return None


def run(arg: str, ctx: dict):
    import skills_core as sc
    parts = [p.strip() for p in (arg or "").split("|")]
    cmd = parts[0].lower()
    if cmd == "use" and len(parts) > 1:
        return {"followup": sc.open_text(parts[1])}
    if cmd == "show" and len(parts) > 1:
        s = sc.get(parts[1])
        return {"followup": (f"Текст скилла «{s['title']}» (имя {s['name']}, когда применять: {s['description']}):\n\n{s['body']}"
                             if s else f"Скилла «{parts[1]}» нет.")}
    if cmd == "list":
        xs = sc.items()
        if not xs:
            return "Скиллов пока нет. Скажите, например: «Джарвис, запомни, как мы отвечаем на отзывы: …»."
        return "Скиллы: " + "; ".join(f"{x['title']}{'' if x['on'] else ' (выключен)'}" for x in xs) + "."
    if cmd == "files" and len(parts) > 1:
        fl = sc.files(parts[1])
        return {"followup": ("Файлы скилла: " + ", ".join(fl)) if fl else "У скилла нет файлов."}
    if cmd == "file_show" and len(parts) > 2:
        try:
            return {"followup": f"Файл {parts[2]} скилла {parts[1]}:\n\n" + sc.file_get(parts[1], parts[2])}
        except (ValueError, OSError) as e:
            return {"followup": f"Нет такого файла: {e}"}
    if cmd == "file_draft" and len(parts) >= 4:
        sk = sc.get(parts[1])
        if not sk:
            return f"Не нашёл скилл «{parts[1]}»."
        rel = parts[2].strip().replace("\\", "/")
        rel = rel if rel.endswith(".md") else rel + ".md"
        try:
            sc._safe(sk["name"], rel)
        except ValueError as e:
            return str(e)
        old = rel in sc.files(sk["name"])
        PENDING.clear()
        PENDING.update(kind="file", skill=sk["name"], rel=rel, name=sk["name"], text="|".join(parts[3:]).strip(),
                       t=time.time(), new=not old, title=f"{sk['title']}: {rel}")
        return f"{'Изменённый' if old else 'Новый'} файл «{rel}» скилла «{sk['title']}» — показал в окне. Сохранить?"
    if cmd == "draft" and len(parts) >= 4:
        name, desc, body = parts[1], parts[2], "|".join(parts[3:]).strip()
        old = sc.get(name)
        n = old["name"] if old else sc.slug(name)
        title = old["title"] if old else ""
        if not title:
            title = desc.split(".")[0][:60]
        PENDING.clear()
        PENDING.update(name=n, text=sc.compose(n, desc, body, title), t=time.time(), new=not old, title=title)
        return (f"{'Изменённый скилл' if old else 'Новый скилл'} «{title}» — показал в окне. Сохранить?")
    if cmd == "confirm":
        p = pending()
        if not p:
            return "Нечего сохранять: сначала скажите, что запомнить."
        if time.time() - p["t"] < MIN_CONFIRM_DELAY:
            return None                    # подтверждение в том же ответе, что и вопрос, — не считается
        try:
            if p.get("kind") == "file":
                sc.file_save(p["skill"], p["rel"], p["text"])
                n = p["rel"]
            else:
                n = sc.save(p["name"], p["text"])
        except (ValueError, OSError) as e:
            return f"Не сохранил: {e}."
        PENDING.clear()
        refresh(ctx)
        return f"Сохранил «{p.get('title') or n}». Теперь все агенты будут делать так."
    if cmd == "cancel":
        PENDING.clear()
        return "Хорошо, не сохраняю."
    if cmd in ("on", "off") and len(parts) > 1:
        if not sc.set_on(parts[1], cmd == "on"):
            return f"Не нашёл скилл «{parts[1]}»."
        refresh(ctx)
        return "Включил скилл." if cmd == "on" else "Выключил скилл — агенты его больше не видят."
    return "Не понял, что сделать со скиллом."
