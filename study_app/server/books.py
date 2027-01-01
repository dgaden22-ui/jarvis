"""Учебники детей для «Джарвис · Учёба»: PDF → текст по страницам → точный текст задания для репетитора.

data/books/<id>/book.pdf, meta.json, pages.json (список текстов страниц).
Текст берётся из текстового слоя PDF (pypdf из .venv Джарвиса).
Сканы (06.12.2026): страницы без текста Gemini читает сам — по 3 страницы куском PDF: текст, номер страницы как напечатан,
задания с номерами, формулы, описания рисунков, схем, карт и таблиц → pages_ai.json и tasks.json (номер → страница).
Картинка страницы (из скана) — pages/NNNN.jpg, чтобы показать ребёнку. Прочитанные куски — ai/NNNN.json (продолжает после
перезапуска). Стоимость считается отдельно (meta.cost_rub), в дневной лимит детей не входит.
find_task(child, num, page) — «номер 654 на странице 65» без фото.
find_page(child, subject, shot) — по снимку (номер страницы + текст заданий) находит страницу учебника.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "data" / "books"
_LOCK = threading.Lock()


def _meta_path(bid: str) -> Path:
    return ROOT / re.sub(r"[^\w-]", "_", bid) / "meta.json"


def _jload(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _jsave(p: Path, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def list_books(child: str | None = None) -> list:
    out = []
    if ROOT.exists():
        for d in sorted(ROOT.iterdir()):
            m = _jload(d / "meta.json", None)
            if m and (child is None or str(m.get("child")) == str(child)):
                out.append(m)
    return out


def add_book(child: str, subject: str, title: str, pdf: bytes) -> dict:
    if not pdf.startswith(b"%PDF"):
        raise ValueError("это не PDF-файл")
    bid = time.strftime("%Y%m%d%H%M%S")
    d = ROOT / bid
    d.mkdir(parents=True, exist_ok=True)
    (d / "book.pdf").write_bytes(pdf)
    m = {"id": bid, "child": str(child), "subject": subject.strip()[:60], "title": title.strip()[:120] or "Учебник",
         "size": len(pdf), "added": time.time(), "status": "обрабатываю…", "pages": 0, "text_pages": 0}
    _jsave(d / "meta.json", m)
    threading.Thread(target=_process, args=(bid,), daemon=True).start()
    return m


def delete_book(bid: str) -> bool:
    d = ROOT / re.sub(r"[^\w-]", "_", bid)
    if not d.is_dir():
        return False
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    return True


def resume_all():
    """После перезапуска: дочитать учебники, которые не успели (сканы читаются долго)."""
    for m in list_books():
        st = str(m.get("status") or "")
        d = ROOT / m["id"]
        if st.startswith(("обрабатываю", "читаю", "распознаю", "скан без текста", "Google не пускает")):
            threading.Thread(target=_process, args=(m["id"],), daemon=True).start()
        elif not (d / "tasks.json").exists() and (d / "pages.json").exists():
            _build_index(d, _jload(d / "pages.json", []))       # учебники до 06.12 — указатель заданий


def _process(bid: str):
    d = ROOT / bid
    m = _jload(d / "meta.json", {})
    try:
        try:
            from pypdf import PdfReader
        except ImportError:
            m.update(status="нет pypdf — запустите start.bat Джарвиса (он поставит пакет)")
            _jsave(d / "meta.json", m)
            return
        r = PdfReader(str(d / "book.pdf"))
        pages = []
        for i, p in enumerate(r.pages):
            try:
                t = p.extract_text() or ""
            except Exception:  # noqa: BLE001
                t = ""
            pages.append(re.sub(r"[ \t]+", " ", t).strip())
            if i % 20 == 0:
                m.update(status=f"читаю страницы: {i + 1} из {len(r.pages)}", pages=len(r.pages))
                _jsave(d / "meta.json", m)
        _jsave(d / "pages.json", pages)
        with_text = sum(1 for t in pages if len(t) > 40)
        m.update(pages=len(pages), text_pages=with_text)
        scan = [i for i, t in enumerate(pages) if len(t) <= 40]
        if scan:
            m.update(status=f"распознаю сканы: 0 из {len(scan)} стр.", scan_pages=len(scan))
            _jsave(d / "meta.json", m)
            _read_scans(d, m, r, pages, scan)
        _build_index(d, pages)
        m.update(text_pages=sum(1 for t in pages if len(t) > 40), status="готово",
                 tasks=len(_jload(d / "tasks.json", {})))
    except Exception as e:  # noqa: BLE001
        m.update(status=f"ошибка: {type(e).__name__}: {str(e)[:120]}")
    _jsave(d / "meta.json", m)


# ---------------------------------------------------------------- сканы: Gemini читает страницы

CHUNK = 3                                   # страниц за один запрос
GEM_MODEL = "gemini-2.5-flash"
GEM_IN, GEM_OUT = 0.30, 2.50                # $ за 1 млн токенов (примерно; для оценки в meta.cost_rub)
SCAN_PROMPT = """Это страницы {a}–{b} (по порядку в файле) школьного учебника «{title}» ({subject}).
Прочитай каждую страницу полностью и точно. Для каждой страницы верни:
- "printed": номер страницы, как он напечатан на ней ("" если не видно);
- "topic": заголовок параграфа или темы на странице ("" если нет);
- "text": весь текст страницы в порядке чтения, дословно, с номерами заданий; формулы и дроби пиши понятно текстом
  (3/4, x², √16, 5·(7+2)); переносы слов склей;
- "tasks": все задания на странице: {{"num": номер как напечатан ("654", "упр. 3", "Задание 5", "?"), "text": полный текст задания
  со всеми пунктами а), б)…}};
- "figures": рисунки, схемы, карты, таблицы, графики: {{"kind": "рисунок"|"схема"|"карта"|"таблица"|"график"|"фото",
  "desc": подробное описание — что изображено, все подписи, числа, обозначения, стрелки; таблицу перепиши построчно}}.
Ничего не придумывай: чего нет на странице — не пиши.
JSON: {{"pages":[{{"printed":"","topic":"","text":"","tasks":[],"figures":[]}}]}} — ровно {n} страниц(ы), по порядку."""


def _client():
    import sys
    import tutor
    if str(tutor.JARVIS) not in sys.path:
        sys.path.insert(0, str(tutor.JARVIS))
    import google_net  # noqa: WPS433  (прокси Gemini Джарвиса: немецкий сервер)
    return google_net.client()


def _page_image(page, out: Path):
    """Картинка скана страницы (самая большая в PDF-странице) → JPEG до 1400 px."""
    try:
        imgs = list(page.images)
        if not imgs:
            return
        best = max(imgs, key=lambda im: len(im.data))
        from io import BytesIO
        from PIL import Image
        im = Image.open(BytesIO(best.data))
        im = im.convert("L" if im.mode in ("1", "L") else "RGB")
        if im.width > 1400:
            im = im.resize((1400, round(im.height * 1400 / im.width)))
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, "JPEG", quality=72, optimize=True)
    except Exception:  # noqa: BLE001
        pass


def _read_scans(d: Path, m: dict, reader, pages: list, scan: list):
    from io import BytesIO
    from google.genai import types
    from pypdf import PdfWriter
    import tutor
    try:
        cfg = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        cfg = {}
    rate = float(cfg.get("usd_rub", 95))
    ai = _jload(d / "pages_ai.json", {})
    cl = None
    done = sum(1 for i in scan if str(i) in ai)
    groups = [scan[k:k + CHUNK] for k in range(0, len(scan), CHUNK)]
    for g in groups:
        if all(str(i) in ai for i in g):
            continue
        for i in g:
            _page_image(reader.pages[i], d / "pages" / f"{i + 1:04d}.jpg")
        w = PdfWriter()
        for i in g:
            w.add_page(reader.pages[i])
        buf = BytesIO()
        w.write(buf)
        prompt = SCAN_PROMPT.format(a=g[0] + 1, b=g[-1] + 1, title=m.get("title", ""), subject=m.get("subject", ""), n=len(g))
        got = None
        for attempt in range(3):
            try:
                cl = cl or _client()
                r = cl.models.generate_content(
                    model=GEM_MODEL,
                    contents=[types.Part.from_bytes(data=buf.getvalue(), mime_type="application/pdf"), prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.1,
                                                       max_output_tokens=30000))
                um = getattr(r, "usage_metadata", None)
                if um:
                    usd = ((um.prompt_token_count or 0) * GEM_IN + (um.candidates_token_count or 0) * GEM_OUT) / 1e6
                    m["cost_rub"] = round(float(m.get("cost_rub") or 0) + usd * rate, 2)
                got = (tutor._json(r.text or "") or {}).get("pages") or []
                if got:
                    break
            except Exception as e:  # noqa: BLE001
                m["last_error"] = f"{type(e).__name__}: {str(e)[:160]}"
                if "location" in str(e).lower():
                    m.update(status="Google не пускает — проверьте «Подключить Gemini через Германию.bat»")
                    _jsave(d / "meta.json", m)
                    return
                time.sleep(5 + attempt * 10)
        for k, i in enumerate(g):
            p = got[k] if got and k < len(got) and isinstance(got[k], dict) else {"text": "", "tasks": [], "figures": []}
            ai[str(i)] = {"printed": str(p.get("printed") or "")[:10], "topic": str(p.get("topic") or "")[:200],
                          "text": str(p.get("text") or "")[:12000],
                          "tasks": [t for t in (p.get("tasks") or []) if isinstance(t, dict)][:60],
                          "figures": [f for f in (p.get("figures") or []) if isinstance(f, dict)][:20],
                          "img": (d / "pages" / f"{i + 1:04d}.jpg").exists()}
            figs = "\n".join(f"[{f.get('kind', 'рисунок')}: {f.get('desc', '')}]" for f in ai[str(i)]["figures"])
            pages[i] = (ai[str(i)]["text"] + ("\n" + figs if figs else "")).strip()
        done += len(g)
        _jsave(d / "pages_ai.json", ai)
        _jsave(d / "pages.json", pages)
        m.update(status=f"распознаю сканы: {done} из {len(scan)} стр.", text_pages=sum(1 for t in pages if len(t) > 40))
        _jsave(d / "meta.json", m)


# ---------------------------------------------------------------- указатель заданий: номер → страница

_TASK_RE = re.compile(r"(?m)^\s*(?:№\s*)?(\d{1,4})[.)]\s+\S")
_PNO_RE = re.compile(r"^\s*(\d{1,3})\s*$")


def _norm_num(n: str) -> str:
    n = str(n or "").lower().replace("№", " ").replace("упражнение", "упр").replace("задание", "")
    dig = re.findall(r"\d+", n)
    return dig[0] if dig else n.strip(" .")


def _build_index(d: Path, pages: list):
    ai = _jload(d / "pages_ai.json", {})
    idx: dict = {}
    printed: dict = {}
    for i, txt in enumerate(pages):
        a = ai.get(str(i)) or {}
        pno = a.get("printed") or ""
        if not pno:                                   # номер страницы в тексте — первая или последняя строка-число
            lines = [ln for ln in (txt or "").splitlines() if ln.strip()]
            for ln in lines[:2] + lines[-2:]:
                mm = _PNO_RE.match(ln)
                if mm:
                    pno = mm.group(1)
                    break
        if pno:
            printed.setdefault(pno, i + 1)
        tasks = a.get("tasks") or [{"num": mm.group(1), "text": ""} for mm in _TASK_RE.finditer(txt or "")]
        for t in tasks:
            k = _norm_num(t.get("num"))
            if k:
                idx.setdefault(k, []).append({"page_index": i + 1, "printed": pno, "text": str(t.get("text") or "")[:2500]})
    _jsave(d / "tasks.json", idx)
    _jsave(d / "printed.json", printed)


def _page_of(d: Path, page: str) -> int:
    """Номер страницы как напечатан → номер в файле (1…), 0 — не знаем."""
    page = _norm_num(page)
    if not page:
        return 0
    return int(_jload(d / "printed.json", {}).get(page) or 0)


def find_task(child: str, num: str = "", page: str = "", subject: str = "") -> dict | None:
    """«Номер 654 на странице 65» → задание и его страница. Без номера — сама страница."""
    want, best = _norm_num(num), None
    for m in list_books(child):
        if not _subject_match(m.get("subject", ""), subject):
            continue
        d = ROOT / m["id"]
        pages = _jload(d / "pages.json", [])
        ai = _jload(d / "pages_ai.json", {})
        pi = _page_of(d, page) if page else 0
        cands = []
        if want:
            for c in _jload(d / "tasks.json", {}).get(want, []):
                score = 2 if pi and c["page_index"] == pi else 1 if not pi else 0
                if pi and abs(c["page_index"] - pi) <= 1:
                    score = max(score, 1.5)
                cands.append((score, c))
        elif pi:
            cands.append((2, {"page_index": pi, "printed": page, "text": ""}))
        for score, c in cands:
            if score and (best is None or score > best[0]):
                best = (score, m, c, pages, ai)
    if not best:
        return None
    _, m, c, pages, ai = best
    i = c["page_index"] - 1
    a = ai.get(str(i)) or {}
    return {"book": m["id"], "title": m.get("title"), "subject": m.get("subject"), "page_index": i + 1,
            "printed": c.get("printed") or a.get("printed") or "", "task": c.get("text") or "",
            "page_text": (pages[i] if 0 <= i < len(pages) else "")[:5000], "topic": a.get("topic", ""),
            "figures": a.get("figures") or [], "img": bool(a.get("img"))}


def page_image(bid: str, n: int) -> Path | None:
    p = ROOT / re.sub(r"[^\w-]", "_", bid) / "pages" / f"{int(n):04d}.jpg"
    return p if p.is_file() else None


# ---------------------------------------------------------------- поиск страницы по снимку

def _words(t: str) -> set:
    return {w for w in re.findall(r"[a-zа-яё0-9]+", t.lower().replace("ё", "е")) if len(w) >= 3 or w.isdigit()}


_SUBJ = {"математика": ("матем",), "русский язык": ("русск",), "литературное чтение": ("чтени", "литер"),
         "окружающий мир": ("окруж",), "английский язык": ("англ",)}


def _subject_match(a: str, b: str) -> bool:
    a, b = (a or "").lower(), (b or "").lower()
    if not a or not b:
        return True
    if a[:5] in b or b[:5] in a:
        return True
    return any(any(k in a for k in v) and any(k in b for k in v) for v in _SUBJ.values())


def find_page(child: str, shot: dict) -> dict | None:
    """Лучшая страница учебника ребёнка под снимок: {book, title, page, text, score} или None."""
    want = " ".join((t.get("num", "") + " " + t.get("text", "")) for t in shot.get("tasks") or [])
    words = _words(want)
    pno = str(shot.get("page") or "").strip()
    if len(words) < 3 and not pno:
        return None
    best = None
    for m in list_books(child):
        if m.get("text_pages", 0) == 0 or not _subject_match(m.get("subject", ""), shot.get("subject", "")):
            continue
        pages = _jload(ROOT / m["id"] / "pages.json", [])
        for i, txt in enumerate(pages):
            if not txt:
                continue
            pw = _words(txt)
            score = len(words & pw) / (len(words) or 1)
            if pno:
                lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                edge = lines[:2] + lines[-2:]
                if any(ln == pno or ln.startswith(pno + " ") or ln.endswith(" " + pno) for ln in edge):
                    score += 0.35
            if best is None or score > best["score"]:
                best = {"book": m["id"], "title": m.get("title"), "page_index": i + 1, "text": txt, "score": round(score, 3)}
    if best and best["score"] >= 0.3:
        best["text"] = best["text"][:3500]
        return best
    return None
