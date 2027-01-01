"""Кто за компьютером: камера следит за рабочим местом (локально, видео никуда не уходит)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import camera_watch  # noqa: E402

NAME = "presence"
POWER = True
DESCRIPTION = ("слежение камеры за рабочим местом: узнаёт лицо владельца из базы. Владелец сел — включает сцену «работа»; "
               "за компьютером кто-то чужой — блокирует экран и присылает в Телеграм уведомление со снимком; "
               "никого нет дольше N минут — гасит экран и ставит музыку на паузу. Аргумент: on — включить слежение "
               "(«следи, кто за компьютером»); off — выключить («выключи слежение»); on 10 — включить и гасить экран после 10 минут "
               "отсутствия (по умолчанию 5); status — что сейчас видит камера; test — режим проверки: только сообщает, что сделал бы, "
               "ничего не блокирует; real — выйти из режима проверки. Лицо владельца должно быть записано (camera: enroll Имя).")
EXAMPLE = "[[presence: on]]"


def start(ctx: dict):
    camera_watch.init(ctx)


def run(arg: str, ctx: dict):
    camera_watch.init(ctx)
    a = (arg or "on").strip().lower().split()
    cmd = a[0] if a else "on"
    if cmd in ("off", "stop", "выкл"):
        c = camera_watch.set_flags(presence=False)
        if c.get("emotions"):
            return "Слежение за рабочим местом выключил. Настроение по лицу продолжаю считать — это отдельно."
        camera_watch.stop()
        return "Слежение выключил, камера свободна."
    if cmd == "status":
        st = camera_watch.state()
        if not camera_watch.running():
            return "Слежение сейчас не запущено."
        who = "владелец за компьютером" if st.get("owner_here") else ("чужой в кадре" if st.get("stranger") else
              ("кто-то в кадре" if st.get("faces") else f"в кадре никого, {st.get('away_sec', 0) // 60} мин"))
        return f"Слежение работает: {who}." + (" Режим проверки." if st.get("dry") else "")
    if cmd in ("test", "real"):
        camera_watch.set_flags(dry=(cmd == "test"))
        return "Режим проверки включён: только сообщаю, что сделал бы." if cmd == "test" else "Режим проверки выключен."
    if cmd not in ("on", "start", "вкл"):
        return "Не понял: скажите «следи, кто за компьютером» или «выключи слежение»."
    if not camera_watch.installed():
        return "Камера не готова: нужна установка камеры и записанное лицо владельца («запиши моё лицо, пользователь»)."
    kw = {"presence": True}
    if len(a) > 1 and a[1].isdigit() and 1 <= int(a[1]) <= 240:
        kw["away_min"] = int(a[1])
    c = camera_watch.set_flags(**kw)
    camera_watch.start()
    return (f"Слежу за рабочим местом. Чужого заблокирую и пришлю снимок в Телеграм, при отсутствии {c.get('away_min', 5)} минут "
            "погашу экран и поставлю музыку на паузу.")
