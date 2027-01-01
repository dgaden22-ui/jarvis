"""Будильник компьютера: вывести ПК из спящего режима в заданное время.

Windows сама будит компьютер по задаче в Планировщике заданий (флаг «Пробуждать компьютер»),
а Джарвис в это время включает экран, здоровается и, если нужно, что-то делает (музыка, погода…).
"""
from __future__ import annotations

import importlib.util
import time
from datetime import datetime
from pathlib import Path

NAME = "wake"
DESCRIPTION = ("будильник компьютера: вывести компьютер из спящего режима в заданное время (Windows разбудит его сама). "
               "Аргумент: «когда | что сделать после пробуждения» — «когда» как у remind (ЧЧ:ММ, ГГГГ-ММ-ДД ЧЧ:ММ, +секунды); "
               "«что сделать» — необязательно, одно действие в виде «имя: аргумент», например «music: play» или «weather:». "
               "«list» — какие будильники стоят; «cancel» — отменить все (или «cancel номер»).")
EXAMPLE = "[[wake: 07:30 | music: play]]"

from jarvis_core import UNSAFE_SCHEDULED

ACTION_NAMES = {"music": "включу музыку", "weather": "расскажу погоду", "yougile": "задачи на сегодня",
                "smart_home": "умный дом", "open_site": "открою сайт", "open_app": "открою программу",
                "volume": "громкость", "reminders": "напоминания"}

TASK_FOLDER = "\\"         # корневая папка: туда может писать обычный пользователь без прав администратора
WAKE_EARLY_SEC = 60        # будим за минуту: компьютеру нужно время проснуться и подключиться к сети


def _parse_when(when: str):
    spec = importlib.util.spec_from_file_location("_remind", Path(__file__).with_name("remind.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._parse_when(when)


def _ps(script: str) -> str:
    import win_utils as wu
    return wu.powershell(script, timeout=40)


def _enable_wake_timers() -> bool:
    """Разрешить таймеры пробуждения в текущей схеме питания (от сети и от батареи)."""
    try:
        _ps("powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1; "
            "powercfg /setdcvalueindex SCHEME_CURRENT SUB_SLEEP RTCWAKE 1; "
            "powercfg /setactive SCHEME_CURRENT")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[будильник] не удалось разрешить таймеры пробуждения: {e}")
        return False


def _register(task: str, at: datetime):
    start = at.strftime("%Y-%m-%dT%H:%M:%S")
    end = datetime.fromtimestamp(at.timestamp() + 3600).strftime("%Y-%m-%dT%H:%M:%S")
    _ps(f"""
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c exit'
$t = New-ScheduledTaskTrigger -Once -At ([datetime]'{start}')
$t.EndBoundary = '{end}'
$s = New-ScheduledTaskSettingsSet -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -DeleteExpiredTaskAfter (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName '{task}' -TaskPath '{TASK_FOLDER}' -Action $a -Trigger $t -Settings $s -Description 'Джарвис: разбудить компьютер' -Force | Out-Null
""")


def _unregister(task: str):
    try:
        _ps(f"Unregister-ScheduledTask -TaskName '{task}' -TaskPath '{TASK_FOLDER}' -Confirm:$false -ErrorAction SilentlyContinue")
    except Exception:  # noqa: BLE001
        pass


def _human(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    now = datetime.now()
    if d.date() == now.date():
        return f"сегодня в {d:%H:%M}"
    if (d.date() - now.date()).days == 1:
        return f"завтра в {d:%H:%M}"
    return f"{d:%d.%m} в {d:%H:%M}"


def _alarms(rem):
    return [r for r in rem.items if r.get("wake")]


def run(arg: str, ctx: dict):
    rem = ctx["core"].reminders
    a = arg.strip()
    low = a.lower()

    if low.startswith("list"):
        items = _alarms(rem)
        if not items:
            return "Будильников для компьютера нет."
        return "Компьютер проснётся: " + "; ".join(
            f"номер {r['id']} — {_human(r['due'])}" + (f", потом {ACTION_NAMES.get(r['action'].split(':')[0].strip(), r['action'])}" if r.get("action") else "")
            for r in items) + "."

    if low.startswith("cancel"):
        which = low.replace("cancel", "", 1).strip()
        items = [r for r in _alarms(rem) if not which or str(r["id"]) == which]
        for r in items:
            _unregister(r.get("task", ""))
            rem.cancel(str(r["id"]))
        return "Будильник отменён." if items else "Такого будильника нет."

    when, _, action = (s.strip() for s in a.partition("|"))
    due = _parse_when(when)
    if due is None:
        return "Не понял, во сколько разбудить компьютер."
    if due < time.time() + 90:
        return "Это слишком скоро — назначьте время хотя бы через пару минут."
    name = action.split(":", 1)[0].strip()
    skipped = ""
    if action and name in UNSAFE_SCHEDULED:
        skipped, action = " Это действие требует вашего подтверждения, поэтому по будильнику я его не выполню.", ""
    elif action and name not in _known(ctx):
        action = ""

    task = f"Jarvis-Wake-{datetime.fromtimestamp(due):%Y%m%d-%H%M}"
    try:
        _register(task, datetime.fromtimestamp(due - WAKE_EARLY_SEC))
    except Exception as e:  # noqa: BLE001
        print(f"[будильник] не удалось создать задачу: {e}")
        return "Не получилось поставить будильник в Планировщике Windows. Подробности в журнале."
    timers_ok = _enable_wake_timers()

    title = ctx["config"].get("user_title", "сэр")
    greet = "доброе утро" if datetime.fromtimestamp(due).hour < 12 else "компьютер проснулся по будильнику"
    rem.add(due, f"[wake] {greet}.", wake=True, action=action, task=task)

    say = f"Хорошо, {title}. Разбужу компьютер {_human(due)}"
    say += (f" и выполню: {ACTION_NAMES.get(name, name)}." if action else ".") + skipped
    if not timers_ok:
        say += (" Проверьте, что в настройках питания Windows разрешены таймеры пробуждения — "
                "подробности в инструкции.")
    return say


def _known(ctx) -> set:
    root = Path(ctx.get("root", Path(__file__).resolve().parent.parent))
    return {p.stem for p in (root / "plugins").glob("*.py") if not p.stem.startswith("_")}
