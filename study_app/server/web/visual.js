/* Школьные схемы для ответов репетитора: столбик, отрезки, дробь, числовой луч, разбор по составу, таблица,
   прямоугольник, правило. window.renderVisuals(list) → элемент или null. Ответов схемы не содержат (это правило ИИ). */
'use strict';
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const C = { line: '#e9f4fb', acc: '#38d6ff', mut: '#8fb0c4', ok: '#47d18c', warn: '#ffb648', root: '#ff7aa8' };
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  function svg(w, h) { const s = document.createElementNS(NS, 'svg'); s.setAttribute('viewBox', `0 0 ${w} ${h}`); s.setAttribute('width', w); s.setAttribute('height', h); return s; }
  function add(s, tag, attrs, text) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    s.appendChild(e); return e;
  }
  const str = (x) => String(x == null ? '' : x).trim();

  // ---------- пример в столбик
  function column(v) {
    const op = { '*': '×', 'x': '×', '·': '×', '−': '-' }[v.op] || v.op || '+';
    const a = str(v.a), b = str(v.b), ans = str(v.answer);
    const w = Math.max(a.length, b.length + 1, ans.length) + 1;
    const pad = (t) => ' '.repeat(Math.max(0, w - t.length)) + t;
    const box = el('div', 'vcol');
    box.appendChild(el('div', '', pad(a)));
    box.appendChild(el('div', '', pad((op === '-' ? '−' : op) + b).replace(/^( *)([+−×])/, (m, s, o) => o + s)));
    const res = el('div', 'ln');
    const wrong = new Set((v.wrong || []).map(Number));
    res.appendChild(document.createTextNode(' '.repeat(Math.max(0, w - ans.length))));
    [...ans].forEach((ch, i) => { const sp = el('span', wrong.has(i) ? 'w' : '', ch); res.appendChild(sp); });
    if (!ans) res.textContent = ' '.repeat(w - 1) + '?';
    box.appendChild(res);
    return box;
  }

  // ---------- отрезки для задачи
  function segments(v) {
    const parts = (v.parts || []).slice(0, 6);
    const sum = parts.reduce((a, p) => a + (Number(p.size) || 1), 0) || 1;
    const W = 420, H = 96, x0 = 14, L = W - 28;
    const s = svg(W, H);
    let x = x0;
    add(s, 'line', { x1: x0, y1: 50, x2: x0 + L, y2: 50, stroke: C.line, 'stroke-width': 3 });
    add(s, 'line', { x1: x0, y1: 40, x2: x0, y2: 60, stroke: C.line, 'stroke-width': 2 });
    parts.forEach((p) => {
      const w = L * (Number(p.size) || 1) / sum;
      add(s, 'line', { x1: x + w, y1: 40, x2: x + w, y2: 60, stroke: C.line, 'stroke-width': 2 });
      const q = str(p.label) === '?';
      add(s, 'path', { d: `M${x + 3},34 Q${x + w / 2},14 ${x + w - 3},34`, fill: 'none', stroke: q ? C.acc : C.mut, 'stroke-width': 1.5 });
      add(s, 'text', { x: x + w / 2, y: 16, 'text-anchor': 'middle', fill: q ? C.acc : C.line, 'font-size': 16 }, str(p.label));
      x += w;
    });
    if (v.total) {
      add(s, 'path', { d: `M${x0 + 3},66 Q${x0 + L / 2},92 ${x0 + L - 3},66`, fill: 'none', stroke: C.mut, 'stroke-width': 1.5 });
      add(s, 'text', { x: x0 + L / 2, y: 92, 'text-anchor': 'middle', fill: str(v.total) === '?' ? C.acc : C.line, 'font-size': 16 }, str(v.total));
    }
    return wrap(s);
  }

  // ---------- дробь с кругом
  function fraction(v) {
    const n = Math.max(0, Number(v.n) || 0), d = Math.max(1, Math.min(24, Number(v.d) || 1));
    const box = el('div', '');
    box.style.display = 'flex'; box.style.alignItems = 'center'; box.style.gap = '14px';
    const fr = el('span', 'vfrac'); fr.appendChild(el('span', '', String(v.n))); fr.appendChild(el('span', '', String(v.d)));
    const s = svg(90, 90);
    const cx = 45, cy = 45, r = 38;
    for (let i = 0; i < d; i++) {
      const a1 = -Math.PI / 2 + 2 * Math.PI * i / d, a2 = a1 + 2 * Math.PI / d;
      const p = d === 1 ? `M${cx - r},${cy} a${r},${r} 0 1,0 ${2 * r},0 a${r},${r} 0 1,0 ${-2 * r},0` :
        `M${cx},${cy} L${cx + r * Math.cos(a1)},${cy + r * Math.sin(a1)} A${r},${r} 0 0,1 ${cx + r * Math.cos(a2)},${cy + r * Math.sin(a2)} Z`;
      add(s, 'path', { d: p, fill: i < n ? C.acc : 'none', 'fill-opacity': 0.55, stroke: C.line, 'stroke-width': 1.5 });
    }
    box.appendChild(fr); box.appendChild(s);
    return box;
  }

  // ---------- числовой луч
  function numberline(v) {
    const from = Number(v.from) || 0, to = Number(v.to) || 10;
    const W = 460, H = 92, x0 = 20, L = W - 40;
    const X = (n) => x0 + L * (n - from) / ((to - from) || 1);
    const s = svg(W, H);
    add(s, 'line', { x1: x0, y1: 60, x2: x0 + L + 8, y2: 60, stroke: C.line, 'stroke-width': 2 });
    add(s, 'path', { d: `M${x0 + L + 8},55 L${x0 + L + 16},60 L${x0 + L + 8},65`, fill: C.line });
    const span = to - from, step = span <= 20 ? 1 : span <= 100 ? 10 : Math.pow(10, Math.floor(Math.log10(span)) - 1) * 5;
    for (let n = from; n <= to + 1e-9; n += step) {
      add(s, 'line', { x1: X(n), y1: 55, x2: X(n), y2: 65, stroke: C.mut });
      if (span <= 20 ? true : (n - from) % (step * 2) === 0) add(s, 'text', { x: X(n), y: 82, 'text-anchor': 'middle', fill: C.mut, 'font-size': 12 }, String(n));
    }
    (v.marks || []).forEach((m) => add(s, 'circle', { cx: X(Number(m)), cy: 60, r: 5, fill: C.acc }));
    (v.jumps || []).forEach((j) => {
      const a = X(Number(j[0])), b = X(Number(j[1]));
      add(s, 'path', { d: `M${a},54 Q${(a + b) / 2},${18} ${b},54`, fill: 'none', stroke: C.warn, 'stroke-width': 2 });
      if (j[2]) add(s, 'text', { x: (a + b) / 2, y: 24, 'text-anchor': 'middle', fill: C.warn, 'font-size': 15 }, String(j[2]));
    });
    return wrap(s);
  }

  // ---------- разбор слова по составу (значки как в учебнике)
  function morphemes(v) {
    const box = el('div', 'vmorph');
    const parts = v.parts || [];
    const s = document.createElement('div'); s.style.position = 'relative'; s.style.display = 'inline-block';
    parts.forEach((p) => {
      const k = p.k || p.kind, t = str(p.t);
      const sp = el('span', '', t || (k === 'ending' ? ' ' : ''));
      sp.style.margin = '0 1px';
      if (k === 'prefix') { sp.style.borderTop = `2px solid ${C.acc}`; sp.style.borderRight = `2px solid ${C.acc}`; }
      if (k === 'root') { sp.style.borderTop = `2px solid ${C.root}`; sp.style.borderRadius = '50% 50% 0 0 / 14px 14px 0 0'; sp.style.paddingTop = '2px'; }
      if (k === 'suffix') {
        const roof = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 14' preserveAspectRatio='none'><path d='M2,13 L50,1 L98,13' fill='none' stroke='${C.ok}' stroke-width='3' vector-effect='non-scaling-stroke'/></svg>`;
        sp.style.background = `url("data:image/svg+xml,${encodeURIComponent(roof)}") top/100% 14px no-repeat`; sp.style.paddingTop = '12px';
      }
      if (k === 'ending') { sp.style.border = `2px solid ${C.warn}`; sp.style.minWidth = '18px'; }
      if (k === 'postfix') { sp.style.borderTop = `2px solid ${C.mut}`; sp.style.borderLeft = `2px solid ${C.mut}`; }
      sp.title = { prefix: 'приставка', root: 'корень', suffix: 'суффикс', ending: 'окончание', postfix: 'постфикс' }[k] || '';
      s.appendChild(sp);
    });
    box.appendChild(s);
    const leg = el('div', '', 'приставка · корень · суффикс · окончание');
    leg.style.fontSize = '12px'; leg.style.color = C.mut; leg.style.letterSpacing = '0';
    box.appendChild(leg);
    return box;
  }

  function table(v) {
    const box = el('div', 'vtable'); const t = el('table');
    (v.rows || []).slice(0, 8).forEach((r, i) => {
      const tr = el('tr');
      (r || []).slice(0, 6).forEach((c) => { const td = el(i === 0 ? 'th' : 'td', '', str(c)); if (str(c) === '?') td.style.color = C.acc; tr.appendChild(td); });
      t.appendChild(tr);
    });
    box.appendChild(t); return box;
  }

  function rect(v) {
    const s = svg(270, 150);
    add(s, 'rect', { x: 40, y: 20, width: 160, height: 90, fill: 'none', stroke: C.acc, 'stroke-width': 2.5 });
    add(s, 'text', { x: 120, y: 132, 'text-anchor': 'middle', fill: C.line, 'font-size': 16 }, str(v.a));
    add(s, 'text', { x: 208, y: 70, fill: C.line, 'font-size': 16 }, str(v.b));
    return wrap(s);
  }

  function formula(v) { return el('div', 'vformula', str(v.text)); }

  function wrap(s) { const d = el('div', ''); d.appendChild(s); return d; }

  const KINDS = { column, segments, fraction, numberline, morphemes, table, rect, formula };
  window.renderVisuals = function (list) {
    if (!Array.isArray(list) || !list.length) return null;
    const box = el('div', 'vis');
    list.forEach((v) => {
      const f = KINDS[v && v.type];
      if (!f) return;
      try { const e = f(v); if (e) { if (!e.parentNode) box.appendChild(e.tagName === 'DIV' && e.className ? wrapDiv(e) : e); } } catch (err) { console.warn('схема', err); }
    });
    return box.children.length ? box : null;
  };
  function wrapDiv(e) { const d = el('div', ''); d.appendChild(e); return d; }
})();
