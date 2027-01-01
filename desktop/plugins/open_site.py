"""Открыть сайт в браузере. Если окно Джарвиса в режиме «Браузер» — во встроенном браузере."""
import webbrowser

NAME = "open_site"
DESCRIPTION = "открыть сайт в браузере; аргумент — адрес сайта."
EXAMPLE = "[[open_site: youtube.com]]"


def run(arg: str, ctx: dict):
    url = arg.strip().strip('"\'')
    if not url:
        return "Не понял, какой сайт открыть."
    try:                                           # окно открыто на втором компьютере — видео/ссылку открываем там (11.12)
        import remote_access
        if remote_access.open_remote(url, only_video=True):
            return None
    except Exception:  # noqa: BLE001
        pass
    try:
        import browser_core
        if browser_core.BR.visible:                # режим «Браузер» в окне Джарвиса — открываем там
            msg = browser_core.BR.call(browser_core.BR.open(url), 90)
            return None if msg.startswith("Открыто") else msg
    except Exception:  # noqa: BLE001
        pass
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    webbrowser.open(url)
    return None
