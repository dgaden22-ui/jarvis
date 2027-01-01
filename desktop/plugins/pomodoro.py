"""Помодоро: циклы работы и отдыха с голосовыми сигналами."""
import time

NAME = "pomodoro"
DESCRIPTION = ("таймер помодоро. Аргумент: start — 4 цикла по 25 минут работы и 5 минут отдыха; "
               "start работа отдых циклы — свои значения в минутах (start 50 10 2); stop — остановить.")
EXAMPLE = "[[pomodoro: start]]"

TAG = "[помодоро] "


def run(arg: str, ctx: dict):
    parts = arg.strip().lower().split()
    rem = ctx["core"].reminders
    if not parts or parts[0] == "stop":
        n = rem.cancel_matching(TAG)
        return "Помодоро остановлен." if n else "Помодоро и так не запущен."
    if parts[0] != "start":
        return "Не понял команду помодоро."
    nums = [int(p) for p in parts[1:] if p.isdigit()]
    work, rest, cycles = (nums + [25, 5, 4][len(nums):])[:3]
    rem.cancel_matching(TAG)
    t = time.time()
    for i in range(1, cycles + 1):
        t += work * 60
        if i < cycles:
            rem.add(t, f"{TAG}цикл {i} из {cycles} закончен. Перерыв {rest} минут.")
            t += rest * 60
            rem.add(t, f"{TAG}перерыв окончен, снова за работу. Цикл {i + 1}.")
        else:
            rem.add(t, f"{TAG}все циклы завершены. Отличная работа!")
    return f"Поехали: {work} минут работы, потом {rest} минут отдыха."
