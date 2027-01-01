"""Переводчик: Claude переводит сам, а это умение произносит перевод голосом носителя языка,
копирует или вставляет его и умеет брать текст из буфера обмена."""
import time

import win_utils as w

NAME = "translate"
DESCRIPTION = (
    "переводчик. Переводишь ты сам, а это действие помогает с остальным. Аргумент: "
    "say | код языка | перевод — произнести перевод голосом носителя языка (коды: en, de, fr, es, it, pt, "
    "zh, ja, ko, tr, ar, uk, kk, pl, cs, nl, hi, th, vi, he, el, fi, sv); используй всегда, когда переводишь фразу "
    "НА иностранный язык — сам перевод в своём ответе не повторяй, просто скажи «По-английски это так:» и поставь тег. "
    "copy | перевод — положить перевод в буфер обмена; paste | перевод — вставить перевод туда, где стоит курсор; "
    "clipboard — взять текст из буфера обмена (придёт следующим сообщением), чтобы перевести или пересказать его."
)
EXAMPLE = "[[translate: say | en | Could you tell me the way to the station?]]"

LANGS = {"en", "de", "fr", "es", "it", "pt", "zh", "ja", "ko", "tr", "ar", "uk", "kk", "pl", "cs", "nl",
         "hi", "th", "vi", "he", "el", "fi", "sv", "ru"}


def run(arg: str, ctx: dict):
    cmd, _, rest = (s.strip() for s in arg.partition("|"))
    cmd = cmd.lower()

    if cmd == "say":
        lang, _, text = (s.strip() for s in rest.partition("|"))
        lang = lang.lower()[:2]
        if not text:
            return "Не понял, что произнести."
        return {"say": text, "lang": lang if lang in LANGS else "en"}

    if cmd == "copy":
        if not rest:
            return "Нечего копировать."
        w.set_clipboard(rest)
        return "Перевод скопирован, можно вставить сочетанием Ctrl плюс V."

    if cmd == "paste":
        if not rest:
            return "Нечего вставлять."
        w.set_clipboard(rest)
        w.leave_jarvis_window()
        time.sleep(0.2)
        w.press("ctrl", "v")
        return None

    if cmd == "clipboard":
        text = w.get_clipboard().strip()
        if not text:
            return "В буфере обмена нет текста. Скопируйте его сочетанием Ctrl плюс C и попросите ещё раз."
        return {"followup": "Текст из буфера обмена:\n" + text[:4000] +
                ("\n(текст обрезан)" if len(text) > 4000 else "") +
                "\nСделай с ним то, что просил пользователь (перевести, пересказать). "
                "Если это перевод на иностранный язык и текст короткий — произнеси его через translate: say; "
                "если длинный — коротко скажи суть и положи полный перевод в буфер через translate: copy."}

    return "Не понял команду переводчика."
