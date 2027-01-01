"""Поиск страницы в кадре: находит светлый лист (тетрадь/учебник) на столе, вырезает и выпрямляет его.

Только Pillow и чистый Python (без numpy/OpenCV). find(jpeg) → (jpeg_страницы, сведения) или (None, причина).
Как ищем: уменьшенный кадр → «бумага» = светлое и малонасыщенное (кожа руки и цветной стол отсеиваются) →
закрываем дырки (картинки и текст на странице) → самая большая область → 4 угла → перспективное выпрямление.
Если уверенности нет (лист слишком мал, весь кадр — бумага, форма не четырёхугольник) — кадр не трогаем.
"""
from __future__ import annotations

import io
import math
from collections import deque

from PIL import Image, ImageFilter, ImageOps

SMALL = 360


def _otsu(hist: list) -> int:
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    wb = sb = 0
    best, thr = -1.0, 128
    for t in range(256):
        wb += hist[t]
        if wb == 0:
            continue
        wf = total - wb
        if wf == 0:
            break
        sb += t * hist[t]
        mb, mf = sb / wb, (sum_all - sb) / wf
        v = wb * wf * (mb - mf) ** 2
        if v > best:
            best, thr = v, t
    return thr


def _paper_mask(small: Image.Image) -> Image.Image:
    hsv = small.convert("HSV")
    _, s, v = hsv.split()
    thr = max(110, _otsu(v.histogram()))
    vm = v.point(lambda p: 255 if p >= thr else 0)
    sm = s.point(lambda p: 255 if p <= 95 else 0)         # бумага почти серая; кожа и цветной стол — насыщеннее
    m = Image.composite(vm, Image.new("L", small.size, 0), sm)
    m = m.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))       # закрыть дырки (текст, картинки)
    m = m.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))       # убрать мелкий мусор
    return m


def _largest(mask: Image.Image):
    w, h = mask.size
    px = mask.tobytes()
    seen = bytearray(w * h)
    best = []
    for start in range(w * h):
        if px[start] < 128 or seen[start]:
            continue
        comp = []
        q = deque([start])
        seen[start] = 1
        while q:
            i = q.popleft()
            comp.append(i)
            x, y = i % w, i // w
            for j in ((i - 1) if x > 0 else -1, (i + 1) if x < w - 1 else -1, (i - w) if y > 0 else -1, (i + w) if y < h - 1 else -1):
                if j >= 0 and not seen[j] and px[j] >= 128:
                    seen[j] = 1
                    q.append(j)
        if len(comp) > len(best):
            best = comp
    return best


def _quad_area(p) -> float:
    a = 0.0
    for i in range(4):
        x1, y1 = p[i]
        x2, y2 = p[(i + 1) % 4]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-12:
            raise ValueError("вырожденный четырёхугольник")
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * bb for a, bb in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def _coeffs(dst, src):
    """Коэффициенты Image.PERSPECTIVE: точка выхода (dst) → точка исходника (src)."""
    A, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return _solve(A, b)


def find(jpeg: bytes, max_side: int = 3000):
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(jpeg))).convert("RGB")
    except Exception as e:  # noqa: BLE001
        return None, f"не открылся снимок: {e}"
    W, H = im.size
    sw = SMALL
    sh = max(1, round(H * sw / W))
    small = im.resize((sw, sh), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.2))
    comp = _largest(_paper_mask(small))
    frac = len(comp) / (sw * sh)
    if frac < 0.10:
        return None, "лист не найден"
    if frac > 0.93:
        return None, "лист занимает весь кадр"
    tl = min(comp, key=lambda i: (i % sw) + (i // sw))
    br = max(comp, key=lambda i: (i % sw) + (i // sw))
    tr = max(comp, key=lambda i: (i % sw) - (i // sw))
    bl = min(comp, key=lambda i: (i % sw) - (i // sw))
    pts = [(i % sw, i // sw) for i in (tl, tr, br, bl)]
    qa = _quad_area(pts)
    if qa < 1 or len(comp) / qa < 0.72:                  # область не похожа на четырёхугольник
        return None, "форма листа не четырёхугольная"
    # чуть раздвигаем углы от центра (1,5 %), чтобы не срезать текст у края
    cx = sum(p[0] for p in pts) / 4
    cy = sum(p[1] for p in pts) / 4
    k = W / sw
    src = [((x + (x - cx) * 0.015) * k, (y + (y - cy) * 0.015) * k) for x, y in pts]
    src = [(min(max(x, 0), W - 1), min(max(y, 0), H - 1)) for x, y in src]
    d = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])  # noqa: E731
    ow = max(d(src[0], src[1]), d(src[3], src[2]))
    oh = max(d(src[0], src[3]), d(src[1], src[2]))
    sc = min(1.0, max_side / max(ow, oh))
    ow, oh = max(50, int(ow * sc)), max(50, int(oh * sc))
    try:
        c = _coeffs([(0, 0), (ow, 0), (ow, oh), (0, oh)], src)
        out = im.transform((ow, oh), Image.PERSPECTIVE, c, Image.BICUBIC)
    except Exception as e:  # noqa: BLE001
        return None, f"не выпрямилось: {e}"
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=92)
    return buf.getvalue(), {"area": round(frac, 3), "size": [ow, oh], "corners": [[round(x), round(y)] for x, y in src]}
