"""Действие agent: Джарвис сам поручает задачу агенту (Claude с полным доступом к компьютеру).

Работает в разговоре с самим пользователем — в окне Джарвиса или в его приложении на телефоне, сразу, без отдельного «да».
Из Телеграма и чужих текстов агент не запускается.
16.12.2026: агент занят — задача встаёт в очередь (agent.PENDING) и начнётся сама.
16.12.2026: поручение по расписанию, которое пользователь сам завёл (plugins/routines.py), тоже может запустить агента.
Агент получает ТОЛЬКО текст поручения, записанный пользователем, а не то, что мозг набрал по ходу (там могли быть
письма и страницы), и запрет на необратимые действия.
"""
from __future__ import annotations

import re

NAME = "agent"
DESCRIPTION = ("поручить задачу агенту — Claude с полным доступом к компьютеру: команды, программы, adb для "
               "телевизора, установка и удаление программ, файлы, настройки. Для того, на что нет готового действия. "
               "Ставь сразу, без вопроса пользователю; если пользователь ответил «да»/«разберись» на твоё предложение — в ЭТОМ ЖЕ ответе обязательно поставь тег. ЗАПРЕЩЕНО говорить «поручил агенту» или «разбираюсь», не поставив тег [[agent: …]] в этом же ответе: без тега агент НЕ запускается. Аргумент — полная самостоятельная формулировка задачи "
               "со всеми подробностями из разговора: как ты понял цель и какие материалы пользователя обязательно войдут в результат. "
               "Просьбу пользователя дословно и его вложения Джарвис передаст агенту сам. Поручай «сделай результат», а не "
               "«расширь/напиши умение» — умение только если пользователь прямо просит научиться. Агент делает несколько задач "
               "сразу; если мест нет, задача встанет в очередь и начнётся сама. У каждой задачи свой тред с памятью: если "
               "пользователь просит доделать, исправить, переделать уже сделанное или дописывает что-то к работающей задаче, пиши в тот же тред — "
               "[[agent: тред 12: что изменить]] (номера тредов — в справке об агенте).")
EXAMPLE = "[[agent: Через adb отключи на телевизоре Xiaomi приложение PatchWall, но сначала поставь другой лаунчер]]"

ROUTINE_NOTE = ("\n\n[Это поручение по расписанию, которое пользователь сам завёл. Его рядом нет: ничего не удаляй, "
                "не покупай, не отправляй сообщений и писем, не меняй пароли и настройки безопасности. Только то, что "
                "написано в поручении. Итог — коротко, понятным языком. Если по условию сообщать нечего — итог ровно: НИЧЕГО.]")


def _from_routine(ctx: dict):
    """Поручение по расписанию, которое сейчас выполняется в этом потоке (его завёл сам пользователь)."""
    try:
        mod = (ctx.get("plugins") or {}).get("routines")
        return mod.current() if mod and hasattr(mod, "current") else None
    except Exception:  # noqa: BLE001
        return None


def run(arg: str, ctx: dict):
    import agent
    task = (arg or "").strip()
    if not task:
        return "Не понял, что поручить агенту."
    brain = ctx.get("brain")
    config = dict(ctx.get("config") or {})
    core = ctx.get("core")
    if core is not None:
        config["_conversations"] = core.conversations   # контекст только активного проекта
    ok, source = agent.allowed()
    if not ok:
        item = _from_routine(ctx)
        if not item:
            return "Агента можно запустить только из окна Джарвиса, из приложения на телефоне или из ваших поручений по расписанию."
        mod = (ctx.get("plugins") or {}).get("routines")
        try:
            job = agent.start(f"Поручение «{item['title']}»: {item['task']}" + ROUTINE_NOTE, brain, config,
                              source="расписание", queue=True,
                              on_done=lambda j: mod.agent_done(item, j) if mod and hasattr(mod, "agent_done") else None)
        except Exception as e:  # noqa: BLE001
            return f"агент по поручению не запустился: {e}."
        if job.get("status") == "queued":
            print(f"[поручения] агент занят, «{item['title']}» в очереди ({job['position']})")
        return None                       # итог агента придёт сам (routines.agent_done)
    # 22.12: «пусть работником тоже будет opus» — это настройка, а не новая задача: применяем сразу, без очереди
    try:
        import agent_schemes
        said = str(agent.current_request().get("text") or "").strip()
        req = agent_schemes.settings_request(said) if said else None
        if req:
            return agent_schemes.apply_settings(req, config, brain)
    except Exception as e:  # noqa: BLE001
        print(f"[агент] настройка ролей не применилась: {e}")
    m = re.match(r"\s*тред\s*№?\s*(\d+)\s*[:.,—-]+\s*(.+)", task, re.I | re.S)
    if m:                                    # продолжение прежней задачи: агент помнит, что делал (23.12.2026)
        cur = agent.current_request()
        said = str(cur.get("text") or "").strip()
        text = said + (f"\n(Как понял Джарвис: {m.group(2).strip()})" if said and said != m.group(2).strip() else "")
        try:
            r = agent.reply(int(m.group(1)), text or m.group(2), brain, config, source=source or "окно", paths=cur.get("paths"))
        except ValueError:
            task = m.group(2).strip()        # такого треда уже нет — обычная новая задача
        except Exception as e:  # noqa: BLE001
            return f"Агент не запустился: {e}."
        else:
            if r.get("status") == "answered":
                return "Передал ответ агенту."
            if r.get("status") == "delivered":
                return f"Передал агенту в работающую задачу, тред {m.group(1)}. Он учтёт это сразу."
            if r.get("status") == "queued":
                return f"Передал агенту, тред {m.group(1)}: возьмётся за это, как только закончит текущее."
            return f"Тред {m.group(1)}: агент продолжает ту же задачу с учётом правок. Ход виден в окне, о результате сообщу."
    try:
        task = agent.full_task(task)        # + просьба дословно и вложения (16.12.2026)
    except Exception as e:  # noqa: BLE001
        print(f"[агент] просьба целиком не собралась: {e}")
    try:
        import agent_schemes                 # схема: один агент / с проверкой / план / по частям / два варианта
        job = agent_schemes.launch(task, brain, config, source=source or "окно", queue=True)
    except Exception as e:  # noqa: BLE001
        return f"Агент не запустился: {e}."
    how = ""
    if job.get("scheme") and job["scheme"] != "single":
        how = (f" Схема «{job['scheme_title']}» ({job.get('why', '')}): "
               f"{agent_schemes.describe_roles(job['scheme'], job.get('roles') or {})}.")
    elif str(job.get("why", "")).startswith("Авто"):
        how = " Справится один агент."
    if job.get("status") == "queued":
        return f"Поставил задачу в очередь: {job.get('wait') or 'агент занят'}. Она {job['position']}-я и начнётся сама (тред {job.get('thread')}).{how}"
    return f"Поручил агенту, работает (тред {job.get('thread')}).{how} Ход виден в окне, о результате сообщу."
