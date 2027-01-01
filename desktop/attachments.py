"""Вложения: файлы из окна Джарвиса (скрепка, перетаскивание, Ctrl+V) и из приложения на телефоне.

Файлы сохраняются в data/uploads/<дата>/. Для мозга готовятся так:
  • фото и картинки (jpg, png, webp, gif) — Claude смотрит их сам;
  • PDF — Claude читает сам (текст, таблицы, сканы);
  • Word, Excel, PowerPoint, txt/csv/json/md — Джарвис достаёт текст (так их понимают и резервные ИИ);
  • остальное (архивы, видео…) — сохраняется, мозг получает путь и может поручить файл агенту.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import re
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UPLOADS = ROOT / "data" / "uploads"
MAX_BYTES = 30 * 1024 * 1024
IMG = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}
TEXT = {".txt", ".csv", ".tsv", ".md", ".json", ".log", ".xml", ".html", ".htm", ".ini", ".cfg", ".yaml", ".yml",
        ".py", ".js", ".sql", ".bat", ".ps1"}
MAX_TEXT = 60_000          # символов текста одного файла для мозга
MAX_IMG = 3_700_000        # байт: больше — уменьшаем (у Claude предел 5 МБ на картинку в base64)


def _safe(name: str) -> str:
    name = Path(str(name or "файл").replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "файл"
    return name[:120]


def _target(name: str) -> Path:
    d = UPLOADS / dt.date.today().isoformat()
    d.mkdir(parents=True, exist_ok=True)
    p = d / _safe(name)
    stem, suf, i = p.stem, p.suffix, 2
    while p.exists():
        p = d / f"{stem} ({i}){suf}"
        i += 1
    return p


def token(p: Path) -> str:
    return p.resolve().relative_to(UPLOADS.resolve()).as_posix()


def resolve(tok: str) -> Path | None:
    """Токен от окна/телефона → файл; только внутри data/uploads."""
    try:
        p = (UPLOADS / str(tok)).resolve()
        p.relative_to(UPLOADS.resolve())
    except (ValueError, OSError):
        return None
    return p if p.is_file() else None


def kind(p: Path) -> str:
    s = p.suffix.lower()
    if s in IMG:
        return "image"
    if s == ".pdf":
        return "pdf"
    if s in (".docx", ".xlsx", ".pptx") or s in TEXT:
        return "text"
    return "file"


def info(p: Path) -> dict:
    return {"id": token(p), "name": p.name, "size": p.stat().st_size, "kind": kind(p)}


def save(name: str, data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError(f"файл больше {MAX_BYTES // 1024 // 1024} МБ")
    p = _target(name)
    p.write_bytes(data)
    return info(p)


# ---------- приём по частям (телефон: посредник пропускает небольшие сообщения)
_parts: dict[str, dict] = {}
_plock = threading.Lock()


def put_chunk(uid: str, name: str, seq: int, total: int, b64: str) -> dict:
    """Кусок файла. Когда пришли все — собираем и возвращаем info, иначе {"got": n}."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", uid or ""):
        raise ValueError("плохой id загрузки")
    if not (0 <= seq < total <= 2000):
        raise ValueError("плохой номер куска")
    data = base64.b64decode(b64)
    with _plock:
        now = time.time()
        for k in [k for k, v in _parts.items() if now - v["ts"] > 1800]:
            _parts.pop(k, None)                           # брошенные загрузки
        st = _parts.setdefault(uid, {"name": name, "total": total, "chunks": {}, "ts": now, "size": 0})
        st["ts"] = now
        if seq not in st["chunks"]:
            st["size"] += len(data)
        st["chunks"][seq] = data
        if st["size"] > MAX_BYTES:
            _parts.pop(uid, None)
            raise ValueError(f"файл больше {MAX_BYTES // 1024 // 1024} МБ")
        if len(st["chunks"]) < st["total"]:
            return {"got": len(st["chunks"])}
        _parts.pop(uid, None)
    return save(st["name"], b"".join(st["chunks"][i] for i in range(st["total"])))


# ---------- извлечение текста
def _xml_text(xml: str, para: str) -> str:
    xml = re.sub(rf"</{para}>", "\n", xml)
    xml = re.sub(r"<w:tab/>|<a:tab/>", "\t", xml)
    txt = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(txt)


def _docx(p: Path) -> str:
    with zipfile.ZipFile(p) as z:
        return _xml_text(z.read("word/document.xml").decode("utf-8", "replace"), "w:p")


def _pptx(p: Path) -> str:
    out = []
    with zipfile.ZipFile(p) as z:
        slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                        key=lambda n: int(re.search(r"\d+", n.split("/")[-1]).group()))
        for i, n in enumerate(slides, 1):
            out.append(f"--- Слайд {i} ---\n" + _xml_text(z.read(n).decode("utf-8", "replace"), "a:p").strip())
    return "\n".join(out)


def _xlsx(p: Path, max_rows: int = 300) -> str:
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            for si in re.findall(r"<si>(.*?)</si>", xml, re.S):
                shared.append(_xml_text("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)), "x"))
        wb = z.read("xl/workbook.xml").decode("utf-8", "replace") if "xl/workbook.xml" in names else ""
        titles = re.findall(r'<sheet [^>]*name="([^"]+)"', wb)
        sheets = sorted((n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml", n).group(1)))
        out = []
        for i, n in enumerate(sheets):
            xml = z.read(n).decode("utf-8", "replace")
            out.append(f"--- Лист «{titles[i] if i < len(titles) else i + 1}» ---")
            for r_i, row in enumerate(re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S)):
                if r_i >= max_rows:
                    out.append("… (дальше строки не показаны)")
                    break
                cells = []
                for attrs, body in re.findall(r"<c([^>]*)>(.*?)</c>", row, re.S):
                    v = re.search(r"<v>(.*?)</v>", body, re.S)
                    t = re.search(r'\bt="(\w+)"', attrs)
                    if t and t.group(1) == "s" and v:
                        val = shared[int(v.group(1))] if int(v.group(1)) < len(shared) else ""
                    elif t and t.group(1) == "inlineStr":
                        val = _xml_text("".join(re.findall(r"<t[^>]*>(.*?)</t>", body, re.S)), "x")
                    else:
                        val = v.group(1) if v else ""
                    cells.append(val.strip())
                if any(cells):
                    out.append("\t".join(cells))
        return "\n".join(out)


def _plain(p: Path) -> str:
    raw = p.read_bytes()[: MAX_TEXT * 4]
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def extract_text(p: Path) -> str:
    s = p.suffix.lower()
    try:
        if s == ".docx":
            t = _docx(p)
        elif s == ".xlsx":
            t = _xlsx(p)
        elif s == ".pptx":
            t = _pptx(p)
        else:
            t = _plain(p)
    except Exception as e:  # noqa: BLE001
        return f"(не удалось прочитать: {e})"
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:MAX_TEXT] + ("\n… (файл длиннее — показано начало)" if len(t) > MAX_TEXT else "")


def _image_bytes(p: Path) -> tuple[bytes, str]:
    data, mime = p.read_bytes(), IMG[p.suffix.lower()]
    if len(data) <= MAX_IMG:
        return data, mime
    try:                                                      # большое фото — уменьшаем
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im = im.convert("RGB")
        im.thumbnail((2200, 2200))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001
        raise ValueError("фото слишком большое (больше 3,7 МБ) — уменьшите его или пришлите с телефона")


def prepare(paths: list[Path]) -> tuple[str, list[dict], list[str]]:
    """→ (текст для мозга, блоки картинок/PDF для Claude, предупреждения)."""
    lines, blocks, warn = [], [], []
    for i, p in enumerate(paths, 1):
        k = kind(p)
        size = p.stat().st_size
        human = f"{size / 1024 / 1024:.1f} МБ" if size > 1024 * 1024 else f"{max(1, size // 1024)} КБ"
        lines.append(f"{i}) «{p.name}» ({human}) — {p}")
        if k == "image":
            try:
                data, mime = _image_bytes(p)
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                            "data": base64.b64encode(data).decode()}})
                lines.append("   (картинка приложена — посмотри её)")
            except ValueError as e:
                warn.append(f"{p.name}: {e}")
        elif k == "pdf":
            if size <= 30 * 1024 * 1024:
                blocks.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                               "data": base64.b64encode(p.read_bytes()).decode()},
                               "title": p.name})
                lines.append("   (PDF приложен — прочитай его)")
        elif k == "text":
            lines.append(f"   Содержимое:\n<<<\n{extract_text(p)}\n>>>")
        elif p.suffix.lower() in (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp"):
            lines.append(f"   (видео — сам его не видишь; чтобы посмотреть, поставь [[gemini: look | вопрос | {p.name}]])")
        else:
            lines.append("   (этот тип я не читаю сам — при необходимости поручи файл агенту по указанному пути)")
    text = ("\n\n[Пользователь приложил файлы — они сохранены на этом компьютере]\n" + "\n".join(lines)
            if lines else "")
    return text, blocks, warn


# ---------- для резервных ИИ (DeepSeek, YandexGPT): они не видят фото и PDF — даём им текст
# PDF с текстовым слоем — читаем сами (pypdf, ставится сам при первой надобности).
# Фото и сканы — распознаёт Yandex Vision OCR тем же ключом, что у YandexGPT (роль ai.vision.user).
# Результат запоминаем рядом с файлом (<файл>.ocr.txt), чтобы не платить за распознавание дважды.
OCR_URL = "https://ocr.api.cloud.yandex.net/ocr/v1/recognizeText"
OCR_ASYNC = "https://ocr.api.cloud.yandex.net/ocr/v1/recognizeTextAsync"
OCR_GET = "https://ocr.api.cloud.yandex.net/ocr/v1/getRecognition"
OP_URL = "https://operation.api.cloud.yandex.net/operations/"
_pypdf_tried = False


def _pypdf():
    global _pypdf_tried
    try:
        import pypdf
        return pypdf
    except ImportError:
        if _pypdf_tried:
            return None
        _pypdf_tried = True
        import subprocess
        import sys
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":
            exe = exe.with_name("python.exe")
        subprocess.run([str(exe), "-m", "pip", "install", "-q", "--disable-pip-version-check", "pypdf"],
                       capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            import importlib
            importlib.invalidate_caches()
            import pypdf
            return pypdf
        except ImportError:
            return None


def _pdf_text(p: Path) -> tuple[str, int]:
    """(текст, число страниц); пустой текст — это скан."""
    mod = _pypdf()
    if not mod:
        return "", 0
    try:
        r = mod.PdfReader(str(p))
        pages = [(pg.extract_text() or "").strip() for pg in r.pages[:200]]
    except Exception:  # noqa: BLE001
        return "", 0
    text = "\n\n".join(f"--- Страница {i} ---\n{t}" for i, t in enumerate(pages, 1) if t)
    if sum(len(t) for t in pages) < 60 * max(1, len(pages)) * 0.5:
        return "", len(pages)                                # почти нет текста — скан
    return text, len(pages)


def _yandex(config: dict):
    try:
        import backup_ai
        s = backup_ai.settings(config, "yandexgpt")
        if s and s.get("key"):
            return s, backup_ai._folder(s)
    except Exception:  # noqa: BLE001
        pass
    return None, ""


def _ocr_full(js: dict) -> str:
    r = js.get("result") or js
    return ((r.get("textAnnotation") or {}).get("fullText") or "").strip()


def _ocr(p: Path, mime: str, config: dict, pages: int = 1) -> str:
    import json as _json
    import httpx
    s, folder = _yandex(config)
    if not s:
        raise RuntimeError("распознавание фото и сканов работает через Яндекс — он не подключён")
    data = p.read_bytes()
    if mime in ("JPEG", "PNG") and len(data) > 9_500_000:
        data, mime = _image_bytes(p)[0], "JPEG"
    headers = {"Authorization": f"Api-Key {s['key']}", "Content-Type": "application/json"}
    if folder:
        headers["x-folder-id"] = folder
    body = {"mimeType": mime, "languageCodes": ["ru", "en"], "model": "page",
            "content": base64.b64encode(data).decode()}
    with httpx.Client(trust_env=False, timeout=90) as c:
        if pages <= 1:
            r = c.post(OCR_URL, headers=headers, json=body)
            if r.status_code in (401, 403):
                raise RuntimeError("у ключа Яндекса нет доступа к распознаванию — нужна роль ai.vision.user")
            r.raise_for_status()
            return _ocr_full(r.json())
        r = c.post(OCR_ASYNC, headers=headers, json=body)          # многостраничный скан
        if r.status_code in (401, 403):
            raise RuntimeError("у ключа Яндекса нет доступа к распознаванию — нужна роль ai.vision.user")
        r.raise_for_status()
        op = r.json().get("id")
        t0 = time.time()
        while time.time() - t0 < 120:
            time.sleep(2)
            o = c.get(OP_URL + op, headers=headers).json()
            if o.get("done"):
                break
        g = c.get(OCR_GET, headers=headers, params={"operationId": op})
        g.raise_for_status()
        out = []
        for i, line in enumerate(x for x in g.text.splitlines() if x.strip()):
            try:
                out.append(f"--- Страница {i + 1} ---\n" + _ocr_full(_json.loads(line)))
            except ValueError:
                continue
        return "\n\n".join(out)


def backup_text(paths: list[Path], config: dict) -> str:
    """Текст фото и PDF для резервного ИИ (вызывается, только когда Claude не отвечает)."""
    out = []
    for p in paths:
        k = kind(p)
        if k not in ("image", "pdf"):
            continue
        cache = p.with_name(p.name + ".ocr.txt")
        try:
            if cache.exists():
                text = cache.read_text(encoding="utf-8")
            elif k == "pdf":
                text, n = _pdf_text(p)
                if not text:
                    text = _ocr(p, "PDF", config, pages=n or 1)
            else:
                if p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                    raise RuntimeError("этот формат картинки Яндекс не распознаёт — нужен JPG или PNG")
                text = _ocr(p, "PNG" if p.suffix.lower() == ".png" else "JPEG", config)
            text = text.strip() or "(текста не найдено — на фото, похоже, нет надписей)"
            if not cache.exists():
                cache.write_text(text, encoding="utf-8")
            if len(text) > MAX_TEXT:
                text = text[:MAX_TEXT] + "\n… (дальше не показано)"
            out.append(f"«{p.name}» — распознанный текст:\n<<<\n{text}\n>>>")
        except Exception as e:  # noqa: BLE001
            out.append(f"«{p.name}»: не удалось прочитать ({e}). Скажи об этом пользователю.")
    if not out:
        return ""
    return ("\n\n[Ты не видишь картинки и PDF напрямую — ниже их текст, распознанный автоматически. "
            "Если вопрос о том, что изображено (не о тексте), честно скажи, что фото без текста сейчас "
            "может посмотреть только Claude.]\n" + "\n\n".join(out))
