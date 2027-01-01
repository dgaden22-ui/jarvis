"""Поиск в интернете (открывает страницу поиска в браузере)."""
import urllib.parse
import webbrowser

NAME = "web_search"
DESCRIPTION = "найти что-то в интернете — откроет страницу поиска в браузере; аргумент — поисковый запрос."
EXAMPLE = "[[web_search: рецепт борща]]"


def run(arg: str, ctx: dict):
    query = arg.strip()
    if not query:
        return "Не понял, что искать."
    base = ctx["config"].get("search_engine", "https://www.google.com/search?q=")
    webbrowser.open(base + urllib.parse.quote(query))
    return None
