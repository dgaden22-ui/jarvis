"""Яндекс Музыка для Джарвиса: поиск, «Моя волна», лайки, плейлисты и плеер в колонках компьютера.

Без отдельных программ и окон: треки (mp3) скачиваются в data/yamusic_cache и играют через
встроенный в Windows проигрыватель MCI (winmm). Пока Джарвис слушает или говорит — музыка тише.

Токен — YANDEX_MUSIC_TOKEN в keys.env (его записывает «Подключить Яндекс Музыку.bat»).
API Яндекс Музыки неофициальный: если Яндекс его поменяет — смотрите строки «[я.музыка]» в data/jarvis.log.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import queue
import random
import re
import sys
import threading
import time
from pathlib import Path

import httpx

import song_pick
import tastes

ROOT = Path(__file__).resolve().parent
KEYS = ROOT / "keys.env"
CACHE = ROOT / "data" / "yamusic_cache"
API = "https://api.music.yandex.net"
KEEP_FILES = 6                       # сколько скачанных треков держать в кэше
WAVE = "user:onyourwave"


def log(msg: str):
    print(f"[я.музыка] {msg}", flush=True)


class TokenError(RuntimeError):
    pass


class NoOriginal(LookupError):
    """Песня есть, но только ремиксом или в чужом исполнении (args[0] — как сказать об этом)."""
    fallback: dict | None = None      # что включить, если и на YouTube не нашлось


# ====================================================================== токен и запросы
def token() -> str:
    t = os.environ.get("YANDEX_MUSIC_TOKEN", "").strip()
    if t:
        return t
    try:                              # подключили без перезапуска — читаем keys.env сами
        for line in KEYS.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "YANDEX_MUSIC_TOKEN" and v.strip():
                return v.strip().strip('"')
    except OSError:
        pass
    return ""


def has_token() -> bool:
    return bool(token())


def _headers() -> dict:
    return {"Authorization": f"OAuth {token()}", "X-Yandex-Music-Client": "YandexMusicAndroid/24023621",
            "User-Agent": "Yandex-Music-API", "Accept-Language": "ru"}


def api(method: str, path: str, **kw):
    if not has_token():
        raise TokenError("Яндекс Музыка не подключена")
    r = httpx.request(method, API + path, headers=_headers(), timeout=15, **kw)
    if r.status_code in (401, 403):
        raise TokenError(f"Яндекс не принял токен ({r.status_code}) — запустите «Подключить Яндекс Музыку.bat»")
    r.raise_for_status()
    return r.json().get("result")


_UID: list = []


def uid() -> int:
    if not _UID:
        st = api("GET", "/account/status") or {}
        _UID.append(st["account"]["uid"])
    return _UID[0]


def account() -> dict:
    st = api("GET", "/account/status") or {}
    acc, plus = st.get("account") or {}, st.get("plus") or {}
    return {"uid": acc.get("uid"), "login": acc.get("login", ""),
            "name": acc.get("displayName") or acc.get("fullName") or acc.get("login", ""),
            "plus": bool(plus.get("hasPlus"))}


# ====================================================================== треки
def _track(t: dict) -> dict | None:
    if not t or not t.get("id"):
        return None
    if t.get("available") is False:
        return None
    title = t.get("title") or "трек"
    if t.get("version"):
        title += f" ({t['version']})"
    albums = t.get("albums") or []
    cover = t.get("coverUri") or (albums[0].get("coverUri") if albums else "") or ""
    return {"id": str(t["id"]), "album": str(albums[0]["id"]) if albums else "", "title": title,
            "artist": ", ".join(a.get("name", "") for a in (t.get("artists") or []) if a.get("name")),
            "cover": ("https://" + cover.replace("%%", "100x100")) if cover else "",
            "ms": int(t.get("durationMs") or 0)}


def _tracks(items) -> list[dict]:
    out, seen = [], set()
    for t in items or []:
        if isinstance(t, dict) and "track" in t and isinstance(t["track"], dict):
            t = t["track"]
        tr = _track(t) if isinstance(t, dict) else None
        if tr and tr["id"] not in seen:
            seen.add(tr["id"])
            out.append(tr)
    return out


def no_remix(tr: list[dict]) -> list[dict]:
    """Без ремиксов и каверов (пользователь 31.12: «никогда не включай ремиксы») — кроме случая, когда других нет."""
    return [t for t in tr if not song_pick.is_variant(t["title"])] or tr


def _original(q: str, tr: list[dict], res: dict, variant_ok: bool) -> list[dict]:
    """Оставить одну нужную запись. Если первым стоит ремикс — ищем оригинал среди треков шире, иначе NoOriginal."""
    names = [a.get("name", "") for a in ((res.get("artists") or {}).get("results") or [])[:10]]
    got, why = song_pick.pick_track(q, tr, names, variant_ok)
    if got:
        return [got]
    more = api("GET", "/search", params={"text": q, "type": "track", "page": 0, "nocorrect": "false"}) or {}
    wide = _tracks(((more.get("tracks") or {}).get("results") or [])[:30])
    got, _ = song_pick.pick_track(q, tr + [t for t in wide if t["id"] not in {x["id"] for x in tr}], names, variant_ok)
    if got:
        return [got]
    log(f"«{q}»: {why} ({tr[0]['artist']} — {tr[0]['title']})")
    raise NoOriginal(why)


def tracks_by_ids(ids: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(ids), 100):
        out += _tracks(api("POST", "/tracks", data={"track-ids": ",".join(ids[i:i + 100])}))
    return out


def station(sid: str, last: str = "") -> list[dict]:
    """Радио: «Моя волна» (user:onyourwave) или похожее на трек/исполнителя (track:ID, artist:ID)."""
    params = {"settings2": "true"}
    if last:
        params["queue"] = last
    res = api("GET", f"/rotor/station/{sid}/tracks", params=params) or {}
    return no_remix(_tracks(res.get("sequence")))


_LIKES: dict = {"at": 0.0, "tracks": []}
LIKES_MAX = 500


def likes_list(refresh: bool = False) -> list[dict]:
    """Любимые треки по порядку («Мне нравится», новые сверху); кэш на 10 минут."""
    if not refresh and _LIKES["tracks"] and time.time() - _LIKES["at"] < 600:
        return _LIKES["tracks"]
    lib = (api("GET", f"/users/{uid()}/likes/tracks") or {}).get("library") or {}
    ids = [str(t["id"]) for t in lib.get("tracks") or [] if t.get("id")][:LIKES_MAX]
    got = {t["id"]: t for t in tracks_by_ids(ids)}
    _LIKES.update(at=time.time(), tracks=[got[i] for i in ids if i in got])
    return _LIKES["tracks"]


def likes() -> list[dict]:
    tr = list(likes_list())
    random.shuffle(tr)
    return tr


def play_likes(start_id: str = "", shuffle: bool = False) -> str:
    """Играть любимые: с выбранного трека по порядку (дальше — по кругу) или вперемешку."""
    tr = list(likes_list())
    if not tr:
        raise LookupError("в «Мне нравится» пока нет треков")
    if shuffle:
        random.shuffle(tr)
    elif start_id:
        i = next((k for k, t in enumerate(tr) if t["id"] == start_id), 0)
        tr = tr[i:] + tr[:i]
    PLAYER.asked = ""
    PLAYER.start(tr, WAVE)
    t = tr[0]
    return f"Включаю «{t['title']}»" + (f" — {t['artist']}." if t["artist"] else ".")


def playlist(owner, kind) -> list[dict]:
    res = api("GET", f"/users/{owner}/playlists/{kind}") or {}
    items = res.get("tracks") or []
    full = _tracks(items)
    if len(full) < len(items):         # в ответе бывают только номера треков — дозапрашиваем
        have = {t["id"] for t in full}
        ids = [str(x.get("id")) for x in items if x.get("id") and str(x.get("id")) not in have]
        full += tracks_by_ids(ids[:200])
    return full


def my_playlist(name: str):
    want = name.lower().strip()
    for p in api("GET", f"/users/{uid()}/playlists/list") or []:
        title = (p.get("title") or "").lower()
        if title and (want == title or want in title or title in want):
            return p["title"], playlist(uid(), p["kind"])
    return None


def like(track_id: str):
    api("POST", f"/users/{uid()}/likes/tracks/add-multiple", data={"track-ids": track_id})


def resolve(query: str) -> dict:
    """Что играть: {'title': как назвать вслух, 'tracks': [...], 'station': радио на продолжение}."""
    q = query.strip()
    ql = q.lower().replace("ё", "е")
    if not q or re.fullmatch(r"(мо[юяей]|мою|свою)? ?(волн\w*)|my wave|что-нибудь|что нибудь|музык\w*", ql):
        return {"title": "«Мою волну»", "tracks": station(WAVE), "station": WAVE}
    if re.fullmatch(r"(мои |мое |мою |свои )?(лайки|лайкнутые|любимые( треки| песни)?|понравившиеся( треки)?|"
                    r"мне нравится|избранное|мои треки|мою музыку|мою коллекцию|коллекци\w*)", ql):
        return {"title": "ваши любимые треки", "tracks": likes(), "station": WAVE}
    m = re.fullmatch(r"(?:мой |мою |мои )?плейлист\w* (.+)", ql)
    if m:
        mine = my_playlist(m.group(1))
        if mine:
            return {"title": f"плейлист «{mine[0]}»", "tracks": mine[1], "station": WAVE}
        q = m.group(1)

    q, variant_ok = song_pick.clean(q)
    res = api("GET", "/search", params={"text": q, "type": "all", "page": 0, "nocorrect": "false"}) or {}
    best = res.get("best") or {}
    kind, r = best.get("type"), best.get("result") or {}
    try:
        if kind == "artist" and r.get("id"):
            got = api("GET", f"/artists/{r['id']}/tracks", params={"page": 0, "page-size": 30}) or {}
            tr = _tracks(got.get("tracks"))
            tr = tr if variant_ok else no_remix(tr)
            got = {"title": r.get("name") or q, "tracks": tr, "station": f"artist:{r['id']}", "artist": True}
            if song_pick.named_song(q, r.get("name") or ""):      # назвали песню, а не просто исполнителя
                more = api("GET", "/search", params={"text": q, "type": "track", "page": 0, "nocorrect": "false"}) or {}
                hit = song_pick.by_words(q, _tracks(((res.get("tracks") or {}).get("results") or [])
                                                    + ((more.get("tracks") or {}).get("results") or [])[:30]))
                if hit:
                    hit = _original(q, hit, res, variant_ok)
                    return {"title": None, "tracks": hit, "station": f"track:{hit[0]['id']}"}
                log(f"«{q}»: такой песни нет, есть только исполнитель {r.get('name')}")
                e = NoOriginal("")
                e.fallback = got if tr else None
                raise e
            if tr:
                return got
        if kind == "album" and r.get("id"):
            got = api("GET", f"/albums/{r['id']}/with-tracks") or {}
            tr = _tracks([t for vol in got.get("volumes") or [] for t in vol])
            if len(tr) == 1 or (tr and not variant_ok and song_pick.is_variant(tr[0]["title"])):
                # сингл из одной песни — выбираем запись, как среди треков
                tr = _original(q, tr[:1] + _tracks((res.get("tracks") or {}).get("results")), res, variant_ok)
                return {"title": None, "tracks": tr, "station": f"track:{tr[0]['id']}"}
            if tr:
                return {"title": f"альбом «{got.get('title') or r.get('title')}»", "tracks": tr,
                        "station": f"track:{tr[0]['id']}"}
        if kind == "playlist" and r.get("kind"):
            owner = (r.get("owner") or {}).get("uid") or r.get("uid")
            tr = playlist(owner, r["kind"])
            if tr:
                return {"title": f"плейлист «{r.get('title')}»", "tracks": tr, "station": f"track:{tr[0]['id']}"}
        if kind == "track":
            tr = _tracks([r] + ((res.get("tracks") or {}).get("results") or [])[:20])
            if tr:
                tr = _original(q, tr, res, variant_ok)
                return {"title": None, "tracks": tr, "station": f"track:{tr[0]['id']}"}
    except (TokenError, NoOriginal):
        raise
    except Exception as e:  # noqa: BLE001
        log(f"лучший результат ({kind}) не открылся: {e}")
    tr = _tracks(((res.get("tracks") or {}).get("results") or [])[:10])
    if not tr:
        raise LookupError(f"ничего не нашлось по запросу «{q}»")
    tr = _original(q, tr, res, variant_ok)
    return {"title": None, "tracks": tr, "station": f"track:{tr[0]['id']}"}


# ====================================================================== ссылка на mp3
_SIGN_OLD = "XGRlBW9FXlekgbPrRHuSiA"
_SIGN_KEYS = ("kzqU4XhfCaY6B6JTHODeq5", "p93jhgh689SBReK6ghtw62")


def _url_old(track_id: str) -> tuple[str, bytes | None]:
    infos = api("GET", f"/tracks/{track_id}/download-info") or []
    mp3 = [i for i in infos if i.get("codec") == "mp3" and not i.get("preview")]
    if not mp3:
        raise RuntimeError("полной версии нет (только отрывок) — проверьте подписку Плюс")
    best = max(mp3, key=lambda i: i.get("bitrateInKbps", 0))
    xml = httpx.get(best["downloadInfoUrl"], headers=_headers(), timeout=15).text

    def tag(n):
        m = re.search(rf"<{n}>([^<]*)</{n}>", xml)
        if not m:
            raise RuntimeError(f"в ответе нет поля {n}")
        return m.group(1)
    host, path, ts, s = tag("host"), tag("path"), tag("ts"), tag("s")
    sign = hashlib.md5((_SIGN_OLD + path[1:] + s).encode()).hexdigest()
    return f"https://{host}/get-mp3/{sign}/{ts}{path}", None


def _url_new(track_id: str) -> tuple[str, bytes | None]:
    err = None
    for key in _SIGN_KEYS:
        for transport in ("raw", "encraw"):
            p = {"ts": str(int(time.time())), "trackId": track_id, "quality": "hq", "codecs": "mp3",
                 "transports": transport}
            msg = "".join(p.values()).replace(",", "")
            p["sign"] = base64.b64encode(hmac.new(key.encode(), msg.encode(), hashlib.sha256).digest()).decode()[:-1]
            try:
                info = (api("GET", "/get-file-info", params=p) or {}).get("downloadInfo") or {}
                url = info.get("url") or (info.get("urls") or [None])[0]
                if url:
                    k = info.get("key")
                    return url, (bytes.fromhex(k) if k and transport == "encraw" else None)
            except TokenError:
                raise
            except Exception as e:  # noqa: BLE001
                err = e
    raise RuntimeError(f"get-file-info: {err}")


def mp3_url(track_id: str) -> tuple[str, bytes | None]:
    errors = []
    for fn in (_url_old, _url_new):
        try:
            return fn(track_id)
        except TokenError:
            raise
        except Exception as e:  # noqa: BLE001
            errors.append(f"{fn.__name__}: {e}")
    raise RuntimeError("не получил ссылку на трек — " + " | ".join(errors))


_DL_LOCK = threading.Lock()
_DL_BUSY: dict[str, threading.Event] = {}


def download(track_id: str) -> Path:
    """Скачать трек в кэш (если уже есть — сразу вернуть путь)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    dst = CACHE / f"{track_id}.mp3"
    with _DL_LOCK:
        busy = _DL_BUSY.get(track_id)
        if not busy and dst.exists() and dst.stat().st_size > 20000:
            return dst
        mine = busy is None
        if mine:
            busy = _DL_BUSY[track_id] = threading.Event()
    if not mine:                       # этот трек уже качает другой поток — ждём
        busy.wait(90)
        if dst.exists():
            return dst
        raise RuntimeError("трек не скачался")
    try:
        url, key = mp3_url(track_id)
        part = dst.with_suffix(f".{threading.get_ident()}.part")
        with httpx.stream("GET", url, headers={"User-Agent": "Yandex-Music-API"}, timeout=30,
                          follow_redirects=True) as r:
            r.raise_for_status()
            with open(part, "wb") as f:
                for chunk in r.iter_bytes(65536):
                    f.write(chunk)
        if key:                        # зашифрованный файл (encraw): AES-CTR, начальный счётчик — нули
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            d = Cipher(algorithms.AES(key), modes.CTR(b"\x00" * 16)).decryptor()
            part.write_bytes(d.update(part.read_bytes()) + d.finalize())
        if part.stat().st_size < 20000:
            part.unlink(missing_ok=True)
            raise RuntimeError("скачался слишком маленький файл")
        os.replace(part, dst)
        _clean_cache()
        return dst
    finally:
        with _DL_LOCK:
            _DL_BUSY.pop(track_id, None)
        busy.set()


def _clean_cache():
    try:
        files = sorted(CACHE.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files[KEEP_FILES:]:
            try:
                p.unlink()
            except OSError:
                pass                   # файл сейчас играет — удалим в следующий раз
        for p in CACHE.glob("*.part"):
            if time.time() - p.stat().st_mtime > 600:
                p.unlink(missing_ok=True)
    except OSError:
        pass


# ====================================================================== плеер (Windows MCI)
def _mci(cmd: str) -> str:
    import ctypes
    buf = ctypes.create_unicode_buffer(512)
    err = ctypes.windll.winmm.mciSendStringW(cmd, buf, 511, 0)
    if err:
        eb = ctypes.create_unicode_buffer(512)
        ctypes.windll.winmm.mciGetErrorStringW(err, eb, 511)
        raise RuntimeError(f"MCI «{cmd.split()[0]}»: {eb.value or err}")
    return buf.value


def _ui_mode() -> str:
    """Что сейчас делает окно Джарвиса (слушает/говорит) — чтобы приглушать музыку."""
    for name in ("__main__", "server"):
        st = getattr(sys.modules.get(name), "UI_STATE", None)
        if isinstance(st, dict) and time.time() - st.get("at", 0) < 8:
            return st.get("mode", "")
    return ""


class Player:
    ALIAS = "jarvisym"

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.tracks: list[dict] = []
        self.i = 0
        self.station = ""
        self.asked = ""               # что просили включить: названное вслух стоп-словам не подчиняется
        self.on = False
        self.paused = False
        self.loading = False
        self.opened = False
        self.vol = -1
        self.fails = 0
        self.error = ""
        self._thread: threading.Thread | None = None

    # ---------- снаружи (из умений)
    def start(self, tracks: list[dict], station: str = ""):
        self._ensure()
        self.q.put(("start", (tracks, station)))

    def command(self, cmd: str):
        self._ensure()
        self.q.put((cmd, None))

    def active(self) -> bool:
        return self.on

    def current(self) -> dict | None:
        if self.on and 0 <= self.i < len(self.tracks):
            return self.tracks[self.i]
        return None

    def status(self) -> dict:
        t = self.current()
        title = (f"{t['artist']} — {t['title']}" if t["artist"] else t["title"]) if t else ""
        return {"on": self.on, "title": title, "playing": self.on and not self.paused and not self.loading}

    # ---------- поток плеера: все команды MCI — только отсюда
    def _ensure(self):
        if not self._thread or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="yamusic", daemon=True)
            self._thread.start()

    def _loop(self):
        while True:
            try:
                cmd, arg = self.q.get(timeout=0.4)
            except queue.Empty:
                cmd = None
            try:
                if cmd:
                    self._do(cmd, arg)
                self._tick()
            except Exception as e:  # noqa: BLE001
                log(f"ошибка плеера: {e}")

    def _do(self, cmd, arg):
        if cmd == "start":
            self.tracks, self.station = list(arg[0]), arg[1]
            self.i, self.fails, self.on, self.paused = 0, 0, True, False
            self._play()
        elif not self.on:
            return
        elif cmd in ("pause", "play", "toggle"):
            if not self.opened:
                return
            if self.paused:                      # «продолжи» / повторное «пауза»
                _mci(f"resume {self.ALIAS}")
                self.paused = False
            elif cmd != "play":
                _mci(f"pause {self.ALIAS}")
                self.paused = True
        elif cmd == "next":
            self._next()
        elif cmd in ("prev", "previous"):
            pos = self._pos()
            if pos > 5000 or self.i == 0:
                self._play()                    # как в плеерах: сначала — в начало трека
            else:
                self.i -= 1
                self._play()
        elif cmd == "refilter":                  # новое правило про музыку — чистим очередь после текущего трека
            self.tracks = self.tracks[:self.i + 1] + tastes.filter_tracks(self.tracks[self.i + 1:], self.asked)
        elif cmd == "stop":
            self._close()
            self.on, self.paused, self.tracks = False, False, []

    def _pos(self) -> int:
        try:
            return int(_mci(f"status {self.ALIAS} position") or 0)
        except Exception:  # noqa: BLE001
            return 0

    def _close(self):
        if self.opened:
            try:
                _mci(f"close {self.ALIAS}")
            except Exception:  # noqa: BLE001
                pass
        self.opened = False

    def _play(self):
        self._close()
        self.paused = False
        while self.on and self.fails < 5:
            t = self.current()
            if not t:
                if not self._extend():
                    log("очередь закончилась")
                    self.on = False
                    return
                continue
            self.loading = True
            try:
                path = download(t["id"])
                _mci(f'open "{path}" type mpegvideo alias {self.ALIAS}')
                self.opened = True
                _mci(f"set {self.ALIAS} time format milliseconds")
                self.vol = -1
                self._duck()
                _mci(f"play {self.ALIAS}")
                self.fails = 0
                self.error = ""
                log(f"играет: {t['artist']} — {t['title']}")
                self._prefetch()
                return
            except TokenError as e:
                self.error = str(e)
                log(self.error)
                self.on = False
                return
            except Exception as e:  # noqa: BLE001
                self.fails += 1
                self.error = str(e)
                log(f"трек {t['id']} пропущен: {e}")
                self._close()
                self.i += 1
            finally:
                self.loading = False
        if self.fails >= 5:
            log("пять треков подряд не запустились — выключаю")
            self.on = False

    def _next(self):
        self.i += 1
        self._play()

    def _extend(self) -> bool:
        """Очередь кончилась — добираем похожие треки по радио (или «Мою волну»)."""
        last = self.tracks[-1]["id"] if self.tracks else ""
        have = {t["id"] for t in self.tracks}
        for sid in dict.fromkeys([self.station, WAVE]):
            if not sid:
                continue
            try:
                prev = last
                for _ in range(3):               # вся порция под запретом пользователя — берём следующую
                    got = station(sid, prev)
                    add = [t for t in tastes.filter_tracks(got, self.asked) if t["id"] not in have]
                    if add:
                        self.tracks += add
                        return True
                    if not got or got[-1]["id"] == prev:
                        break
                    prev = got[-1]["id"]
            except TokenError:
                raise
            except Exception as e:  # noqa: BLE001
                log(f"радио {sid} не ответило: {e}")
        return False

    def _prefetch(self):
        def go(nxt):
            try:
                download(nxt["id"])
            except Exception as e:  # noqa: BLE001
                log(f"заранее скачать не вышло: {e}")
        if self.i + 1 >= len(self.tracks):
            try:
                self._extend()
            except Exception:  # noqa: BLE001
                pass
        if self.i + 1 < len(self.tracks):
            threading.Thread(target=go, args=(self.tracks[self.i + 1],), daemon=True).start()

    def _duck(self):
        mode = _ui_mode()
        v = 150 if mode == "listening" else 250 if mode == "speaking" else 1000
        if v != self.vol and self.opened:
            try:
                _mci(f"setaudio {self.ALIAS} volume to {v}")
                self.vol = v
            except Exception:  # noqa: BLE001
                self.vol = v

    def _tick(self):
        if not (self.on and self.opened):
            return
        self._duck()
        if self.paused:
            return
        try:
            mode = _mci(f"status {self.ALIAS} mode")
        except Exception:  # noqa: BLE001
            mode = "stopped"
        if mode == "stopped":
            self._next()


PLAYER = Player()


def play(query: str, got: dict | None = None) -> str:
    """Найти и включить (got — уже найденное). Возвращает фразу для ответа."""
    got = got or resolve(query)
    if not got["tracks"]:
        raise LookupError("пустой список треков")
    PLAYER.asked = song_pick.clean(query)[0] if query.strip() else ""
    if got.get("title"):                 # список, а не одна названная песня: без того, что пользователь просил не включать
        got["tracks"] = tastes.filter_tracks(got["tracks"], PLAYER.asked) or got["tracks"]
    PLAYER.start(got["tracks"], got.get("station", ""))
    first = got["tracks"][0]
    if got.get("title"):
        return f"Включаю {got['title']}."
    who = f" — {first['artist']}" if first["artist"] else ""
    return f"Включаю «{first['title']}»{who}."
