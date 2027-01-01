/* Джарвис · Учёба — учим стих наизусть (07.12.2026).
   Шаги: 1) читаем целиком; 2) каждое третье слово спрятано; 3) спрятана вторая половина строки; 4) наизусть — на экране
   пусто, застрял на 4 с — Джарвис подсказывает начало строки. Речь распознаёт планшет (как «Чтение вслух»), слова
   сверяются со стихом прямо здесь; итог шага уходит на компьютер (/api/practice/poem/result). */
'use strict';
(function () {
  const M = window.MODE, S = window.ST, A = window.Android || null;
  if (!M || !S) return;
  const { h, say, sleep, err, body, live, choice } = M;
  const STAGES = ['Читаем целиком', 'Без каждого третьего слова', 'Половина строки', 'Наизусть'];
  const PASS = 85;
  const norm = (t) => String(t || '').toLowerCase().replace(/ё/g, 'е').replace(/[^a-zа-я0-9\s-]/g, ' ').replace(/-/g, ' ').split(/\s+/).filter(Boolean);
  const same = (a, b) => a === b || (a.length > 4 && b.length > 4 && a.slice(0, 4) === b.slice(0, 4));

  function start(r) {
    body.append(h('div', { class: 'score' }, 'Загружаю стихи…'));
    S.api(`/api/practice/poem/list?child=${encodeURIComponent(S.child())}`).then((d) => {
      if (!live(r)) return;
      body.innerHTML = '';
      const list = h('div', { class: 'poems' });
      (d.poems || []).forEach((p) => list.append(h('button', { class: 'poem-item', onclick: () => open(p.id, r) },
        h('b', {}, p.title), h('span', {}, `${p.author ? p.author + ' · ' : ''}${p.n} строк · `
          + (p.stage >= 3 && (p.best || {})['3'] >= PASS ? '✅ выучен' : `шаг ${p.stage + 1} из 4`)))));
      body.append(h('div', { class: 'bigq small' }, '📜 Учим стих наизусть'),
        (d.poems || []).length ? list : h('div', { class: 'score' }, 'Пока нет стихов. Сфотографируй страницу со стихом или впиши текст.'),
        choice([['📷 Сфотографировать стих', () => photo(r)], ['✍ Вписать текст', () => typed(r)]]));
    }).catch((e) => err(e.message));
  }

  async function photo(r) {
    body.innerHTML = '';
    body.append(h('div', { class: 'score' }, 'Положи книгу со стихом под камеру… Читаю стих…'));
    let blob, d;
    try { blob = await S.grabBlob(); } catch (e) { return err(e.message); }
    try {
      d = await S.api(`/api/practice/poem/new?child=${encodeURIComponent(S.child())}`, { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: blob });
    } catch (e) { return err(e.message); }
    if (!live(r)) return;
    if (d.error) { body.innerHTML = ''; err(d.error); say(d.error); body.append(h('div', { class: 'ctl' }, h('button', { onclick: () => photo(r) }, 'Попробовать ещё раз'))); return; }
    open(d.id, r, d);
  }

  function typed(r) {
    body.innerHTML = '';
    const title = h('input', { type: 'text', placeholder: 'Название (например: «Зимнее утро»)' });
    const author = h('input', { type: 'text', placeholder: 'Автор' });
    const text = h('textarea', { class: 'poem-text', rows: '10', placeholder: 'Текст стиха — каждая строка с новой строки' });
    body.append(h('div', { class: 'field' }, title, author), text, h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: async () => {
      let d;
      try { d = await S.post('/api/practice/poem/add', { child: S.child(), title: title.value, author: author.value, text: text.value }); } catch (e) { return err(e.message); }
      if (d.error) return err(d.error);
      open(d.id, r, d);
    } }, 'Сохранить и учить')));
  }

  async function open(id, r, p) {
    if (!p) {
      body.innerHTML = '';
      try { p = await S.api(`/api/practice/poem/get?child=${encodeURIComponent(S.child())}&id=${encodeURIComponent(id)}`); } catch (e) { return err(e.message); }
      if (p.error) return err(p.error);
    }
    if (!live(r)) return;
    stage(p, Math.min(3, p.stage || 0), r);
  }

  // ---------------------------------------------------------------- один шаг
  function stage(p, n, r) {
    body.innerHTML = '';
    if (!A || !A.readStart) { err('Учить стих голосом можно в приложении на планшете.'); return; }
    // слова стиха: [{w: как напечатано, k: для сверки, line, hide}]
    const W = [];
    p.lines.forEach((ln, li) => {
      const ws = ln.split(/\s+/).filter(Boolean);
      let cnt = 0;
      ws.forEach((w, i) => {
        const k = norm(w).join('');
        if (!k) { W.push({ w, k: '', line: li, hide: n === 3, punct: true }); return; }
        cnt++;
        const half = Math.ceil(ws.length / 2);
        const hide = n === 1 ? (W.filter((x) => x.k).length + 1) % 3 === 0 : n === 2 ? i >= half : n === 3;
        W.push({ w, k, line: li, hide, st: '' });
      });
    });
    const words = W.filter((x) => x.k);
    const box = h('div', { class: 'readtext poem' });
    let line = -1, lineEl;
    W.forEach((x) => {
      if (x.line !== line) { line = x.line; lineEl = h('div', { class: 'pl' }); box.append(lineEl); }
      x.el = h('span', { class: x.hide ? 'hid' : '' }, x.hide ? x.w.replace(/[а-яёa-z]/gi, '_') + ' ' : x.w + ' ');
      if (n === 3) x.el.style.visibility = 'hidden';
      lineEl.append(x.el);
    });
    const steps = h('div', { class: 'poem-steps' }, STAGES.map((t, i) => h('button', {
      class: (i === n ? 'cur ' : '') + (i <= (p.stage || 0) ? 'open' : ''),
      onclick: () => { if (i <= (p.stage || 0)) { stop(); stage(p, i, r); } } }, `${i + 1}. ${t}`)));
    const info = h('div', { class: 'score' }, [
      'Прочитай стих вслух целиком, не торопись.',
      'Некоторые слова спрятаны — вспомни их.',
      'Вторая половина каждой строки спрятана — расскажи всё.',
      'Расскажи наизусть. Если застрянешь — я подскажу начало строки.'][n]);

    let done = '', partial = '', on = false, k = 0, lastMove = 0, hinted = 0, tick = 0, hinting = false;
    const hintedIdx = new Set();
    function reveal(x, cls) {
      x.st = cls;
      x.el.className = cls;
      x.el.style.visibility = 'visible';
      x.el.textContent = x.w + ' ';
    }
    function mark() {
      const got = norm(done + ' ' + partial);
      let j = 0, kk = 0;
      for (let i = 0; i < words.length && j < got.length; i++) {
        let hit = -1;
        for (let q = j; q < Math.min(j + 4, got.length); q++) if (same(got[q], words[i].k)) { hit = q; break; }
        if (hit < 0) {
          // слово не прозвучало: если дальше по стиху уже читает — пропуск, иначе ещё не дошёл
          const ahead = words.slice(i + 1, i + 4).some((w) => got.slice(j, j + 5).some((g) => same(g, w.k)));
          if (!ahead) break;
          continue;
        }
        j = hit + 1; kk = i + 1;
      }
      if (kk > k) { lastMove = Date.now(); }
      for (let i = 0; i < kk; i++) {
        const x = words[i];
        if (x.st) continue;
        const heard = got.some((g) => same(g, x.k));
        reveal(x, hintedIdx.has(i) ? 'hint' : heard ? 'done' : 'miss');
      }
      // знаки препинания между словами — показываем, когда строка пройдена
      W.forEach((x) => { if (!x.k && x.line < (words[Math.max(0, kk - 1)] || {}).line) reveal(x, 'done'); });
      k = Math.max(k, kk);
      if (k >= words.length && on) finish();
    }
    window.onReadPartial = (t) => { if (!hinting) { partial = t; mark(); } };
    window.onReadResult = (t) => { if (!hinting) { done += ' ' + t; partial = ''; mark(); } };
    window.onReadError = (m) => err('Микрофон: ' + m);

    async function hint() {                    // застрял — подсказать начало следующей строки (шаг 4) или следующее слово
      const next = words[k];
      if (!next || hinting) return;
      hinting = true;
      try { A.readStop(); } catch (e) {}
      const lineWords = words.filter((w) => w.line === next.line);
      const startIdx = words.indexOf(next);
      const atLineStart = lineWords[0] === next;
      const cnt = n === 3 && atLineStart ? Math.min(2, lineWords.length) : 1;
      const part = words.slice(startIdx, startIdx + cnt);
      part.forEach((x, i) => { hintedIdx.add(startIdx + i); reveal(x, 'hint'); });
      hinted++;
      done += ' ' + part.map((x) => x.k).join(' ');
      await say(part.map((x) => x.w.replace(/[,.;:!?—–-]+$/g, '')).join(' ') + '…', 0.9);
      if (!on || !live(r)) { hinting = false; return; }
      await sleep(200);
      partial = '';
      A.readStart();
      hinting = false;
      lastMove = Date.now();
      mark();
    }

    const startBtn = h('button', { class: 'primary', onclick: () => {
      const e = A.readStart(); if (e) { err(e); return; }
      on = true; done = ''; partial = ''; k = 0; lastMove = Date.now();
      startBtn.hidden = true; stopBtn.hidden = false; hintBtn.hidden = false;
      tick = setInterval(() => {
        if (!on || hinting) return;
        if (!live(r)) { stop(); return; }
        if (n === 3 && Date.now() - lastMove > 4500) hint();
      }, 500);
    } }, '▶ Начинаю');
    const hintBtn = h('button', { hidden: 'hidden', onclick: () => hint() }, '💡 Подскажи');
    const stopBtn = h('button', { class: 'primary', hidden: 'hidden', onclick: () => finish() }, '⏹ Всё');
    function stop() { on = false; clearInterval(tick); try { A.readStop(); } catch (e) {} }
    async function finish() {
      if (!on) return;
      stop();
      await sleep(500);
      words.forEach((x, i) => { if (!x.st) reveal(x, hintedIdx.has(i) ? 'hint' : 'miss'); });
      W.forEach((x) => { if (!x.k) reveal(x, 'done'); });
      const ok = words.filter((x) => x.st === 'done').length;
      const pct = Math.round(ok * 100 / Math.max(1, words.length));
      const missed = [...new Set(words.filter((x) => x.st === 'miss').map((x) => x.w.replace(/[,.;:!?—–«»"]+/g, '')))];
      startBtn.hidden = true; stopBtn.hidden = true; hintBtn.hidden = true;
      let res = {};
      try { res = await S.post('/api/practice/poem/result', { child: S.child(), id: p.id, stage: n, percent: pct, missed, hinted }); } catch (e) { err(e.message); }
      if (!live(r)) return;
      if (res.awards && window.onAwards) window.onAwards(res.awards);
      p.stage = Math.max(p.stage || 0, res.stage || 0);
      const out = h('div', { class: 'res' }, h('div', { class: pct >= PASS ? 'ok' : 'bad' }, `Верно ${pct}% слов` + (hinted ? ` · подсказок: ${hinted}` : '')),
        missed.length ? h('div', { class: 'bad' }, 'Повтори: ' + missed.slice(0, 10).join(', ')) : null);
      const next = h('div', { class: 'ctl' },
        res.passed && n < 3 ? h('button', { class: 'primary', onclick: () => stage(p, n + 1, r) }, `➡ Шаг ${n + 2}: ${STAGES[n + 1]}`) : null,
        h('button', { onclick: () => stage(p, n, r) }, '🔁 Ещё раз'),
        n > 0 ? h('button', { onclick: () => stage(p, n - 1, r) }, '⬅ Шаг назад') : null);
      body.append(out, next);
      const phr = res.learned ? `Ура! Ты выучил стих «${p.title}» наизусть! Расскажи его папе.`
        : res.passed ? `Молодец! ${pct} процентов. ${n < 3 ? 'Переходим к следующему шагу.' : ''}`
          : `Хорошо, ${pct} процентов.` + (missed.length ? ` Повтори слова: ${missed.slice(0, 3).join(', ')}.` : '') + ' Давай ещё раз.';
      say(phr);
    }
    body.append(h('div', { class: 'score' }, `«${p.title}»${p.author ? ' — ' + p.author : ''}`), steps, info, box,
      h('div', { class: 'ctl' }, startBtn, hintBtn, stopBtn));
    say(['Прочитай стих вслух целиком. Нажми «Начинаю».', 'Теперь некоторые слова спрятаны. Нажми «Начинаю» и читай.',
      'Теперь спрятана половина каждой строки. Вспоминай!', 'А теперь наизусть! Если застрянешь — я подскажу.'][n]);
  }

  const btn = document.getElementById('poemBtn');
  if (btn) btn.onclick = () => M.open('Учим стих', start);
  window.POEM = { open: () => M.open('Учим стих', start) };
})();
