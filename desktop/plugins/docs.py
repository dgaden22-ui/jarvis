"""Создание и чтение документов: PDF-отчёты, таблицы Excel, Markdown/TXT; чтение TXT, логов, CSV, Word.

Готовые файлы складываются в «Документы/Джарвис» и сразу открываются.
PDF печатается встроенным браузером (Chrome/Edge) — без дополнительных программ, с русскими буквами.
"""
from __future__ import annotations

import csv
import html
import io
import os
import re
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

NAME = "docs"
DESCRIPTION = (
    "создать или прочитать документ. Аргумент через «|»: "
    "pdf | Название | текст в markdown (заголовки #, списки -, **жирный**, таблицы |a|b|) — PDF-отчёт; "
    "excel | Название | таблица: первая строка — заголовки, столбцы через ; строки с новой строки — файл Excel; "
    "md | Название | текст — Markdown-файл; txt | Название | текст — обычный текстовый файл; "
    "read | имя или путь файла — прочитать TXT/LOG/MD/CSV/JSON/DOCX/PDF/XLSX (содержимое придёт следующим сообщением, "
    "кратко перескажи или ответь по нему). Файлы сохраняются в «Документы/Джарвис» и открываются. "
    "Содержимое документа пиши целиком в теге, а вслух скажи только, что сделал."
)
EXAMPLE = "[[docs: pdf | Отчёт за неделю | # Итоги\n- задач закрыто: 12]]"

OUT = Path.home() / "Documents" / "Джарвис"
READABLE = {".txt", ".log", ".md", ".csv", ".json", ".ini", ".cfg", ".xml", ".html", ".htm", ".docx", ".py",
            ".pdf", ".xlsx"}
MAX_READ = 15000


def _safe_name(title: str, ext: str) -> Path:
    name = re.sub(r'[\\/:*?"<>|\n\r\t]+', " ", title).strip()[:80] or "Документ"
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{name}{ext}"
    if p.exists():
        p = OUT / f"{name} {datetime.now():%Y-%m-%d %H-%M}{ext}"
    return p


def _open(p: Path):
    try:
        os.startfile(str(p))   # noqa: S606 — открыть файл программой Windows по умолчанию
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ markdown → HTML (для PDF)
def _inline(t: str) -> str:
    t = html.escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    return t


def md_to_html(md: str) -> str:
    out, lst, table = [], None, []

    def close_list():
        nonlocal lst
        if lst:
            out.append(f"</{lst}>")
            lst = None

    def flush_table():
        nonlocal table
        if not table:
            return
        rows = [r for r in table if not re.fullmatch(r"\|?\s*:?-{2,}.*", r.strip())]
        cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
        if cells:
            out.append("<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells[0]) + "</tr></thead><tbody>")
            for r in cells[1:]:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
            out.append("</tbody></table>")
        table = []

    for line in md.replace("\r", "").split("\n"):
        s = line.rstrip()
        if s.strip().startswith("|"):
            close_list()
            table.append(s)
            continue
        flush_table()
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            close_list()
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2))}</h{n}>")
        elif re.match(r"^\s*[-*•]\s+", s):
            if lst != "ul":
                close_list()
                out.append("<ul>")
                lst = "ul"
            item = re.sub(r"^\s*[-*•]\s+", "", s)
            out.append(f"<li>{_inline(item)}</li>")
        elif re.match(r"^\s*\d+[.)]\s+", s):
            if lst != "ol":
                close_list()
                out.append("<ol>")
                lst = "ol"
            item = re.sub(r"^\s*\d+[.)]\s+", "", s)
            out.append(f"<li>{_inline(item)}</li>")
        elif not s.strip():
            close_list()
        else:
            close_list()
            out.append(f"<p>{_inline(s)}</p>")
    close_list()
    flush_table()
    return "\n".join(out)


PDF_CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 11pt; color: #1a2330; line-height: 1.45; }
h1 { font-size: 20pt; color: #0b3d63; border-bottom: 2px solid #46a6d8; padding-bottom: 4px; margin: 0 0 12px; }
h2 { font-size: 14pt; color: #0b3d63; margin: 18px 0 6px; } h3 { font-size: 12pt; margin: 14px 0 4px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px; font-size: 10pt; }
th { background: #e6f2fa; text-align: left; } th, td { border: 1px solid #b9cfdd; padding: 5px 7px; vertical-align: top; }
ul, ol { margin: 4px 0 8px 20px; padding: 0; } li { margin: 2px 0; }
code { background: #f1f4f7; padding: 0 3px; border-radius: 3px; }
.meta { color: #6b7d8c; font-size: 9pt; margin-bottom: 14px; }
"""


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


def make_pdf(title: str, md: str) -> Path:
    body = md_to_html(md)
    if not re.match(r"\s*<h1>", body):
        body = f"<h1>{html.escape(title)}</h1>" + body
    doc = (f"<!doctype html><html lang='ru'><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
           f"<style>{PDF_CSS}</style></head><body>{body}"
           f"<div class='meta'>Подготовлено Джарвисом · {datetime.now():%d.%m.%Y %H:%M}</div></body></html>")
    out = _safe_name(title, ".pdf")
    browser = _browser()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "doc.html"
        src.write_text(doc, encoding="utf-8")
        if not browser:
            fallback = out.with_suffix(".html")
            fallback.write_text(doc, encoding="utf-8")
            return fallback
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={Path(tmp) / 'profile'}", f"--print-to-pdf={out}", src.as_uri()],
                       timeout=90, creationflags=flags, capture_output=True)
    if not out.exists():
        raise RuntimeError("браузер не создал PDF")
    return out


# ------------------------------------------------------------------ таблицы
def _rows(data: str) -> list[list[str]]:
    lines = [ln for ln in data.replace("\r", "").split("\n") if ln.strip()]
    if lines and all(ln.strip().startswith("|") for ln in lines):        # прислали markdown-таблицу
        lines = [ln for ln in lines if not re.fullmatch(r"\|?\s*:?-{2,}.*", ln.strip())]
        return [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    delim = ";" if any(";" in ln for ln in lines) else ("\t" if any("\t" in ln for ln in lines) else ",")
    return [row for row in csv.reader(lines, delimiter=delim)]


def _num(v: str):
    t = v.strip().replace("\u00a0", "").replace(" ", "")
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    if re.fullmatch(r"-?\d+[.,]\d+", t):
        return float(t.replace(",", "."))
    return v.strip()


def make_excel(title: str, data: str) -> Path:
    rows = _rows(data)
    if not rows:
        raise ValueError("пустая таблица")
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        out = _safe_name(title, ".csv")
        with out.open("w", encoding="utf-8-sig", newline="") as f:      # utf-8-sig — Excel откроет с русскими буквами
            csv.writer(f, delimiter=";").writerows(rows)
        return out
    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\]", " ", title)[:31] or "Лист1"
    for r in rows:
        ws.append([_num(c) for c in r])
    head = Font(bold=True, color="0B3D63")
    fill = PatternFill("solid", fgColor="E6F2FA")
    for c in ws[1]:
        c.font, c.fill = head, fill
        c.alignment = Alignment(vertical="top", wrap_text=True)
    for i, col in enumerate(ws.columns, 1):
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[get_column_letter(i)].width = min(60, max(10, width + 2))
    ws.freeze_panes = "A2"
    out = _safe_name(title, ".xlsx")
    wb.save(out)
    return out


# ------------------------------------------------------------------ чтение
def _find(name: str) -> Path | None:
    p = Path(name.strip().strip('"'))
    if p.is_absolute() and p.exists():
        return p
    home = Path.home()
    roots = [OUT, home / "Desktop", home / "Documents", home / "Downloads"] + list(home.glob("OneDrive*"))
    words = [w for w in re.findall(r"\w+", name.lower()) if w not in ("файл", "txt", "log", "md", "csv")]
    best, best_score = None, 0
    for root in roots:
        if not root.exists():
            continue
        for f in root.rglob("*"):
            if f.suffix.lower() not in READABLE or not f.is_file() or len(f.parts) - len(root.parts) > 4:
                continue
            n = f.name.lower()
            score = sum(1 for w in words if w in n)
            if score > best_score or (score == best_score and best and f.stat().st_mtime > best.stat().st_mtime):
                best, best_score = f, score
    return best if best_score else None


def read_text(p: Path) -> str:
    if p.suffix.lower() == ".pdf":
        from pypdf import PdfReader
        out = []
        for page in PdfReader(str(p)).pages[:40]:
            out.append(page.extract_text() or "")
            if sum(map(len, out)) > MAX_READ:
                break
        return "\n".join(out)
    if p.suffix.lower() == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets[:5]:
            out.append(f"[Лист {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    out.append("\t".join("" if v is None else str(v) for v in row))
                if sum(map(len, out)) > MAX_READ:
                    break
        return "\n".join(out)
    if p.suffix.lower() == ".docx":
        with zipfile.ZipFile(p) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        return html.unescape(re.sub(r"<[^>]+>", "", xml))
    raw = p.read_bytes()[: MAX_READ * 4]
    for enc in ("utf-8-sig", "cp1251", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


# ------------------------------------------------------------------ команды
def run(arg: str, ctx: dict):
    parts = arg.split("|", 2)
    cmd = parts[0].strip().lower()
    title = parts[1].strip() if len(parts) > 1 else ""
    body = parts[2].strip() if len(parts) > 2 else ""
    try:
        if cmd == "read":
            target = "|".join(parts[1:]).strip()
            p = _find(target)
            if not p:
                return f"Не нашёл файл «{target}» на Рабочем столе, в Документах и Загрузках."
            text = read_text(p)
            cut = len(text) > MAX_READ
            return {"followup": f"Файл «{p.name}» ({p.parent}):\n" + text[:MAX_READ] +
                    ("\n…(файл длиннее, показано начало)" if cut else "")}
        if cmd in ("pdf", "excel", "xlsx", "csv", "md", "txt") and not title:
            return "Не понял, как назвать документ."
        if cmd == "pdf":
            out = make_pdf(title, body or title)
        elif cmd in ("excel", "xlsx", "csv"):
            out = make_excel(title, body)
        elif cmd in ("md", "txt"):
            out = _safe_name(title, "." + cmd)
            out.write_text(body + "\n", encoding="utf-8")
        else:
            return "Не понял, какой документ сделать."
        _open(out)
        kind = {".pdf": "PDF", ".xlsx": "таблицу Excel", ".csv": "таблицу", ".md": "файл", ".txt": "файл",
                ".html": "страницу (браузер для PDF не найден)"}.get(out.suffix, "файл")
        return f"Готово: {kind} «{out.stem}» в папке Документы, Джарвис."
    except subprocess.TimeoutExpired:
        return "Браузер слишком долго создавал PDF. Попробуйте ещё раз."
    except Exception as e:  # noqa: BLE001
        print(f"[документы] {type(e).__name__}: {e}")
        return "Не получилось сделать документ."
