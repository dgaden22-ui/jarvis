"""Умение project_chats: поиск и чтение ДРУГИХ чатов того же проекта (только по явной просьбе пользователя).

Чаты изолированы: мозг видит только текущий чат. Это умение — единственный мост, и он ограничен проектом
текущего чата. Из личного чата (вне проекта) и в чаты других проектов дороги нет.
"""
import chat_store

NAME = "project_chats"
DESCRIPTION = ("поиск и чтение других чатов ТОЛЬКО текущего проекта — используй лишь когда пользователь сам просит "
               "вспомнить/найти другой чат проекта. Аргумент: «search | запрос» — найти чаты, «read | id чата» — "
               "прочитать чат, «list» — список. Чаты других проектов и личные недоступны.")
EXAMPLE = "[[project_chats: search | цефалометрия]]"


def run(arg: str, ctx: dict):
    core = ctx.get("core")
    conv = getattr(core, "conversations", None) if core else None
    if conv is None:
        return "Нет доступа к чатам."
    cc = chat_store.ChatContext(conv, ctx.get("config") or {})
    cmd, _, rest = (arg or "").partition("|")
    cmd, rest = cmd.strip().lower(), rest.strip()
    if cmd in ("read", "читать", "прочитать"):
        return {"followup": cc.read(rest)}
    if cmd in ("list", "список", ""):
        return {"followup": cc.search("")}
    return {"followup": cc.search(rest or cmd)}
