"""Музыка: по умолчанию Яндекс Музыка в колонках компьютера (yamusic.py, токен — «Подключить Яндекс Музыку.bat»);
config.json → music.provider: "yandex" | "youtube". Если Яндекс не подключён или не ответил — YouTube Music.

YouTube Music: найти трек и сразу запустить (не просто открыть страницу).

Музыка играет в отдельном окне-приложении с тем же профилем браузера, что и окно Джарвиса, —
там разрешено автовоспроизведение, поэтому трек стартует сам. После трека YouTube Music
продолжает «радио» — похожие песни, без остановки.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path

import httpx

NAME = "music"
DESCRIPTION = ("включить музыку — играет Яндекс Музыка в колонках компьютера (если она не подключена — YouTube Music). "
               "ЛЮБЫЕ просьбы включить музыку, песню, исполнителя, группу, альбом, плейлист или жанр выполняй ТОЛЬКО "
               "этим умением (не youtube и не open_site). Аргумент: «play что искать» (play Queen Bohemian Rhapsody, "
               "play джаз для работы); «play моя волна» — «Моя волна» Яндекса; «play мои лайки» — любимые треки; "
               "«play плейлист название» — плейлист пользователя; просто «play» — любимая музыка (если задана), "
               "иначе «Моя волна»; «youtube что искать» — включить песню на YouTube во встроенном браузере (когда просят "
               "ютуб): ролик находится и запускается сразу, отдельно открывать YouTube и поручать агенту НЕ нужно; "
               "«ytmusic что искать» — плеер YouTube Music. Ремиксы и каверы сам не включает; если в Яндекс Музыке нет "
               "оригинала, сам включает его на YouTube и говорит об этом — не обещай заранее, что именно заиграет. "
               "Просят ремикс или кавер — напиши это слово в запросе; "
               "«favorite что искать» — запомнить любимую музыку и сразу включить её (когда пользователь говорит, "
               "что это его любимая музыка или просит всегда включать её); «like» — поставить лайк играющему треку; "
               "«stop» — выключить музыку; «now» — что сейчас играет. Пауза и переключение треков — умение media.")
EXAMPLE = "[[music: play Imagine Dragons Believer]]"

STATE = Path(__file__).resolve().parent.parent / "data" / "music.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
SONGS_FILTER = "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D"   # «только песни» в поиске YouTube Music


# ------------------------------------------------------------------ поиск трека
def _search_ytmusicapi(q: str):
    from ytmusicapi import YTMusic   # бесплатная библиотека, вход в аккаунт не нужен
    for filt in ("songs", None):
        res = YTMusic(language="ru", location="RU").search(q, filter=filt, limit=5)
        for r in res:
            if r.get("videoId"):
                artists = ", ".join(a.get("name", "") for a in (r.get("artists") or []) if a.get("name"))
                return r["videoId"], r.get("title") or q, artists
    return None


def _find_video(node):
    """Первый videoId в ответе YouTube Music (не зависит от точной разметки ответа)."""
    if isinstance(node, dict):
        we = node.get("watchEndpoint")
        if isinstance(we, dict) and we.get("videoId"):
            title = ""
            return we["videoId"], title
        for v in node.values():
            got = _find_video(v)
            if got:
                return got
    elif isinstance(node, list):
        for v in node:
            got = _find_video(v)
            if got:
                return got
    return None


def _search_direct(q: str):
    body = {"context": {"client": {"clientName": "WEB_REMIX", "clientVersion": "1.20240101.01.00",
                                   "hl": "ru", "gl": "RU"}},
            "query": q, "params": urllib.parse.unquote(SONGS_FILTER)}
    r = httpx.post("https://music.youtube.com/youtubei/v1/search?prettyPrint=false", json=body,
                   headers={"User-Agent": UA, "Origin": "https://music.youtube.com"}, timeout=10)
    got = _find_video(r.json())
    return (got[0], q, "") if got else None


def _search_youtube(q: str):
    r = httpx.get("https://www.youtube.com/results", params={"search_query": q, "hl": "ru"},
                  headers={"User-Agent": UA, "Accept-Language": "ru"}, timeout=10)
    m = re.search(r'"videoId":"([\w-]{11})"', r.text)
    return (m.group(1), q, "") if m else None


def search(q: str):
    errors = []
    for fn in (_search_ytmusicapi, _search_direct, _search_youtube):
        try:
            got = fn(q)
            if got:
                return got
        except Exception as e:  # noqa: BLE001
            errors.append(f"{fn.__name__}: {e}")
    if errors:
        print("[музыка] поиск не удался: " + " | ".join(e[:120] for e in errors))
    return None


# ------------------------------------------------------------------ окно с музыкой
def _browser() -> str | None:
    env = os.environ.get
    for c in [
        Path(env("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(env("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(env("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        Path(env("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(env("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
    ]:
        if c.is_file():
            return str(c)
    return None


def _music_windows():
    """Окна-приложения YouTube Music (у вкладок обычного браузера в заголовке есть имя браузера)."""
    try:
        import win_utils as wu
        out = []
        for hwnd, title, exe in wu.list_windows():
            t = title.strip()
            if t.endswith("YouTube Music") and "Chrome" not in t and "Edge" not in t:
                out.append((hwnd, t))
        return out
    except Exception:  # noqa: BLE001
        return []


def _minimize_later(delay: float):
    def go():
        time.sleep(delay)
        try:
            import ctypes
            for hwnd, _ in _music_windows():
                ctypes.windll.user32.ShowWindow(hwnd, 7)   # свернуть, не забирая фокус
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=go, daemon=True).start()


def _open(url: str, cfg: dict) -> bool:
    browser = _browser()
    if not browser:
        import webbrowser
        webbrowser.open(url)
        return False
    for hwnd, _ in _music_windows():          # старое окно с музыкой закрываем, чтобы не играло два
        try:
            import win_utils as wu
            wu.close_window(hwnd)
        except Exception:  # noqa: BLE001
            pass
    profile = Path.home() / ".jarvis" / "browser_profile"   # тот же профиль, что у окна Джарвиса
    profile.mkdir(parents=True, exist_ok=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}",
                      "--autoplay-policy=no-user-gesture-required",
                      "--no-first-run", "--no-default-browser-check", "--window-size=900,640"],
                     creationflags=flags)
    if cfg.get("minimize", True):
        _minimize_later(float(cfg.get("minimize_after_sec", 7)))
    return True


def _url(video_id: str) -> str:
    # list=RDAMVM… — «радио» по этому треку: после него играют похожие песни
    return f"https://music.youtube.com/watch?v={video_id}&list=RDAMVM{video_id}"


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(STATE, json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


# ------------------------------------------------------------------ встроенный плеер (в окне Джарвиса)
def radio(video_id: str, first: dict | None = None, limit: int = 25) -> list[dict]:
    """Очередь «похожих» треков после выбранного (как радио в YouTube Music)."""
    out = [first] if first else []
    try:
        from ytmusicapi import YTMusic
        res = YTMusic(language="ru", location="RU").get_watch_playlist(videoId=video_id, limit=limit)
        for t in res.get("tracks", []):
            vid = t.get("videoId")
            if not vid or any(x["id"] == vid for x in out):
                continue
            artists = ", ".join(a.get("name", "") for a in (t.get("artists") or []) if a.get("name"))
            out.append({"id": vid, "title": t.get("title") or "", "artist": artists})
    except Exception as e:  # noqa: BLE001
        print(f"[музыка] радио не получено: {e}")
    return out


def embeddable(ids: list[str]) -> set[str]:
    """Какие видео можно играть во встроенном плеере (правообладатели иногда запрещают показ вне YouTube)."""
    from concurrent.futures import ThreadPoolExecutor

    def ok(vid):
        try:
            r = httpx.get("https://www.youtube.com/oembed", params={
                "url": f"https://www.youtube.com/watch?v={vid}", "format": "json"}, headers={"User-Agent": UA}, timeout=5)
            return r.status_code not in (401, 403, 404)
        except Exception:  # noqa: BLE001
            return True                       # не удалось проверить — пусть плеер попробует сам
    with ThreadPoolExecutor(max_workers=8) as ex:
        return {v for v, good in zip(ids, ex.map(ok, ids)) if good}


def _player(ctx) -> dict:
    return getattr(ctx["core"], "player", None) or {}


def _embedded(ctx, cfg) -> bool:
    """Играть в окне Джарвиса, если так настроено и окно открыто (отвечает)."""
    return cfg.get("player", "embedded") == "embedded" and time.time() - _player(ctx).get("ui_at", 0) < 8


def _start(ctx, cfg, vid: str, title: str, artists: str):
    if _embedded(ctx, cfg):
        first = {"id": vid, "title": title, "artist": artists}
        queue = radio(vid, first)
        good = embeddable([t["id"] for t in queue])
        queue = [t for t in queue if t["id"] in good]
        if queue:
            ctx["core"].events.push({"type": "music", "cmd": "play", "queue": queue})
            return queue[0]                   # что заиграет первым (вдруг выбранный трек пропущен)
        print("[музыка] эти треки нельзя играть в окне Джарвиса — открываю YouTube Music")
    _open(_url(vid), cfg)
    return None


# ------------------------------------------------------------------ команды
def _ya():
    """Модуль Яндекс Музыки, если она подключена (есть токен) и выбрана в config.json → music.provider."""
    try:
        import yamusic
        return yamusic if yamusic.has_token() else None
    except Exception as e:  # noqa: BLE001
        print(f"[музыка] Яндекс Музыка недоступна: {e}")
        return None


def _stop_youtube(ctx) -> bool:
    stopped = False
    if _player(ctx).get("on"):
        ctx["core"].events.push({"type": "music", "cmd": "stop"})
        stopped = True
    wins = _music_windows()
    for hwnd, _ in wins:
        import win_utils as wu
        wu.close_window(hwnd)
    return stopped or bool(wins)


def run(arg: str, ctx: dict):
    cfg = ctx["config"].get("music", {})
    a = arg.strip()
    cmd, _, query = a.partition(" ")
    cmd = cmd.lower()
    if cmd not in ("play", "stop", "now", "window", "favorite", "youtube", "ytmusic", "like"):
        cmd, query = "play", a
    query = query.strip()
    pl = _player(ctx)
    ya = _ya() if cfg.get("provider", "yandex") == "yandex" else None
    ya_on = False
    try:
        import yamusic
        ya_on = yamusic.PLAYER.active()
    except Exception:  # noqa: BLE001
        pass

    if cmd == "stop":
        stopped = False
        if ya_on:
            yamusic.PLAYER.command("stop")
            stopped = True
        stopped = _stop_youtube(ctx) or stopped
        stopped = _browser_cmd("stop") or stopped
        return "Музыку выключил." if stopped else "Музыка сейчас не играет."

    if cmd == "like":
        cur = yamusic.PLAYER.current() if ya_on else None
        if not cur:
            return "Лайк можно поставить только треку из Яндекс Музыки, а сейчас он не играет."
        try:
            yamusic.like(cur["id"])
            return f"Поставил лайк «{cur['title']}»."
        except Exception as e:  # noqa: BLE001
            return f"Не получилось поставить лайк: {e}"

    if cmd == "now":
        if ya_on:
            st = yamusic.PLAYER.status()
            return f"Сейчас играет: {st['title']}." if st["title"] else "Включаю Яндекс Музыку, трек загружается."
        if pl.get("on") and pl.get("title"):
            return f"Сейчас играет: {pl['title']}."
        wins = _music_windows()
        if not wins:
            title = _browser_now()
            return f"Сейчас играет на YouTube: {title}." if title else "Музыка сейчас не играет."
        title = re.sub(r"\s*[-–—]\s*YouTube Music$", "", wins[0][1]).strip()
        return f"Сейчас играет: {title}." if title and title != "YouTube Music" else "Играет YouTube Music."

    if cmd == "window":                       # встроенный плеер не смог — открываем отдельное окно
        vid = query or _load().get("video_id", "")
        if vid:
            _open(_url(vid), cfg)
        return None

    state = _load()
    force_yt = cmd in ("youtube", "ytmusic")
    if cmd == "youtube" and query:
        out = _youtube_song(ctx, query)
        if out:
            return out
    if force_yt:
        cmd = "play"
    if cmd == "favorite":
        if not query:
            fav = state.get("favorite")
            return f"Ваша любимая музыка: {fav}." if fav else "Любимая музыка пока не задана."
        state["favorite"] = query
        _save(state)
        cmd = "play"                         # и сразу включаем
    elif not query and state.get("favorite"):
        query = state["favorite"]            # «включи музыку» — всегда любимая, если задана

    # ---------- Яндекс Музыка (по умолчанию): играет в колонках компьютера, без окон
    if ya and not force_yt and not re.search(r"(?:v=|youtu\.be/)[\w-]{11}", query):
        try:
            say = ya.play(query)             # пустой запрос — «Моя волна»
            _stop_youtube(ctx)
            _browser_cmd("stop")
            _save({**_load(), "ya_query": query, "ts": time.time()})
            return say
        except Exception as e:  # noqa: BLE001
            print(f"[музыка] Яндекс Музыка: {e} — включаю YouTube Music")
            if "токен" in str(e):
                return f"{e}."
            prefix = "Яндекс Музыка не ответила, включаю YouTube Music. "
            if isinstance(e, LookupError):           # нет песни или есть только ремикс — оригинал ищем на YouTube
                why = str(e) if isinstance(e, ya.NoOriginal) else ""
                note = f"Оригинала в Яндекс Музыке нет, {why}. " if why else "В Яндекс Музыке этого нет. "
                out = _youtube_song(ctx, query)
                if out:
                    return note + out
                spare = getattr(e, "fallback", None)
                if spare:                            # песню не нашли нигде — хотя бы этого исполнителя, как раньше
                    _browser_cmd("stop")
                    return "Именно такой песни не нашёл. " + ya.play(query, spare)
                return note + "На YouTube точной записи тоже не нашёл."
    else:
        prefix = ""
    if ya_on:                                # включаем YouTube — Яндекс выключаем, чтобы не играло два
        yamusic.PLAYER.command("stop")
    out = _play_youtube(ctx, cfg, state, query)
    return (prefix + out) if out else out


def _youtube_song(ctx, query: str) -> str | None:
    """Песня на YouTube во встроенном браузере. None — точного совпадения нет."""
    try:
        import yt_play
    except ImportError as e:
        print(f"[музыка] yt_play: {e}")
        return None
    try:
        title = yt_play.play(query)
    except yt_play.NotFound:
        return None
    except Exception as e:  # noqa: BLE001
        print(f"[музыка] YouTube в браузере: {e}")
        _quiet(ctx)
        return f"Открывал на YouTube, но не вышло: {str(e).splitlines()[0][:120]}."
    _quiet(ctx)
    return f"Включаю на YouTube «{title}»."


def _quiet(ctx):
    """Песня пошла в браузере — остальные плееры выключаем, чтобы не играло два."""
    try:
        import yamusic
        if yamusic.PLAYER.active():
            yamusic.PLAYER.command("stop")
    except Exception:  # noqa: BLE001
        pass
    _stop_youtube(ctx)


def _browser_cmd(cmd: str) -> bool:
    try:
        import yt_play
        return yt_play.command(cmd)
    except Exception:  # noqa: BLE001
        return False


def _browser_now() -> str:
    try:
        import yt_play
        return yt_play.now()
    except Exception:  # noqa: BLE001
        return ""


def _play_youtube(ctx, cfg, state, query):
    if not query:
        if state.get("video_id"):                     # продолжаем с последней музыки (радио по ней)
            _start(ctx, cfg, state["video_id"], state.get("title", ""), state.get("artists", ""))
            return f"Включаю музыку, похожую на «{state.get('title', 'последний трек')}»."
        query = cfg.get("default_query", "популярные хиты")

    m = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", query)
    if m:                                    # вместо названия пришла ссылка — играем её, но не произносим
        _save({**_load(), "video_id": m.group(1), "title": "этот трек", "query": "", "ts": time.time()})
        _start(ctx, cfg, m.group(1), "этот трек", "")
        return "Включаю."
    found = search(query)
    if not found:
        _open("https://music.youtube.com/search?q=" + urllib.parse.quote(query), cfg)
        return ("Не получилось найти трек автоматически — открыл поиск YouTube Music. "
                "Если музыка не грузится, проверьте интернет или VPN.")
    vid, title, artists = found
    if "/" in title or "http" in title.lower():
        title = query if "/" not in query else "трек"
    _save({**_load(), "video_id": vid, "title": title, "artists": artists, "query": query, "ts": time.time()})
    first = _start(ctx, cfg, vid, title, artists)
    if first and first["id"] != vid:          # выбранный трек нельзя играть в окне — начнём с похожего
        title, artists = first["title"], first["artist"]
    who = f" — {artists}" if artists else ""
    return f"Включаю «{title}»{who}."
