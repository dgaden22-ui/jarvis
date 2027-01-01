"""Команды для приложения на телефоне, добавленные 30.11.2026 (j64): камеры клиники, финансы, наблюдения за
трансляциями, история встроенного браузера. Подключаются в remote_link.METHODS (METHODS.update(phone_more.METHODS)).

Картинки уходят через посредника (jarvis.example.com) — поэтому кадры уменьшаются здесь, на компьютере:
сетка камер ≈ 360 px, одна камера ≈ 960 px (высокое качество — 1280 px).
"""
from __future__ import annotations

import base64
import io
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _api() -> dict:
    import remote_link
    return remote_link.S.get("api") or {}


def _jpeg_small(data: bytes, width: int, quality: int = 62) -> str:
    """JPEG → уменьшенный JPEG в base64 (если Pillow не справился — как есть)."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        if im.width > width:
            im = im.resize((width, max(1, int(im.height * width / im.width))), Image.LANCZOS)
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
        data = out.getvalue()
    except Exception:  # noqa: BLE001
        pass
    return base64.b64encode(data).decode()


# ------------------------------------------------------------------ камеры клиники
def _ccam():
    import clinic_cams_core
    return clinic_cams_core


def m_ccam_config(_p):
    cc = _ccam()
    c = cc.conf()
    names = c.get("names") or {}
    return {"channels": [{"ch": int(n), "name": names.get(str(n)) or f"D{int(n):02d}"} for n in c.get("channels") or []],
            "login": cc.login_set(), "ready": bool(cc._python())}


def m_ccam_grid(p):
    """Сетка: последние кадры всех каналов (или p.chs), уменьшенные. Пока сетку спрашивают — она обновляется."""
    import httpx
    cc = _ccam()
    if not cc.login_set():
        return {"ok": False, "error": "регистратор не подключён — на компьютере «Подключить камеры клиники.bat»"}
    if not _wait_worker(cc, 20):
        return {"ok": False, "starting": True, "error": "запускаю программу камер на компьютере…"}
    c = cc.conf()
    names = c.get("names") or {}
    chs = [int(x) for x in (p.get("chs") or c.get("channels") or [])][:16]
    width = max(200, min(int(p.get("w") or 360), 640))
    items = []
    with httpx.Client(timeout=3, trust_env=False) as cl:
        if p.get("first") or time.time() - _GRID["at"] > 30:     # сетку давно не смотрели — разбудить и дать снять кадры
            try:
                cl.get(cc.URL + f"/snap?ch={chs[0] if chs else 1}")
            except Exception:  # noqa: BLE001
                pass
            t0 = time.time()
            while time.time() - t0 < 8:
                try:
                    st = cl.get(cc.URL + "/state").json().get("channels") or {}
                    if sum(1 for v in st.values() if v.get("has")) >= min(3, len(chs)):
                        break
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.5)
        _GRID["at"] = time.time()
        for ch in chs:
            it = {"ch": ch, "name": names.get(str(ch)) or f"D{ch:02d}"}
            try:
                r = cl.get(cc.URL + f"/snap?ch={ch}")
                if r.status_code == 200:
                    it["img"] = _jpeg_small(r.content, width, 58)
                else:
                    try:
                        it["err"] = r.json().get("error") or "нет кадра"
                    except ValueError:
                        it["err"] = "нет кадра"
            except Exception as ex:  # noqa: BLE001
                it["err"] = str(ex)[:80]
            items.append(it)
    return {"ok": True, "items": items, "ts": time.time()}


_GRID = {"at": 0.0}


def _wait_worker(cc, seconds: float) -> bool:
    """Запустить программу камер, если не запущена, и дождаться её (OpenCV грузится несколько секунд)."""
    t0 = time.time()
    while time.time() - t0 < seconds:
        if cc.ensure() == "":
            return True
        time.sleep(0.7)
    return cc.alive()


class _Live:
    """Живой поток одного канала: читаем MJPEG из программы камер и держим последний кадр.
    Телефон спрашивает кадр раз в ~0,7 с; 20 с без вопросов — поток закрывается."""

    def __init__(self, ch: int, main: bool):
        self.ch, self.main = ch, main
        self.jpg: bytes | None = None
        self.ts = 0.0
        self.asked = time.time()
        self.err = ""
        self.stop = False
        threading.Thread(target=self._run, daemon=True, name=f"ccam-live-{ch}").start()

    def _run(self):
        import httpx
        cc = _ccam()
        buf = b""
        try:
            with httpx.stream("GET", cc.URL + f"/live?ch={self.ch}&q={'main' if self.main else 'sub'}",
                              timeout=httpx.Timeout(10, read=15), trust_env=False) as r:
                if r.status_code != 200:
                    self.err = "поток не открылся"
                    return
                for chunk in r.iter_bytes():
                    if self.stop or time.time() - self.asked > 20:
                        break
                    buf += chunk
                    while True:
                        a = buf.find(b"\xff\xd8")
                        b = buf.find(b"\xff\xd9", a + 2) if a >= 0 else -1
                        if a < 0 or b < 0:
                            if len(buf) > 8_000_000:
                                buf = buf[-2_000_000:]
                            break
                        self.jpg, self.ts = buf[a:b + 2], time.time()
                        buf = buf[b + 2:]
        except Exception as ex:  # noqa: BLE001
            self.err = str(ex)[:120] or "поток прервался"
        finally:
            self.stop = True


_LIVE: dict = {}
_LIVE_LOCK = threading.Lock()


def m_ccam_frame(p):
    """Кадр одной камеры «вживую». p: ch, q=sub|main."""
    cc = _ccam()
    ch, main = int(p.get("ch") or 1), p.get("q") == "main"
    if not _wait_worker(cc, 20):
        return {"ok": False, "starting": True, "error": "запускаю программу камер на компьютере…"}
    key = (ch, main)
    with _LIVE_LOCK:
        for k, lv in list(_LIVE.items()):                 # другой канал больше не смотрят — закрываем
            if k != key:
                lv.stop = True
                _LIVE.pop(k, None)
        lv = _LIVE.get(key)
        if lv is None or lv.stop:
            lv = _LIVE[key] = _Live(ch, main)
        lv.asked = time.time()
    t0 = time.time()
    since = float(p.get("after") or 0)
    while time.time() - t0 < 8 and not lv.stop and (lv.jpg is None or lv.ts <= since):
        time.sleep(0.05)
    if lv.jpg is None:
        return {"ok": False, "error": lv.err or "кадра пока нет — ещё раз через секунду"}
    return {"ok": True, "ch": ch, "img": _jpeg_small(lv.jpg, 1280 if main else 960, 70), "ts": lv.ts}


def m_ccam_stop(_p):
    with _LIVE_LOCK:
        for lv in _LIVE.values():
            lv.stop = True
        _LIVE.clear()
    return {"ok": True}


def m_ccam_rename(p):
    cc = _ccam()
    ch, name = int(p.get("ch") or 0), str(p.get("name") or "").strip()[:40]
    c = cc.conf()
    if ch not in [int(x) for x in c.get("channels") or []]:
        raise ValueError("нет такого канала")
    names = c.setdefault("names", {})
    if name:
        names[str(ch)] = name
    else:
        names.pop(str(ch), None)
    cc.save(c)
    return {"ok": True, "ch": ch, "name": name or f"D{ch:02d}"}


# ------------------------------------------------------------------ финансы
def _fin():
    import finance_core
    return finance_core


def m_fin_summary(p):
    """Сводка «Финансов» для телефона: итоги с прошлым периодом, доход по врачам, расходы по статьям (топ строк)."""
    fc = _fin()
    preset = str(p.get("preset") or "month")
    s = fc.summary(preset, str(p.get("from") or ""), str(p.get("to") or ""), with_prev=True, force=bool(p.get("force")))
    inc = s.get("income") or {}
    exp = s.get("expenses") or {}
    groups = []
    for g in exp.get("groups") or []:
        if not g.get("total") and not g.get("count"):
            continue
        groups.append({"key": g["key"], "name": g["name"], "total": g["total"], "share": g.get("share", 0),
                       "count": g.get("count", 0),
                       "items": [{"name": i["name"], "total": i["total"], "count": i.get("count", 0),
                                  "manual": bool(i.get("manual"))} for i in (g.get("items") or [])[:12]],
                       "more": max(0, len(g.get("items") or []) - 12)})
    dups = s.get("dups") or {}
    return {
        "period": s.get("period"), "totals": s.get("totals"),
        "income": {k: inc.get(k) for k in ("total", "cash", "card", "visits", "first", "error")} |
                  {"doctors": [{"name": d["name"], "spec": d.get("spec", ""), "total": d["total"], "visits": d["visits"],
                                "share": d.get("share", 0)} for d in (inc.get("doctors") or [])]},
        "expenses": {"total": exp.get("total", 0), "manual_total": exp.get("manual_total", 0), "check": exp.get("check", 0),
                     "groups": groups, "registry": bool((exp.get("registry") or {}).get("exists"))},
        "dups_pending": len(dups.get("pending") or []),
        "updated": s.get("updated") or 0, "job": s.get("job") or {},
    }


def m_fin_dups(_p):
    d = _fin().dups_info()
    return {"pending": d.get("pending") or [], "decided": (d.get("decided") or [])[-30:][::-1], "days": d.get("days", 5)}


def m_fin_decide(p):
    dec = str(p.get("decision") or "")
    if dec not in ("dup", "different", "reset"):
        raise ValueError("решение: dup, different или reset")
    d = _fin().decide_dup(str(p.get("id") or ""), dec)
    return {"pending": d.get("pending") or [], "decided": (d.get("decided") or [])[-30:][::-1], "days": d.get("days", 5)}


def m_fin_refresh(_p):
    return _fin().refresh(False)


# ------------------------------------------------------------------ наблюдения за трансляциями
def _sw():
    sw = (_api().get("plugins") or {}).get("stream_watch")
    if sw is None:
        raise ValueError("умение наблюдения не загружено — перезапустите Джарвиса")
    return sw


def m_watch_list(_p):
    sw = _sw()
    out = []
    for wid, w in list(sw.W.items()):
        cfg, st = w["cfg"], w["st"]
        shot = Path(sw.SHOTS) / wid / "last.jpg"
        out.append({"id": wid, "cond": cfg.get("cond", ""), "src": cfg.get("src", "builtin"),
                    "title": cfg.get("title") or cfg.get("tab", ""), "tab": cfg.get("tab", ""),
                    "interval": cfg.get("interval"), "once": bool(cfg.get("once")), "created": cfg.get("created", ""),
                    "seen": st.get("seen", ""), "note": st.get("note", ""), "match": bool(st.get("match")),
                    "details": st.get("details", ""), "hits": st.get("hits", 0), "looked_at": st.get("looked_at", 0),
                    "sent_at": st.get("sent_at", 0), "engine": st.get("engine", ""), "ok": st.get("ok", True),
                    "has_shot": shot.exists()})
    return {"items": out}


def m_watch_shot(p):
    sw = _sw()
    wid = str(p.get("id") or "")
    f = Path(sw.SHOTS) / wid / "last.jpg"
    if not wid or not f.exists():
        raise ValueError("кадра ещё нет")
    return {"img": _jpeg_small(f.read_bytes(), int(p.get("w") or 900), 66), "ts": f.stat().st_mtime}


def m_watch_stop(p):
    sw = _sw()
    wid = str(p.get("id") or "").strip()
    text = sw.run("stopall", _api()) if wid in ("", "all") else sw.run(f"stop | {wid}", _api())
    return {"text": text}


def m_watch_start(p):
    sw = _sw()
    cond = str(p.get("cond") or "").strip()
    if not cond:
        raise ValueError("напишите, что ждать на экране")
    arg = f"start | {cond} | interval={int(p.get('interval') or 30)}"
    if p.get("src") == "chrome":
        arg += " | chrome"
    if p.get("once"):
        arg += " | once"
    return {"text": sw.run(arg, _api())}


# ------------------------------------------------------------------ история встроенного браузера
def m_browser_history(p):
    import browser_core
    if not hasattr(browser_core, "history"):
        raise ValueError("истории ещё нет — перезапустите Джарвиса")
    return {"items": browser_core.history(str(p.get("q") or ""), max(1, min(int(p.get("limit") or 200), 1000)))}


def m_browser_history_remove(p):
    import browser_core
    url = str(p.get("url") or "")
    if url:
        n = browser_core.history_remove(url=url)
    else:
        n = browser_core.history_remove(since=float(p.get("since") or 0))
    return {"removed": n}


METHODS = {
    "ccam_config": m_ccam_config, "ccam_grid": m_ccam_grid, "ccam_frame": m_ccam_frame, "ccam_stop": m_ccam_stop,
    "ccam_rename": m_ccam_rename,
    "fin_summary": m_fin_summary, "fin_dups": m_fin_dups, "fin_decide": m_fin_decide, "fin_refresh": m_fin_refresh,
    "watch_list": m_watch_list, "watch_shot": m_watch_shot, "watch_stop": m_watch_stop, "watch_start": m_watch_start,
    "browser_history": m_browser_history, "browser_history_remove": m_browser_history_remove,
}
