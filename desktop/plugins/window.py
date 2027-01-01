"""Управление окнами для мозга. Вся работа — в win_control.py (общая с агентом): видит свёрнутые окна, ищет по
русским/английским названиям и имени программы, понимает «своё окно», проверяет результат.
Если не вышло — возвращает мозгу список окон и подсказку (followup), чтобы он попробовал другой путь,
а не отвечал «не вижу» (13.12.2026)."""
import sys
import time

import win_control as wc
import win_utils as w

NAME = "window"
DESCRIPTION = (
    "окна на компьютере (в том числе свёрнутые и СВОЁ окно Джарвиса). Аргумент: «действие | какое окно». "
    "Действия: show — развернуть из свёрнутого и показать/переключиться; minimize — свернуть; maximize — на весь экран; "
    "close — закрыть как крестиком; list — список открытых окон; desktop — свернуть всё (повторно — вернуть); "
    "left/right — прижать текущее окно к краю. Окно называй как пользователь (телеграм, 1С, хром, ютуб) — "
    "ищется по заголовку, программе и похожим словам; своё окно — «себя». Без окна — текущее активное. "
    "Если окно не найдено или действие не удалось, придёт список окон: выбери из него и повтори, "
    "или поручи агенту (он видит экран и щёлкает мышью). Не говори «не вижу», не попробовав другой путь.")
EXAMPLE = "[[window: show | себя]]"


def _open_self() -> bool:
    """Своё окно закрыто крестиком — открыть заново, как при запуске Джарвиса."""
    main = sys.modules.get("__main__")
    if main is None or not hasattr(main, "open_ui"):
        return False
    try:
        main.open_ui(int(getattr(main, "CONFIG", {}).get("port", 8765)))
    except Exception:  # noqa: BLE001
        return False
    for _ in range(25):
        time.sleep(0.3)
        if wc.find("себя"):
            return True
    return False


HINT = ("\n\nЧто дальше (сам, не спрашивая пользователя): если в списке есть подходящее окно под другим названием — "
        "повтори [[window: действие | точное название из списка]]; если программа не запущена — открой её "
        "[[open_app: название]]; если и это не помогает — поручи агенту [[agent: …]] сделать это мышью по снимку экрана "
        "и проверить результат. Пользователю коротко скажи, что делаешь.")


def run(arg: str, ctx: dict):
    cmd, _, target = (s.strip() for s in arg.partition("|"))
    cmd = cmd.lower()

    # старые формы: jarvis / jarvis_min и «focus | программа»
    if cmd in ("jarvis", "self"):
        cmd, target = ("maximize" if target.lower() in ("full", "max") else "show"), "себя"
    elif cmd in ("jarvis_min", "self_min"):
        cmd, target = "minimize", "себя"

    if cmd in ("desktop", "minimize_all"):
        w.press("win", "d")
        return None
    if cmd in ("left", "right") and not target:
        w.leave_jarvis_window()   # иначе команда сработает на окне самого Джарвиса
        w.press("win", cmd)
        return None
    if cmd in ("minimize", "maximize") and not target:
        w.leave_jarvis_window()   # «сверни окно» из окна Джарвиса — про окно за ним
    if cmd not in wc.ACTIONS:
        return "Не понял, что сделать с окном."

    ok, msg = wc.act(cmd, target)
    if not ok and wc.ACTIONS[cmd] == "show" and wc.wants_self(target):
        if _open_self():
            ok, msg = wc.act("show", "себя")
    print(f"[окна] {cmd} | {target}: {'ок' if ok else 'НЕ ВЫШЛО'} — {msg.splitlines()[0]}")
    if ok:
        return {"followup": msg} if wc.ACTIONS[cmd] == "list" else None
    return {"followup": msg + HINT}
