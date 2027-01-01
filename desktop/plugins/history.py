"""Вспомнить прошлые разговоры: поиск по истории и пересказ дня."""
from datetime import datetime, timedelta

NAME = "history"
DESCRIPTION = ("вспомнить прошлые разговоры с пользователем. Аргумент: search | ключевые слова — найти, что "
               "обсуждали (например: search | ноутбук совет); day | ГГГГ-ММ-ДД — весь разговор за день "
               "(вчера, позавчера и т.п. посчитай сам по текущей дате); open — открыть папку с историей. "
               "Записи придут следующим сообщением, ответишь по ним.")
EXAMPLE = "[[history: search | ноутбук]]"


def run(arg: str, ctx: dict):
    conv = ctx["core"].conversations
    cmd, _, q = (s.strip() for s in arg.partition("|"))
    cmd = cmd.lower()

    if cmd == "open":
        import os
        conv.text_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(conv.text_dir))
        return None

    if cmd == "day":
        date = q
        if q in ("вчера", "yesterday"):
            date = f"{datetime.now() - timedelta(days=1):%Y-%m-%d}"
        elif q in ("сегодня", "today", ""):
            date = f"{datetime.now():%Y-%m-%d}"
        text = conv.day(date)
        if not text:
            return {"followup": f"За {date} записей разговоров нет."}
        return {"followup": f"Запись разговоров за {date}:\n{text}"}

    if cmd == "search":
        hits = conv.search(q)
        if not hits:
            return {"followup": f"В истории ничего не нашлось по словам «{q}»."}
        return {"followup": "Найденные места в прошлых разговорах:\n" + "\n".join(hits)}

    return "Не понял, что вспомнить."
