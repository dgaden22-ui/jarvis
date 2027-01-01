"""Собственный поиск в интернете Джарвиса — чтобы свежие данные были и у резервного ИИ (у Claude поиск свой).

Поиск — Yandex Search API (Яндекс Облако; тот же каталог и ключ, что у YandexGPT, роль search-api.webSearch.user).
Чтение страниц — сам Джарвис: скачивает страницу и вытаскивает текст.
Настройки: config.json → "brain": {"search": {"provider": "yandex", "folder_id": "…"}};
ключ — SEARCH_API_KEY в keys.env (если его нет — YANDEX_AI_KEY, ключ YandexGPT).
"""
from __future__ import annotations

import base64
import html
import os
import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36", "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.6"}
SYNC_URL = "https://searchapi.api.cloud.yandex.net/v2/web/search"
ASYNC_URL = "https://searchapi.api.cloud.yandex.net/v2/web/searchAsync"
OPS_URL = "https://operation.api.cloud.yandex.net/operations/"


def settings(config: dict) -> dict | None:
    b = config.get("brain") or {}
    s = b.get("search") or {}
    if s.get("provider") != "yandex":
        return None
    folder = s.get("folder_id") or (b.get("backup") or {}).get("folder_id") or next(
        (x.get("folder_id") for x in (b.get("backups") or []) if isinstance(x, dict) and x.get("folder_id")), None)
    try:
        from dotenv import dotenv_values
        keys = dotenv_values(ROOT / "keys.env")
    except Exception:  # noqa: BLE001
        keys = {}
    old = (keys.get("BACKUP_AI_KEY") or "").strip()
    key = (keys.get("SEARCH_API_KEY") or keys.get("YANDEX_AI_KEY") or os.getenv("SEARCH_API_KEY")
           or (old if old.startswith("AQVN") else "") or "").strip()   # общий ключ — только если он яндексовский
    try:
        from backup_ai import clean_key
        key = clean_key(key)
    except Exception:  # noqa: BLE001
        pass
    if not folder or not key:
        return None
    return {"folder_id": folder, "key": key, "proxy": s.get("proxy") or None}


def _body(s: dict, query: str, n: int) -> dict:
    return {"query": {"searchType": "SEARCH_TYPE_RU", "queryText": query[:400], "familyMode": "FAMILY_MODE_MODERATE"},
            "groupSpec": {"groupMode": "GROUP_MODE_DEEP", "groupsOnPage": str(n), "docsInGroup": "1"},
            "maxPassages": "3", "l10n": "LOCALIZATION_RU", "folderId": s["folder_id"], "responseFormat": "FORMAT_XML"}


def _text(el) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def parse_xml(xml: str) -> list[dict]:
    root = ET.fromstring(xml)
    err = root.find(".//error")
    if err is not None and not root.findall(".//doc"):
        raise RuntimeError(f"Яндекс Поиск: {_text(err)}")
    out = []
    for doc in root.iter("doc"):
        out.append({"url": _text(doc.find("url")), "title": _text(doc.find("title")),
                    "snippet": " … ".join(_text(p) for p in doc.iter("passage"))[:600]})
    return out


def search(config: dict, query: str, n: int = 5) -> list[dict]:
    """[{url, title, snippet}] — исключение, если поиск не подключён или не ответил."""
    s = settings(config)
    if not s:
        raise RuntimeError("поиск не подключён")
    headers = {"Authorization": f"Api-Key {s['key']}", "Content-Type": "application/json"}
    kw = {"proxy": s["proxy"]} if s.get("proxy") else {}
    body = _body(s, query, n)
    with httpx.Client(timeout=30, **kw) as c:
        def post(url):
            for attempt in range(2):                 # обрыв связи бывает разовым — пробуем ещё раз
                try:
                    return c.post(url, json=body, headers=headers)
                except httpx.TransportError as e:
                    last = e
                    time.sleep(2)
            raise last

        try:
            r = post(SYNC_URL)
        except httpx.TransportError:
            r = None                                 # синхронный адрес обрывает — пробуем асинхронный
        if r is None or r.status_code == 404:
            try:
                r = post(ASYNC_URL)
            except httpx.TransportError as e:
                raise RuntimeError("связь с Яндекс Поиском обрывается (" + str(e)[:100] + ") — обычно это VPN "
                                   "или антивирус, проверяющий защищённые соединения") from None
            if r.status_code >= 400:
                raise RuntimeError(f"Яндекс Поиск: код {r.status_code}: {r.text[:200]}")
            op = r.json().get("id")
            for _ in range(25):
                time.sleep(1)
                o = c.get(OPS_URL + op, headers=headers).json()
                if o.get("done"):
                    if "error" in o:
                        raise RuntimeError(f"Яндекс Поиск: {o['error']}")
                    raw = (o.get("response") or {}).get("rawData", "")
                    return parse_xml(base64.b64decode(raw).decode("utf-8", "replace"))[:n]
            raise RuntimeError("Яндекс Поиск: не дождался ответа")
        if r.status_code >= 400:
            raise RuntimeError(f"Яндекс Поиск: код {r.status_code}: {r.text[:200]}")
        raw = r.json().get("rawData", "")
    return parse_xml(base64.b64decode(raw).decode("utf-8", "replace"))[:n]


# ------------------------------------------------------------------ чтение страниц
class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form", "iframe"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section", "article", "td"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def read(url: str, limit: int = 8000) -> str:
    """Текст страницы (без меню и скриптов), обрезанный до limit символов."""
    r = httpx.get(url, headers=UA, timeout=20, follow_redirects=True)
    r.raise_for_status()
    ctype = r.headers.get("content-type", "")
    if "html" not in ctype and "text" not in ctype:
        raise RuntimeError("это не страница, а файл")
    p = _Text()
    p.feed(r.text)
    text = html.unescape("".join(p.out))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:limit]


def gather(config: dict, queries: list[str], pages: int = 3, per_page: int = 3500) -> str:
    """Для фоновых задач: найти по запросам и прочитать первые страницы — готовый материал для ИИ."""
    seen, parts = set(), []
    for q in queries[:3]:
        try:
            res = search(config, q, n=5)
        except Exception as e:  # noqa: BLE001
            parts.append(f"[поиск «{q}» не удался: {e}]")
            continue
        parts.append(f"=== Поиск: {q}\n" + "\n".join(f"- {r['title']} — {r['url']}\n  {r['snippet']}" for r in res))
        for r in res:
            if len([u for u in seen]) >= pages:
                break
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            try:
                parts.append(f"=== Страница {r['url']}\n{read(r['url'], per_page)}")
            except Exception:  # noqa: BLE001
                continue
    return "\n\n".join(parts)
