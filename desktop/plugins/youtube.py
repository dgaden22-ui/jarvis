"""Поиск видео на YouTube."""
import urllib.parse
import webbrowser

NAME = "youtube"
DESCRIPTION = ("найти ВИДЕО на YouTube в браузере — только когда просят именно видео, ролик или фильм. "
               "Музыку, песни, саундтреки и «любимую музыку» включай ТОЛЬКО умением music. Аргумент — что искать. "
               "Открывается во встроенном браузере Джарвиса.")
EXAMPLE = "[[youtube: AC/DC Back in Black]]"


def run(arg: str, ctx: dict):
    query = arg.strip()
    if not query:
        url = "https://www.youtube.com"
    else:
        url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
    try:                                           # окно открыто на втором компьютере — видео/ссылку открываем там (11.12)
        import remote_access
        if remote_access.open_remote(url, only_video=False):
            return None
    except Exception:  # noqa: BLE001
        pass
    try:
        import browser_core
        # пользователь 31.12: YouTube — всегда во встроенном браузере, не в Chrome. Открытую там страницу не затираем.
        br = browser_core.BR
        seen, br.visible = br.visible, True
        msg = br.call(br.open(url, new_tab=not seen and br.running), 90)
        return None if msg.startswith("Открыто") else msg
    except Exception as e:  # noqa: BLE001
        print(f"[ютуб] встроенный браузер не открылся: {e}")
    webbrowser.open(url)
    return None
