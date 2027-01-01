/* Режимы «Джарвис · Учёба»: тренажёр (умножение, счёт, словарные слова), диктант, техника чтения,
   пробная проверочная, английский, повторение ошибок. Открываются поверх разговора (#mode). */
'use strict';
(function () {
  const $ = (s) => document.querySelector(s);
  const A = window.Android || null;
  const S = window.ST;
  const body = $('#modeBody');
  const h = (tag, attrs, ...kids) => {
    const e = document.createElement(tag);
    for (const k in attrs || {}) {
      if (k === 'class') e.className = attrs[k];
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), attrs[k]);
      else if (k === 'html') e.innerHTML = attrs[k];
      else e.setAttribute(k, attrs[k]);
    }
    kids.flat().forEach((c) => { if (c != null) e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return e;
  };
  const err = (m) => body.appendChild(h('div', { class: 'msg err' }, m));
  let run = 0;                                     // номер открытого режима — старые циклы останавливаются

  // ---------------------------------------------------------------- голос с ожиданием конца фразы
  let spk = 0; const waits = {};
  window.onSpeakDone = (id) => { const f = waits[id]; if (f) { delete waits[id]; f(); } };
  function say(t, rate = 1, lang = 'ru-RU') {
    return new Promise((res) => {
      if (!t) return res();
      const limit = 2500 + t.length * 160 / rate;
      if (A || S.sayText) {
        const id = 'm' + (++spk); waits[id] = res; S.sayText(t, rate, lang, id);
        setTimeout(() => { if (waits[id]) { delete waits[id]; res(); } }, limit + 4000);
      } else {
        let done = false; const fin = () => { if (!done) { done = true; res(); } };
        try { const u = new SpeechSynthesisUtterance(t); u.lang = lang; u.rate = rate; u.onend = fin; u.onerror = fin; speechSynthesis.cancel(); speechSynthesis.speak(u); } catch (e) { fin(); }
        setTimeout(fin, limit);
      }
    });
  }
  const hush = () => { S.stopSpeak(); for (const id in waits) { const f = waits[id]; delete waits[id]; f(); } };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let heardAll = [];
  window.onHeardAll = (json) => { try { heardAll = JSON.parse(json); } catch (e) { heardAll = []; } };
  function listen(lang) {
    heardAll = [];
    if (!A) return false;
    S.stopSpeak();
    if (lang && A.listenLang) A.listenLang(lang); else A.listen();
    $('#micBtn').classList.add('on'); S.orb('listen');
    return true;
  }

  // ---------------------------------------------------------------- открыть / закрыть
  function open(title, build) {
    if (S.needKid()) return;
    run++;
    window.modeHeard = null;
    $('#chat').hidden = true; $('#mode').hidden = false;
    $('#modeTitle').textContent = title;
    window.dispatchEvent(new CustomEvent('mode:open', { detail: { title } }));
    body.innerHTML = '';
    build(run);
  }
  function close() {
    run++;
    window.modeHeard = null;
    try { if (A && A.readStop) A.readStop(); } catch (e) {}
    S.stopSpeak();
    const wasOpen = !$('#mode').hidden;
    $('#mode').hidden = true; $('#chat').hidden = false;
    if (wasOpen) window.dispatchEvent(new CustomEvent('mode:close', { detail: { title: $('#modeTitle').textContent } }));
    S.refreshState();
  }
  $('#modeClose').onclick = close;
  const live = (r) => r === run;
  const choice = (items) => h('div', { class: 'pick' }, items.map(([t, f]) => h('button', { onclick: f }, t)));

  // ================================================================ ТРЕНАЖЁР
  function drill(kind, r, title) {
    let n = 0, ok = 0; const N = 10;
    async function next() {
      if (!live(r)) return;
      if (n >= N) {
        body.innerHTML = '';
        const t = `${ok} из ${N}!` + (ok >= 9 ? ' Отлично!' : ok >= 7 ? ' Хорошо!' : ' Потренируемся ещё?');
        body.append(h('div', { class: 'bigq small' }, t), choice([['Ещё раунд', () => drill(kind, r, title)], ['Другой тренажёр', () => open('Тренажёр', drillMenu)]]));
        say(t); return;
      }
      let it;
      try { it = await S.api(`/api/practice/drill?kind=${kind}&child=${encodeURIComponent(S.child())}`); } catch (e) { return err(e.message); }
      if (!live(r)) return;
      body.innerHTML = '';
      const sc = h('div', { class: 'score' }, `${title} · вопрос ${n + 1} из ${N} · верно ${ok}`);
      const fb = h('div', { class: 'fb' });
      const submit = async (ans, heard) => {
        window.modeHeard = null;
        let res;
        try { res = await S.post('/api/practice/answer', { child: S.child(), item: it, answer: ans, heard }); } catch (e) { return err(e.message); }
        n++; if (res.ok) ok++;
        if (it.kind === 'words') {
          fb.textContent = (res.ok ? '✅ Верно: ' : '❌ Правильно: ') + it.full;
          fb.className = 'fb ' + (res.ok ? 'ok' : 'bad');
          await say(res.ok ? 'Верно! ' + it.full : 'Запомни: ' + it.full);
        } else {
          fb.textContent = res.ok ? '✅ Верно!' : `❌ ${it.q} = ${it.answer}`;
          fb.className = 'fb ' + (res.ok ? 'ok' : 'bad');
          await say(res.ok ? 'Верно!' : `Нет. ${it.say} будет ${it.answer}`);
        }
        await sleep(400); next();
      };
      if (kind === 'words') {
        body.append(sc, h('div', { class: 'bigq' }, it.q), h('div', { class: 'pick' }, (it.options || []).map((o) => h('button', { onclick: () => submit(o) }, o))), fb);
        say(it.say);
        return;
      }
      let typed = '';
      const box = h('div', { class: 'ansbox' }, '?');
      const pad = h('div', { class: 'pad' }, [...'1234567890'].map((d) => h('button', { onclick: () => { typed = (typed + d).slice(0, 4); box.textContent = typed; } }, d)),
        h('button', { onclick: () => { typed = typed.slice(0, -1); box.textContent = typed || '?'; } }, '⌫'),
        h('button', { onclick: () => listen() && (box.textContent = '🎤…') }, '🎤'),
        h('button', { style: 'grid-column: span 3', onclick: () => typed && submit(typed) }, '✓ Ответ'));
      body.append(sc, h('div', { class: 'bigq' }, it.q + ' = ?'), box, pad, fb);
      window.modeHeard = (t) => { box.textContent = t; submit(t); };
      await say(it.say);
      if (live(r) && A) listen();            // сразу слушаем ответ голосом; можно и набрать
    }
    next();
  }
  function drillMenu(r) {
    body.append(h('div', { class: 'bigq small' }, 'Что тренируем?'), choice([
      ['× Таблица умножения', () => drill('mult', r, 'Умножение')],
      ['± Устный счёт', () => drill('mental', r, 'Устный счёт')],
      ['Аа Словарные слова', () => drill('words', r, 'Словарные слова')],
      ['⏱ Блиц: умножение', () => blitzMenu('mult', r, 'Умножение')],
      ['⏱ Блиц: устный счёт', () => blitzMenu('mental', r, 'Устный счёт')],
    ]));
  }

  // ---------------------------------------------------------------- блиц на время (06.12.2026): сколько успеешь за 3 или 5 минут
  function blitzMenu(kind, r, title) {
    body.innerHTML = '';
    body.append(h('div', { class: 'bigq small' }, `Блиц: ${title}. Сколько успеешь решить верно?`),
      choice([['3 минуты', () => blitz(kind, r, title, 180)], ['5 минут', () => blitz(kind, r, title, 300)]]));
  }
  function blitz(kind, r, title, sec) {
    let ok = 0, n = 0, typed = '';
    const t0 = Date.now(), end = t0 + sec * 1000;
    const clock = h('div', { class: 'score' });
    const q = h('div', { class: 'bigq' });
    const box = h('div', { class: 'ansbox' }, '?');
    const fb = h('div', { class: 'fb' });
    let it = null, busy = false, finished = false;
    const left = () => Math.max(0, Math.ceil((end - Date.now()) / 1000));
    const paint = () => { clock.textContent = `⏱ ${Math.floor(left() / 60)}:${String(left() % 60).padStart(2, '0')} · верно ${ok} из ${n}`; };
    const tick = setInterval(() => { if (!live(r)) return clearInterval(tick); paint(); if (left() <= 0) finish(); }, 250);
    async function finish() {
      if (finished) return;
      finished = true; clearInterval(tick); window.modeHeard = null;
      let res = {};
      try { res = await S.post('/api/practice/blitz_done', { child: S.child(), kind, ok, total: n, seconds: sec }); } catch (e) { /* без записи */ }
      if (!live(r)) return;
      if (res.awards && window.onAwards) window.onAwards(res.awards);
      body.innerHTML = '';
      const t = `Время вышло! Верно ${ok} из ${n}.` + (res.record ? ` Новый рекорд! Было меньше — теперь ${res.best}.` :
        res.first ? ' Это твой первый рекорд!' : res.best ? ` Рекорд — ${res.best}.` : '');
      body.append(h('div', { class: 'bigq small' }, t), choice([['Ещё раз', () => blitz(kind, r, title, sec)], ['Другой тренажёр', () => open('Тренажёр', drillMenu)]]));
      say(t);
    }
    async function next() {
      if (!live(r) || finished) return;
      try { it = await S.api(`/api/practice/drill?kind=${kind}&child=${encodeURIComponent(S.child())}`); } catch (e) { return err(e.message); }
      typed = ''; box.textContent = '?'; q.textContent = it.q + ' = ?'; busy = false;
      if (A && !finished) listen();
    }
    async function submit(ans, heard) {
      if (busy || finished || !it) return;
      busy = true;
      let res;
      try { res = await S.post('/api/practice/answer', { child: S.child(), item: it, answer: ans, heard }); } catch (e) { busy = false; return; }
      n++; if (res.ok) ok++;
      fb.textContent = res.ok ? '✅' : `❌ ${it.q} = ${it.answer}`; fb.className = 'fb ' + (res.ok ? 'ok' : 'bad');
      paint();
      if (!res.ok) await sleep(900);
      next();
    }
    body.innerHTML = '';
    const pad = h('div', { class: 'pad' }, [...'1234567890'].map((d) => h('button', { onclick: () => { typed = (typed + d).slice(0, 4); box.textContent = typed; } }, d)),
      h('button', { onclick: () => { typed = typed.slice(0, -1); box.textContent = typed || '?'; } }, '⌫'),
      h('button', { onclick: () => listen() && (box.textContent = '🎤…') }, '🎤'),
      h('button', { style: 'grid-column: span 3', onclick: () => typed && submit(typed) }, '✓ Ответ'));
    body.append(clock, q, box, pad, fb);
    window.modeHeard = (t) => { box.textContent = t; submit(t, t); };
    paint();
    say('Поехали!').then(next);
  }

  // ================================================================ АНГЛИЙСКИЙ
  function english(mode, r) {
    let n = 0, ok = 0; const N = 10;
    async function next() {
      if (!live(r)) return;
      if (n >= N) {
        body.innerHTML = '';
        body.append(h('div', { class: 'bigq small' }, `${ok} из ${N}!`), choice([['Ещё', () => english(mode, r)], ['Другой режим', () => open('English', engMenu)]]));
        say(ok >= 8 ? 'Отлично!' : 'Хорошо, потренируемся ещё.'); return;
      }
      let it;
      try { it = await S.api(`/api/practice/drill?kind=english&mode=${mode}&child=${encodeURIComponent(S.child())}`); } catch (e) { return err(e.message); }
      if (!live(r)) return;
      body.innerHTML = '';
      const fb = h('div', { class: 'fb' });
      const typed = h('input', { type: 'text', placeholder: 'или напиши', autocomplete: 'off' });
      const submit = async (ans) => {
        window.modeHeard = null;
        const res = await S.post('/api/practice/answer', { child: S.child(), item: it, answer: ans, heard: heardAll.length ? heardAll : [ans] }).catch((e) => ({ error: e.message }));
        n++; if (res.ok) ok++;
        fb.textContent = res.ok ? '✅ Great!' : `❌ ${it.answer}` + (ans ? `  (я услышал: ${ans})` : '');
        fb.className = 'fb ' + (res.ok ? 'ok' : 'bad');
        if (res.ok) await say('Great!', 1, 'en-US'); else { await say('Послушай:'); await say(it.answer, 0.8, 'en-US'); }
        await sleep(500); next();
      };
      window.modeHeard = (t) => submit(t);
      body.append(h('div', { class: 'score' }, `${mode === 'repeat' ? 'Повтори за мной' : 'Переведи на английский'} · ${n + 1} из ${N}`),
        h('div', { class: 'bigq' }, it.q), h('div', { class: 'score' }, it.hint || ''),
        h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => listen('en-US') }, '🎤 Сказать'),
          h('button', { onclick: async () => { if (it.say_en) await say(it.say_en, 0.8, 'en-US'); else await say(it.say); } }, '🔊 Ещё раз')),
        h('div', { class: 'field' }, typed, h('button', { onclick: () => typed.value.trim() && submit(typed.value.trim()) }, 'OK')), fb);
      await say(it.say);
      if (it.say_en) await say(it.say_en, 0.8, 'en-US');
      if (live(r) && A) listen('en-US');
    }
    next();
  }
  function engMenu(r) {
    body.append(h('div', { class: 'bigq small' }, 'English'), choice([
      ['🔊 Повтори за мной', () => english('repeat', r)],
      ['🇷🇺 → 🇬🇧 Переведи', () => english('translate', r)],
    ]));
  }

  // ================================================================ ДИКТАНТ
  function dictMenu(r) {
    const kind = h('select', {}, h('option', { value: 'text' }, 'Текст'), h('option', { value: 'words' }, 'Словарные слова'));
    const topic = h('input', { type: 'text', placeholder: 'тема (можно пусто): например, «Зима»' });
    const speed = h('select', {}, h('option', { value: '0.65' }, 'Медленно'), h('option', { value: '0.8', selected: 'selected' }, 'Обычно'), h('option', { value: '0.95' }, 'Быстрее'));
    const auto = h('input', { type: 'checkbox' });
    body.append(h('div', { class: 'field' }, kind, topic), h('div', { class: 'ctl' }, h('label', {}, 'Темп ', speed), h('label', {}, auto, 'дальше само')),
      h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: start }, '▶ Начать диктант')),
      h('div', { class: 'score' }, 'Возьми тетрадь и ручку. Джарвис прочитает текст целиком, потом будет диктовать по частям.'));
    async function start() {
      body.innerHTML = ''; body.append(h('div', { class: 'score' }, 'Готовлю диктант…'));
      let d;
      try { d = await S.post('/api/practice/dictation/new', { child: S.child(), kind: kind.value, topic: topic.value.trim() }); } catch (e) { return err(e.message); }
      if (d.error) return err(d.error);
      run_dict(d, parseFloat(speed.value), auto.checked, r);
    }
  }
  async function run_dict(d, rate, auto, r) {
    const parts = d.chunks || [];
    let cur = 0, paused = false, waiter = null;
    body.innerHTML = '';
    const prog = h('div', { class: 'bigq small' }, '');
    const go = () => { if (waiter) { const w = waiter; waiter = null; w(); } };
    const ctl = h('div', { class: 'ctl' },
      h('button', { onclick: () => say(parts[cur], Math.max(0.5, rate - 0.1)) }, '🔁 Повтори'),
      h('button', { class: 'primary', onclick: go }, '▶ Дальше'),
      h('button', { onclick: (e) => { paused = !paused; e.target.textContent = paused ? '▶ Продолжить' : '⏸ Пауза'; if (!paused) go(); } }, '⏸ Пауза'));
    body.append(h('div', { class: 'score' }, `Диктант «${d.title}» · ${parts.length} частей`), prog, ctl);
    const wait = (ms) => new Promise((res) => { waiter = res; if (auto) setTimeout(() => { if (!paused && waiter === res) go(); }, ms); });
    const full = parts.join(d.kind === 'words' ? ', ' : ' ');
    prog.textContent = 'Слушай весь текст';
    await say(`Диктант. ${d.title}. Сначала просто послушай.`);
    if (!live(r)) return;
    await say(full, rate + 0.05);
    if (!live(r)) return;
    await say('А теперь пишем.');
    for (let k = 0; k < parts.length; k++) {
      if (!live(r)) return;
      while (paused) { await wait(1e9); if (!live(r)) return; }
      cur = k;
      prog.textContent = `Часть ${k + 1} из ${parts.length}`;
      await say(parts[k], rate);
      await sleep(1200);
      if (!live(r)) return;
      await say(parts[k], rate);
      await wait(1500 + parts[k].split(' ').length * 2200);
    }
    if (!live(r)) return;
    prog.textContent = 'Проверь, что написал';
    await say('Проверь себя. Послушай ещё раз весь текст.');
    await say(full, rate + 0.05);
    ctl.replaceWith(h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => checkShot('dictation', d.id, r) }, '📷 Проверить диктант'),
      h('button', { onclick: () => say(full, rate) }, '🔁 Прочитать ещё раз')));
    say('Когда проверишь, положи тетрадь под камеру и нажми «Проверить диктант».');
  }

  async function checkShot(kind, id, r) {
    const out = h('div', { class: 'score' }, 'Снимаю тетрадь и проверяю…');
    body.append(out);
    let blob;
    try { blob = await S.grabBlob(); } catch (e) { out.remove(); return err(e.message); }
    let d;
    try {
      d = await S.api(`/api/practice/${kind}/check?child=${encodeURIComponent(S.child())}&id=${id}`, { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: blob });
    } catch (e) { out.remove(); return err(e.message); }
    out.remove();
    if (!live(r)) return;
    if (d.error) { err(d.error); say(d.error); return; }
    const res = h('div', { class: 'res' });
    if (kind === 'dictation') {
      res.append(h('div', { class: (d.errors || []).length ? 'bad' : 'ok' }, `Ошибок: ${(d.errors || []).length}` + (d.grade_hint ? ` · оценка ${d.grade_hint}` : '')));
      (d.errors || []).forEach((e) => res.append(h('div', { class: 'bad' }, `Предложение ${e.sentence}: «${e.written}» — ${e.rule}. ${e.hint || ''}`)));
      const orig = h('div', { class: 'tasks', hidden: 'hidden' }, d.original || '');
      res.append(h('div', { class: 'ctl' }, h('button', { onclick: () => { orig.hidden = !orig.hidden; } }, 'Показать правильный текст')), orig);
    } else {
      res.append(h('div', { class: 'ok' }, `${d.score || ''}` + (d.mark ? ` · оценка ${d.mark}` : '')));
      (d.results || []).forEach((x) => res.append(h('div', { class: x.status === 'верно' ? 'ok' : 'bad' }, `№${x.n}: ${x.status}${x.hint ? ' — ' + x.hint : ''}`)));
    }
    body.append(res);
    say(d.say || '');
  }

  // ================================================================ ЧТЕНИЕ ВСЛУХ
  function readMenu(r) {
    if (!A || !A.readStart) {
      body.append(h('div', { class: 'score' }, 'Чтение вслух работает в приложении на планшете (нужна версия 0.7 или новее — обновится само).'));
      return;
    }
    body.append(h('div', { class: 'bigq small' }, 'Проверим технику чтения'), choice([
      ['📄 Текст со страницы учебника', () => getText(true)],
      ['✨ Новый интересный текст', () => getText(false)],
    ]), h('div', { class: 'score' }, '«Со страницы учебника» — нужен снимок страницы (кнопка «Посмотри») и загруженный учебник во вкладке «Дети».'));
    async function getText(fromPage) {
      body.innerHTML = ''; body.append(h('div', { class: 'score' }, 'Готовлю текст…'));
      let d;
      try { d = await S.post('/api/practice/reading/new', { child: S.child(), from_page: fromPage }); } catch (e) { return err(e.message); }
      if (d.error) return err(d.error);
      showText(d, r);
    }
  }
  function showText(d, r) {
    body.innerHTML = '';
    const words = (d.text || '').split(/\s+/).filter(Boolean);
    const box = h('div', { class: 'readtext' });
    const spans = words.map((w) => { const s = h('span', {}, w + ' '); box.appendChild(s); return s; });
    const timer = h('div', { class: 'score' }, 'Нажми «Начинаю» и читай вслух, не торопясь.');
    let t0 = 0, done = '', partial = '', tick = 0;
    const norm = (t) => t.toLowerCase().replace(/ё/g, 'е').replace(/[^a-zа-я0-9\s]/g, ' ').split(/\s+/).filter(Boolean);
    const ref = words.map((w) => norm(w)[0] || '');
    function mark() {
      const got = norm(done + ' ' + partial);
      let j = 0, k = 0;
      for (let i = 0; i < ref.length && j < got.length; i++) {
        for (let q = j; q < Math.min(j + 4, got.length); q++) { if (got[q] === ref[i] || (ref[i].length > 4 && got[q].slice(0, 4) === ref[i].slice(0, 4))) { j = q + 1; k = i + 1; break; } }
      }
      spans.forEach((s, i) => s.className = i < k ? 'done' : '');
    }
    window.onReadPartial = (t) => { partial = t; mark(); };
    window.onReadResult = (t) => { done += ' ' + t; partial = ''; mark(); };
    window.onReadError = (m) => err('Микрофон: ' + m);
    const startBtn = h('button', { class: 'primary', onclick: () => {
      const e = A.readStart();
      if (e) { err(e); return; }
      t0 = Date.now(); done = ''; partial = '';
      startBtn.hidden = true; stopBtn.hidden = false;
      tick = setInterval(() => { timer.textContent = `Читаю… ${Math.round((Date.now() - t0) / 1000)} с`; }, 500);
    } }, '▶ Начинаю читать');
    const stopBtn = h('button', { class: 'primary', hidden: 'hidden', onclick: async () => {
      clearInterval(tick);
      const sec = (Date.now() - t0) / 1000;
      A.readStop();
      await sleep(600);                                 // дождаться последних слов
      stopBtn.hidden = true;
      timer.textContent = 'Считаю…';
      let res;
      try { res = await S.post('/api/practice/reading/result', { child: S.child(), id: d.id, heard: (done + ' ' + partial).trim(), seconds: sec }); } catch (e) { return err(e.message); }
      if (!live(r)) return;
      timer.textContent = '';
      const out = h('div', { class: 'res' },
        h('div', { class: 'ok' }, `⏱ ${res.wpm} слов в минуту · прочитано верно ${res.accuracy}% · ${res.seconds} с`),
        res.norm ? h('div', {}, `Норма: ${res.norm}`) : null,
        (res.skipped || []).length ? h('div', { class: 'bad' }, 'Пропущено или неясно: ' + res.skipped.slice(0, 10).join(', ')) : null);
      body.append(out, h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => {
        close();
        const q = (res.questions || [])[0];
        if (q) { S.aiBubble('Ответь на вопрос по тексту: ' + q, (res.questions || []).slice(1).map((x) => 'Потом: ' + x).join('\n')); S.speak(q); }
      } }, '💬 Вопросы по тексту'), h('button', { onclick: () => showText(d, r) }, '🔁 Прочитать ещё раз')));
      say(`${res.wpm} слов в минуту. ${res.accuracy >= 90 ? 'Очень хорошо!' : 'Хорошо, читай внимательно каждое слово.'}`);
    } }, '⏹ Прочитал');
    body.append(h('div', { class: 'score' }, d.title || ''), box, timer, h('div', { class: 'ctl' }, startBtn, stopBtn));
  }

  // ================================================================ ПРОВЕРОЧНАЯ
  function testMenu(r) {
    const subj = h('select', {}, ...['Математика', 'Русский язык', 'Окружающий мир', 'Литературное чтение', 'Английский язык'].map((s) => h('option', {}, s)));
    const topic = h('input', { type: 'text', placeholder: 'тема: например, «умножение на 6»' });
    const page = h('input', { type: 'checkbox' });
    body.append(h('div', { class: 'field' }, subj, topic), h('div', { class: 'ctl' }, h('label', {}, page, 'по последней странице учебника')),
      h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: async () => {
        body.innerHTML = ''; body.append(h('div', { class: 'score' }, 'Составляю проверочную…'));
        let d;
        try { d = await S.post('/api/practice/test/new', { child: S.child(), subject: subj.value, topic: topic.value.trim(), from_page: page.checked }); } catch (e) { return err(e.message); }
        if (d.error) return err(d.error);
        body.innerHTML = '';
        body.append(h('div', { class: 'score' }, d.title), h('div', { class: 'tasks' }, (d.tasks || []).map((t) => `${t.n}. ${t.text}`).join('\n')),
          h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => checkShot('test', d.id, r) }, '📷 Проверить')));
        say('Реши задания в тетради. Когда закончишь, положи тетрадь под камеру и нажми «Проверить».');
      } }, 'Составить проверочную')));
  }

  // ================================================================ ПОВТОРЕНИЕ ОШИБОК
  async function review(r) {
    body.append(h('div', { class: 'score' }, 'Смотрю тетрадь ошибок…'));
    let d;
    try { d = await S.api(`/api/practice/review?child=${encodeURIComponent(S.child())}`); } catch (e) { return err(e.message); }
    if (!live(r)) return;
    body.innerHTML = '';
    if (d.error) return err(d.error);
    if (d.empty) { body.append(h('div', { class: 'bigq small' }, '🎉'), h('div', { class: 'score' }, d.say)); say(d.say); return; }
    body.append(h('div', { class: 'tasks' }, (d.tasks || []).map((t, i) => `${i + 1}. ${t.text}`).join('\n')),
      h('div', { class: 'score' }, 'Реши в тетради, потом «Проверь» — Джарвис посмотрит.'),
      h('div', { class: 'ctl' },
        h('button', { class: 'primary', onclick: () => { close(); document.querySelector('[data-act=check]').click(); } }, '✅ Проверь решение'),
        h('button', { onclick: async () => { await S.post('/api/practice/review_done', { child: S.child(), keys: d.keys, ok: true }); close(); S.aiBubble('Отлично, тему повторили!', ''); } }, '👍 Всё получилось'),
        h('button', { onclick: async () => { await S.post('/api/practice/review_done', { child: S.child(), keys: d.keys, ok: false }); close(); } }, '🔁 Ещё повторим')));
    say(d.say || 'Повторим.');
  }


  // ================================================================ ПРОЧИТАЙ МНЕ ПАРАГРАФ
  function narrateMenu(r) {
    const speed = h('select', {}, h('option', { value: '0.8' }, 'Медленно'), h('option', { value: '0.92', selected: 'selected' }, 'Обычно'), h('option', { value: '1.05' }, 'Быстрее'));
    body.append(h('div', { class: 'bigq small' }, '📚'),
      h('div', { class: 'score' }, 'Положи учебник под камеру так, чтобы был виден параграф. Джарвис прочитает его вслух, потом задаст вопросы и попросит пересказать.'),
      h('div', { class: 'ctl' }, h('label', {}, 'Темп ', speed)),
      h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: async () => {
        body.innerHTML = ''; body.append(h('div', { class: 'score' }, 'Фотографирую и читаю страницу…'));
        let blob, d;
        try { blob = await S.grabBlob(); } catch (e) { return err(e.message); }
        try {
          d = await S.api(`/api/practice/narrate/new?child=${encodeURIComponent(S.child())}`, { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: blob });
        } catch (e) { return err(e.message); }
        if (!live(r)) return;
        if (d.error) return err(d.error);
        if (!d.text) { body.innerHTML = ''; const t = d.advice || 'Не вижу текста параграфа. Положи учебник ровнее, чтобы страница была целиком.'; err(t); say(t); body.append(h('div', { class: 'ctl' }, h('button', { onclick: () => open('Параграф', narrateMenu) }, 'Попробовать ещё раз'))); return; }
        narrate(d, parseFloat(speed.value), r);
      } }, '📷 Сфотографировать страницу')));
  }
  async function narrate(d, rate, r) {
    body.innerHTML = '';
    const sents = d.sentences || [d.text];
    const box = h('div', { class: 'readtext' });
    const spans = sents.map((t) => { const s = h('span', {}, t + ' '); box.appendChild(s); return s; });
    let cur = 0, paused = false, waiter = null, jump = null, stopRead = false;
    const go = () => { if (waiter) { const w = waiter; waiter = null; w(); } };
    const pauseBtn = h('button', { onclick: () => { paused = !paused; pauseBtn.textContent = paused ? '▶ Дальше' : '⏸ Пауза'; if (paused) { jump = cur; hush(); } else go(); } }, '⏸ Пауза');
    const ctl = h('div', { class: 'ctl' },
      h('button', { onclick: () => { jump = Math.max(0, cur - 1); hush(); if (paused) { paused = false; pauseBtn.textContent = '⏸ Пауза'; go(); } } }, '⏮ Назад'),
      pauseBtn,
      h('button', { onclick: () => { rate = Math.max(0.6, rate - 0.12); } }, '🐢 Медленнее'),
      h('button', { class: 'primary', onclick: () => { stopRead = true; hush(); go(); } }, '⏭ К вопросам'));
    body.append(h('div', { class: 'score' }, (d.title || 'Параграф') + (d.from_book ? ' · текст из учебника' : '')), box, ctl);
    spans.forEach((s, i) => s.onclick = () => { jump = i; hush(); if (paused) { paused = false; pauseBtn.textContent = '⏸ Пауза'; go(); } });
    await say('Слушай внимательно. Потом я задам вопросы.');
    for (let i = 0; i < sents.length && !stopRead; i++) {
      if (!live(r)) return;
      while (paused && !stopRead) { await new Promise((res) => { waiter = res; }); if (!live(r)) return; }
      if (stopRead) break;
      cur = i;
      spans.forEach((s, k) => s.className = k === i ? 'cur' : k < i ? 'past' : '');
      spans[i].scrollIntoView({ block: 'center', behavior: 'smooth' });
      await say(sents[i], rate);
      if (jump !== null) { i = jump - 1; jump = null; continue; }
      await sleep(250);
    }
    if (!live(r)) return;
    spans.forEach((s) => s.className = '');
    ctl.remove();
    askQuestions(d, rate, r);
  }
  async function askQuestions(d, rate, r) {
    const qs = d.questions || [];
    const answers = [];
    for (let i = 0; i < qs.length; i++) {
      if (!live(r)) return;
      body.innerHTML = '';
      const ans = h('div', { class: 'retell' }, '…');
      const input = h('input', { type: 'text', placeholder: 'или напиши ответ', autocomplete: 'off' });
      const got = await new Promise(async (res) => {
        const done = (t) => { window.modeHeard = null; res((t || '').trim()); };
        window.modeHeard = (t) => { ans.textContent = t; setTimeout(() => done(t), 700); };
        body.append(h('div', { class: 'score' }, `Вопрос ${i + 1} из ${qs.length}`), h('div', { class: 'bigq small', style: 'font-size:30px' }, qs[i]), ans,
          h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => { ans.textContent = '🎤 слушаю…'; listen(); } }, '🎤 Ответить'),
            h('button', { onclick: async () => { await say(qs[i], rate); } }, '🔊 Повтори вопрос'),
            h('button', { onclick: () => done('') }, 'Не знаю')),
          h('div', { class: 'field' }, input, h('button', { onclick: () => input.value.trim() && done(input.value) }, 'OK')));
        await say(qs[i], rate);
        if (live(r) && A && window.modeHeard) { ans.textContent = '🎤 слушаю…'; listen(); }
      });
      answers.push(got);
    }
    if (!live(r)) return;
    retell(d, answers, r);
  }
  async function retell(d, answers, r) {
    body.innerHTML = '';
    const out = h('div', { class: 'retell' }, '');
    let done = '', partial = '', on = false;
    const show = () => { out.textContent = (done + ' ' + partial).trim() || '…'; };
    window.onReadPartial = (t) => { partial = t; show(); };
    window.onReadResult = (t) => { done += ' ' + t; partial = ''; show(); };
    window.onReadError = (m) => err('Микрофон: ' + m);
    const typed = h('textarea', { rows: 3, placeholder: 'или напиши пересказ', style: 'font:inherit;background:#081521;color:var(--txt);border:1px solid var(--line);border-radius:10px;padding:10px' });
    const finish = async (skip) => {
      if (on) { try { A.readStop(); } catch (e) {} await sleep(700); on = false; }
      const text = skip ? '' : ((done + ' ' + partial).trim() || typed.value.trim());
      body.innerHTML = ''; body.append(h('div', { class: 'score' }, 'Смотрю ответы…'));
      let c;
      try { c = await S.post('/api/practice/narrate/check', { child: S.child(), id: d.id, answers, retell: text }); } catch (e) { return err(e.message); }
      if (!live(r)) return;
      body.innerHTML = '';
      if (c.error) return err(c.error);
      const res = h('div', { class: 'res' }, h('div', { class: 'ok' }, `Вопросы: ${c.score || ''} · пересказ: ${c.retell || '—'}`));
      (c.answers || []).forEach((a) => res.append(h('div', { class: a.status === 'верно' ? 'ok' : 'bad' }, `${a.n}. ${(d.questions || [])[a.n - 1] || ''} — ${a.status}${a.hint ? '. ' + a.hint : ''}`)));
      if ((c.missed || []).length) res.append(h('div', { class: 'bad' }, 'В пересказе не было: ' + c.missed.join('; ')));
      body.append(res, h('div', { class: 'ctl' },
        h('button', { class: 'primary', onclick: () => narrate(d, 0.92, r) }, '🔁 Послушать ещё раз'),
        h('button', { onclick: () => open('Параграф', narrateMenu) }, '📚 Другой параграф')));
      say(c.say || '');
    };
    const startBtn = h('button', { class: 'primary', onclick: () => {
      if (!A || !A.readStart) { typed.focus(); return; }
      const e = A.readStart(); if (e) { err(e); return; }
      on = true; done = ''; partial = ''; show(); startBtn.hidden = true; stopBtn.hidden = false;
    } }, '🎤 Начать пересказ');
    const stopBtn = h('button', { class: 'primary', hidden: 'hidden', onclick: () => finish(false) }, '⏹ Закончил');
    body.append(h('div', { class: 'bigq small', style: 'font-size:30px' }, 'А теперь перескажи коротко, своими словами'),
      out, h('div', { class: 'ctl' }, startBtn, stopBtn, h('button', { onclick: () => finish(false) }, 'Готово (написал)'), h('button', { onclick: () => finish(true) }, 'Пропустить')), typed);
    await say('А теперь перескажи коротко, своими словами. Нажми «Начать пересказ».');
  }

  const MODES = {
    drill: ['Тренажёр', drillMenu], dict: ['Диктант', dictMenu], read: ['Чтение вслух', readMenu],
    test: ['Пробная проверочная', testMenu], eng: ['English', (r) => (window.ENGLISH ? window.ENGLISH.home(r) : engMenu(r))],
    review: ['Повторение ошибок', review],
    narrate: ['Прочитай мне параграф', narrateMenu],
  };
  window.MODE = { open, close, h, say, hush, sleep, listen, live, choice, err, body, heard: () => heardAll, isLive: live, cur: () => run };
  document.querySelectorAll('[data-mode]').forEach((b) => b.onclick = () => { const m = MODES[b.dataset.mode]; open(m[0], m[1]); });
})();
