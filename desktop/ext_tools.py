"""Расширения для встроенного браузера Джарвиса (10.12.2026): скачать из Chrome Web Store / Edge Add-ons и распаковать.

Edge в фоне подключает их через CDP (Extensions.loadUnpacked) при каждом запуске — browser_core.ext_load_all().
Папки — data/browser_extensions/<id из магазина>/, список и вкл/выкл — data/browser_extensions/_state.json.
"""
from __future__ import annotations

import base64
import io
import json
import re
import shutil
import struct
import urllib.request
import zipfile
from pathlib import Path

CWS = ("https://clients2.google.com/service/update2/crx?response=redirect&prodversion=158.0&acceptformat=crx2,crx3"
       "&x=id%3D{id}%26installsource%3Dondemand%26uc")
EDGE = ("https://edge.microsoft.com/extensionwebstorebase/v1/crx?response=redirect&prod=chromiumcrx&prodchannel="
        "&x=id%3D{id}%26installsource%3Dondemand%26uc")
ID_RE = re.compile(r"\b([a-p]{32})\b")


def _zip_bytes(crx: bytes) -> bytes:
    """CRX = заголовок + обычный zip."""
    if crx[:4] != b"Cr24":
        if crx[:2] == b"PK":
            return crx
        raise ValueError("магазин вернул не расширение (возможно, оно платное или недоступно)")
    ver = struct.unpack("<I", crx[4:8])[0]
    if ver == 3:
        hl = struct.unpack("<I", crx[8:12])[0]
        return crx[12 + hl:]
    if ver == 2:
        kl, sl = struct.unpack("<II", crx[8:16])
        return crx[16 + kl + sl:]
    raise ValueError(f"неизвестный формат CRX v{ver}")


def install(url: str, ext_dir: Path) -> tuple[str, str]:
    """Ссылка на страницу расширения (или его id) → распакованная папка. Возвращает (папка, название)."""
    url = (url or "").strip()
    m = ID_RE.search(url)
    if not m:
        raise ValueError("В ссылке нет id расширения. Скопируйте адрес страницы расширения в Chrome Web Store "
                         "(chromewebstore.google.com/detail/…) или Edge Add-ons.")
    eid = m.group(1)
    sources = [EDGE, CWS] if "microsoft" in url else [CWS, EDGE]
    data, err = b"", ""
    for src in sources:
        try:
            req = urllib.request.Request(src.format(id=eid), headers={"User-Agent": "Mozilla/5.0 Chrome/158.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if data[:4] == b"Cr24" or data[:2] == b"PK":
                break
            data = b""
        except Exception as e:  # noqa: BLE001
            err = str(e)
    if not data:
        raise ValueError("Не скачал расширение из магазина" + (f": {err[:120]}" if err else ""))
    target = ext_dir / eid
    tmp = ext_dir / (eid + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(_zip_bytes(data))) as z:
        for n in z.namelist():                      # без выхода за пределы папки
            p = (tmp / n).resolve()
            if not str(p).startswith(str(tmp.resolve())):
                raise ValueError("подозрительный архив расширения")
        z.extractall(tmp)
    shutil.rmtree(tmp / "_metadata", ignore_errors=True)   # подпись магазина — для распакованного мешает
    if not (tmp / "manifest.json").exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("в архиве нет manifest.json")
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)
    return eid, manifest_info(target)["name"] or eid


def _msg(d: Path, mf: dict, s: str) -> str:
    """__MSG_appName__ → текст из _locales (ru, потом язык по умолчанию, потом en)."""
    m = re.fullmatch(r"__MSG_(\w+)__", s or "")
    if not m:
        return s or ""
    key = m.group(1).lower()
    for loc in ("ru", mf.get("default_locale") or "en", "en", "en_US"):
        try:
            msgs = json.loads((d / "_locales" / loc / "messages.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        for k, v in msgs.items():
            if k.lower() == key and isinstance(v, dict):
                return v.get("message", "")
    return ""


def manifest_info(d: Path) -> dict:
    try:
        mf = json.loads((d / "manifest.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        mf = {}
    act = mf.get("action") or mf.get("browser_action") or mf.get("page_action") or {}
    opts = (mf.get("options_ui") or {}).get("page") or mf.get("options_page") or ""
    icon = ""
    icons = mf.get("icons") or (act.get("default_icon") if isinstance(act.get("default_icon"), dict) else {}) or {}
    if isinstance(icons, dict) and icons:
        best = sorted(icons.items(), key=lambda kv: abs(int(re.sub(r"\D", "", str(kv[0])) or 0) - 48))[0][1]
        try:
            raw = (d / str(best).lstrip("/")).read_bytes()
            if len(raw) < 200_000:
                kind = "svg+xml" if str(best).endswith(".svg") else "png"
                icon = f"data:image/{kind};base64," + base64.b64encode(raw).decode()
        except OSError:
            pass
    return {"name": _msg(d, mf, mf.get("name", "")) or mf.get("short_name", ""), "version": mf.get("version", ""),
            "icon": icon, "popup": str(act.get("default_popup") or "").lstrip("/"), "options": str(opts).lstrip("/")}
