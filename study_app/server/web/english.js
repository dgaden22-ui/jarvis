/* Джарвис · Учёба — курс английского (05.12.2026): карта уроков, урок (слова, «повтори», игры, фразы, грамматика,
   разговор с Джарвисом), повторение по графику, тесты, проверка уровня, «мои слова». */
'use strict';
(function () {
  const M = window.MODE, S = window.ST, A = window.Android || null;
  if (!M) return;
  const { h, say, sleep, body } = M;
  const kid = () => encodeURIComponent(S.child() || '');
  const en = (t, rate = 0.85) => say(t, rate, 'en-US');
  const shuffle = (a) => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  const norm = (t) => String(t || '').toLowerCase().replace(/[’`]/g, "'").replace(/[^a-z' ]+/g, ' ').replace(/\s+/g, ' ').trim();
  function lev(a, b) {
    const d = Array.from({ length: a.length + 1 }, (_, i) => [i]);
    for (let j = 1; j <= b.length; j++) d[0][j] = j;
    for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++)
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    return d[a.length][b.length];
  }
  /** Похоже ли сказанное на нужное слово/фразу (распознавание путает окончания — даём запас). */
  function sounds(target, heard) {
    const t = norm(target);
    const tol = t.length <= 3 ? 0 : t.length <= 6 ? 1 : 2;
    return heard.map(norm).some((x) => x === t || (' ' + x + ' ').includes(' ' + t + ' ') || lev(x, t) <= tol ||
      (t.includes(' ') && lev(x, t) <= Math.ceil(t.length * 0.2)));
  }
  let timer = null;
  function track(r) {                                     // время на английском — для цели «25 минут в день»
    clearInterval(timer);
    timer = setInterval(() => {
      if (!M.isLive(r)) return clearInterval(timer);
      if (!document.hidden) S.post('/api/english/time', { child: S.child(), sec: 30 }).catch(() => {});
    }, 30000);
  }
  const answer = (w, ok, kind) => S.post('/api/english/answer', { child: S.child(), en: w, ok, kind }).catch(() => {});
  const top = (title, i, n) => h('div', { class: 'en-top' }, h('b', {}, title), h('div', { class: 'bar' }, h('i', { style: `width:${Math.round(100 * i / Math.max(1, n))}%` })));
  const pic = (w) => h('div', { class: 'en-pic' + (/^[0-9]+$/.test(w.pic) ? ' num' : '') }, w.pic);

  // ================================================================ ГЛАВНАЯ
  async function home(r) {
    track(r);
    body.innerHTML = '';
    body.append(h('div', { class: 'score' }, 'Загружаю…'));
    let d;
    try { d = await S.api('/api/english/home?child=' + kid()); } catch (e) { return M.err(e.message); }
    if (!M.isLive(r)) return;
    body.innerHTML = '';
    const pct = Math.min(100, Math.round(100 * d.today_min / d.goal_min));
    body.append(h('div', { class: 'en-head' },
      h('div', { class: 'en-flag' }, '🇬🇧'),
      h('div', { class: 'en-hi' }, h('b', {}, d.track === 'kid' ? 'Английский с нуля' : 'Английский — начальный уровень'),
        h('div', { class: 'muted' }, `Выучено слов: ${d.learned} · учу: ${d.learning}` + (d.due ? ` · пора повторить: ${d.due}` : '')),
        h('div', { class: 'bar' }, h('i', { style: `width:${pct}%` })),
        h('div', { class: 'muted' }, `Сегодня ${Math.round(d.today_min)} из ${d.goal_min} минут` + (pct >= 100 ? ' — цель дня выполнена! 🎉' : '')))));
    const cur = d.units.find((u) => u.n === d.unit) || d.units[0];
    const acts = h('div', { class: 'en-acts' });
    if (d.placement) {
      acts.append(h('button', { class: 'primary big', onclick: () => placement(r) }, '🧭 Проверка уровня — 5 минут'),
        h('button', { onclick: () => lesson(1, r) }, 'Начать с первого урока'));
    } else {
      acts.append(h('button', { class: 'primary big', onclick: () => lesson(cur.n, r) }, `▶ Урок ${cur.n}: ${cur.title} ${cur.emoji}`));
    }
    if (d.due) acts.append(h('button', { onclick: () => review(r) }, `🔁 Повторить слова (${d.due})`));
    if (d.learned + d.learning >= 4) acts.append(h('button', { class: d.test_due ? 'hot' : '', onclick: () => test(r) }, d.test_due ? '📝 Пора тест!' : '📝 Тест'));
    if (window.LIVE && window.LIVE.cfg && window.LIVE.cfg.on && A && A.liveStart)
      acts.append(h('button', { onclick: () => talk(cur.n, r, () => home(r)) }, '🗣 Поговорить по-английски'));
    acts.append(h('button', { onclick: () => words(r) }, '📖 Мои слова'));
    body.append(acts);
    const map = h('div', { class: 'en-map' });
    d.units.forEach((u) => {
      const open = u.status !== 'locked';
      map.append(h('button', { class: 'en-unit ' + u.status, disabled: open ? null : 'disabled', onclick: () => open && lesson(u.n, r) },
        h('span', { class: 'e' }, u.emoji), h('small', {}, `${u.n}. ${u.title}`),
        h('span', { class: 'st' }, u.status === 'done' ? '★'.repeat(u.stars) + '☆'.repeat(3 - u.stars) : u.status === 'known' ? '✓ знает' : u.status === 'current' ? 'сейчас' : '')));
    });
    body.append(h('div', { class: 'score', style: 'text-align:left' }, 'Карта уроков'), map);
    if ((d.tests || []).length) body.append(h('div', { class: 'muted' }, 'Последние тесты: ' + d.tests.map((t) => `${t.ok}/${t.total}`).join(' · ')));
  }

  // ================================================================ ВОПРОСЫ (общие для урока, повторения и теста)
  // каждая функция показывает вопрос и возвращает true/false (с первой попытки ли верно)
  function pickQ(title, prompt, options, right, render, onShow) {
    return new Promise(async (res) => {
      let done = false;
      const grid = h('div', { class: 'en-grid' });
      options.forEach((o) => {
        const b = h('button', { class: 'en-opt', onclick: async () => {
          if (done) return; done = true;
          const ok = o === right;
          b.classList.add(ok ? 'ok' : 'bad');
          if (!ok) [...grid.children].forEach((x) => { if (x.dataset.v === right) x.classList.add('ok'); });
          if (ok) await en(['Great!', 'Yes!', 'Super!', 'Well done!'][Math.floor(Math.random() * 4)], 1);
          else { await say('Правильно так:'); await en(right); }
          await sleep(350); res(ok);
        } }, render(o));
        b.dataset.v = o;
        grid.append(b);
      });
      body.append(title, prompt, grid);
      if (onShow) await onShow();
    });
  }
  async function qListen(w, title) {                    // слушаю слово → выбираю картинку
    body.innerHTML = '';
    return pickQ(title, h('div', { class: 'en-ask' }, h('button', { class: 'en-say', onclick: () => en(w.en) }, '🔊'), 'Послушай и найди картинку'),
      shuffle(w.options), w.en, (o) => h('span', { class: 'en-big' }, (wordInfo[o] || {}).pic || o), () => en(w.en));
  }
  async function qRu(w, title) {                        // по-русски → выбрать английское
    body.innerHTML = '';
    return pickQ(title, h('div', { class: 'en-ask' }, pic(w), h('div', { class: 'en-ru' }, w.ru), 'Как это по-английски?'),
      shuffle(w.options), w.en, (o) => o);
  }
  async function qEn(w, title) {                        // английское → выбрать по-русски
    body.innerHTML = '';
    const ru = shuffle(w.options).map((o) => (wordInfo[o] || {}).ru || o);
    const right = w.ru;
    return pickQ(title, h('div', { class: 'en-ask' }, h('div', { class: 'en-word' }, w.en), h('button', { class: 'en-say', onclick: () => en(w.en) }, '🔊')),
      ru, right, (o) => o, () => en(w.en));
  }
  function qSpell(w, title) {                           // собрать слово из букв
    return new Promise(async (res) => {
      body.innerHTML = '';
      const target = w.en.toLowerCase();
      const letters = shuffle(target.replace(/ /g, '').split('').concat(shuffle('aeiorstn'.split('')).slice(0, 2)));
      let typed = '', tries = 0;
      const out = h('div', { class: 'en-spell' }, '…');
      const draw = () => { out.textContent = typed || '…'; };
      const tiles = h('div', { class: 'en-tiles' });
      letters.forEach((ch) => {
        const b = h('button', { onclick: () => { if (b.disabled) return; typed += ch; b.disabled = true; draw(); if (typed.replace(/ /g, '').length === target.replace(/ /g, '').length) check(); } }, ch);
        tiles.append(b);
      });
      const reset = () => { typed = ''; [...tiles.children].forEach((b) => (b.disabled = false)); draw(); };
      async function check() {
        const ok = typed === target.replace(/ /g, '');
        if (ok) { out.classList.add('ok'); await en('Great!', 1); await sleep(300); return res(tries === 0); }
        tries++;
        out.classList.add('bad');
        if (tries >= 2) { out.textContent = target; await say('Смотри, как пишется'); await en(w.en); await sleep(800); return res(false); }
        await say('Почти! Попробуй ещё раз.'); out.classList.remove('bad'); reset();
      }
      body.append(title, h('div', { class: 'en-ask' }, pic(w), h('div', { class: 'en-ru' }, w.ru), h('button', { class: 'en-say', onclick: () => en(w.en) }, '🔊')),
        out, tiles, h('div', { class: 'ctl' }, h('button', { onclick: reset }, '↺ Заново'), h('button', { onclick: () => { typed = typed.slice(0, -1); reset(); } }, '⌫')));
      await en(w.en);
    });
  }
  /** «Повтори за мной»: слушаем по-английски; две попытки, можно пропустить. true — сказал похоже. */
  function qRepeat(text, title, extra) {
    return new Promise(async (res) => {
      body.innerHTML = '';
      let tries = 0, done = false;
      const fb = h('div', { class: 'fb' });
      const fin = (ok) => { if (done) return; done = true; window.modeHeard = null; res(ok); };
      window.modeHeard = async (t) => {
        const heard = (M.heard() || []).concat([t]);
        if (sounds(text, heard)) { fb.textContent = '✅ ' + t; fb.className = 'fb ok'; await en(['Great!', 'Perfect!', 'Very good!'][tries % 3], 1); await sleep(300); return fin(true); }
        tries++;
        fb.textContent = `Я услышал: «${t || '—'}»`; fb.className = 'fb bad';
        if (tries >= 2) { await say('Хорошо, идём дальше. Послушай ещё раз:'); await en(text, 0.75); return fin(false); }
        await say('Почти! Послушай и повтори ещё раз.'); await en(text, 0.7);
        M.listen('en-US');
      };
      body.append(title, extra || '', h('div', { class: 'en-word' + (text.length > 16 ? ' long' : '') }, text),
        h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => M.listen('en-US') }, '🎤 Сказать'),
          h('button', { onclick: () => en(text, 0.7) }, '🔊 Ещё раз'), h('button', { onclick: () => fin(false) }, 'Пропустить')), fb);
      await en(text, 0.8);
      if (!done && A) M.listen('en-US');
    });
  }

  const wordInfo = {};                                    // en → {pic, ru} для подписей вариантов
  const remember = (list) => list.forEach((w) => { wordInfo[w.en] = w; Object.assign(wordInfo, w.opt || {}); });

  // ================================================================ УРОК
  async function lesson(n, r) {
    body.innerHTML = '';
    body.append(h('div', { class: 'score' }, 'Готовлю урок…'));
    let L;
    try { L = await S.api(`/api/english/lesson?child=${kid()}&unit=${n}`); } catch (e) { return M.err(e.message); }
    if (!M.isLive(r)) return;
    remember(L.words); remember(L.review || []);
    const kidT = L.track === 'kid';
    let ok = 0, all = 0;
    const steps = [];
    if ((L.review || []).length >= 3) L.review.forEach((w) => steps.push(['Разминка: вспомни слова', () => qRu(w, ''), w.en]));
    L.words.forEach((w) => steps.push(['Новые слова', () => intro(w)]));
    shuffle(L.words).forEach((w) => steps.push(['Найди картинку', () => qListen(w, ''), w.en]));
    shuffle(L.words).forEach((w) => steps.push(['Как это по-английски?', () => qRu(w, ''), w.en]));
    shuffle(L.words).filter((w) => !kidT || w.en.length <= 7).slice(0, kidT ? 4 : 6).forEach((w) => steps.push(['Собери слово', () => qSpell(w, ''), w.en]));
    L.phrases.forEach((p) => steps.push(['Фразы', () => qRepeat(p.en, '', h('div', { class: 'en-ru' }, p.ru))]));
    if (!kidT) L.phrases.forEach((p) => steps.push(['Собери предложение', () => build(p)]));
    if (L.grammar && L.grammar.rule) {
      steps.push(['Грамматика', () => rule(L.grammar)]);
      L.grammar.exercises.forEach((x) => steps.push(['Грамматика', () => gram(x)]));
    }
    async function intro(w) {                               // знакомство со словом: картинка, звук, повтори
      const got = await qRepeat(w.en, '', h('div', {}, pic(w), h('div', { class: 'en-ru' }, w.ru)));
      answer(w.en, got, 'intro');
      return got;
    }
    for (let i = 0; i < steps.length; i++) {
      if (!M.isLive(r)) return;
      const [name, fn, wordEn] = steps[i];
      const head = top(`Урок ${L.unit}: ${L.title} ${L.emoji} — ${name}`, i, steps.length);
      const res = await withHead(head, fn);
      if (res !== null && res !== undefined) {
        all++; if (res) ok++;
        if (wordEn) answer(wordEn, res, name);
      }
    }
    if (!M.isLive(r)) return;
    const score = all ? ok / all : 1;
    let done = {};
    try { done = await S.post('/api/english/lesson_done', { child: S.child(), unit: L.unit, score }); } catch (e) {}
    finish(L, score, done, r);
  }
  // шапку с прогрессом вставляем перед содержимым шага
  async function withHead(head, fn) {
    const obs = new MutationObserver(() => { if (body.firstChild !== head) body.prepend(head); });
    obs.observe(body, { childList: true });
    body.prepend(head);
    try { return await fn(); } finally { obs.disconnect(); }
  }
  async function build(p) {                                // собрать предложение из слов
    return new Promise(async (res) => {
      body.innerHTML = '';
      const words = p.en.replace(/[.!?]/g, '').split(' ');
      const right = words.join(' ');
      let got = [], tries = 0;
      const out = h('div', { class: 'en-spell small' }, '…');
      const tiles = h('div', { class: 'en-tiles words' });
      shuffle(words).forEach((wd) => {
        const b = h('button', { onclick: async () => {
          if (b.disabled) return; b.disabled = true; got.push(wd); out.textContent = got.join(' ');
          if (got.length === words.length) {
            if (got.join(' ') === right) { out.classList.add('ok'); await en(p.en, 0.85); return res(tries === 0); }
            tries++; out.classList.add('bad');
            if (tries >= 2) { out.textContent = p.en; await say('Вот так:'); await en(p.en, 0.8); await sleep(600); return res(false); }
            await say('Почти! Попробуй ещё раз.'); out.classList.remove('bad'); got = []; out.textContent = '…'; [...tiles.children].forEach((x) => (x.disabled = false));
          }
        } }, wd);
        tiles.append(b);
      });
      body.append(h('div', { class: 'en-ru' }, p.ru), out, tiles);
      await say('Собери предложение');
    });
  }
  async function rule(g) {
    return new Promise(async (res) => {
      body.innerHTML = '';
      body.append(h('div', { class: 'en-rule' }, g.rule),
        h('div', { class: 'en-ex' }, (g.examples || []).map((x) => h('div', {}, h('b', {}, x.en), ' — ', x.ru))),
        h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => res(null) }, 'Понятно, дальше')));
      await say(g.rule);
    });
  }
  async function gram(x) {
    body.innerHTML = '';
    const ok = await pickQ('', h('div', { class: 'en-ask' }, h('div', { class: 'en-word long' }, x.q)), shuffle(x.options), x.answer, (o) => o);
    if (!ok && x.why) { body.append(h('div', { class: 'fb bad' }, x.why)); await say(x.why); await sleep(600); }
    return ok;
  }
  async function finish(L, score, done, r) {
    body.innerHTML = '';
    const stars = done.stars || (score >= 0.9 ? 3 : score >= 0.7 ? 2 : 1);
    body.append(h('div', { class: 'en-done' }, h('div', { class: 'en-stars' }, '★'.repeat(stars) + '☆'.repeat(3 - stars)),
      h('b', {}, `Урок ${L.unit} «${L.title}» пройден!`), h('div', { class: 'muted' }, `Верно с первого раза: ${Math.round(score * 100)}%`),
      h('div', { class: 'en-learned' }, L.words.map((w) => h('span', {}, w.pic + ' ' + w.en)))));
    const acts = h('div', { class: 'en-acts' });
    if (window.LIVE && window.LIVE.cfg && window.LIVE.cfg.on && A && A.liveStart)
      acts.append(h('button', { class: 'primary big', onclick: () => talk(L.unit, r, () => home(r)) }, '🗣 Поговорить с Джарвисом по-английски (4 мин)'));
    acts.append(h('button', { onclick: () => home(r) }, 'К карте уроков'));
    body.append(acts);
    await say(stars === 3 ? 'Отлично! Три звезды!' : stars === 2 ? 'Хорошо! Две звезды.' : 'Урок пройден! Повторим слова в следующий раз.');
  }

  // ================================================================ ПОВТОРЕНИЕ, ТЕСТ, ПРОВЕРКА УРОВНЯ
  async function quiz(items, title, kind, r) {
    remember(items);
    let ok = 0; const wrong = [];
    for (let i = 0; i < items.length; i++) {
      if (!M.isLive(r)) return;
      const w = items[i];
      const t = w.kind || ['ru2en', 'listen', 'en2ru'][i % 3];
      const head = top(`${title} · ${i + 1} из ${items.length}`, i, items.length);
      const res = await withHead(head, () => (t === 'listen' ? qListen(w, '') : t === 'en2ru' ? qEn(w, '') : t === 'spell' ? qSpell(w, '') : qRu(w, '')));
      if (res) ok++; else wrong.push(w.en);
      if (kind !== 'placement') answer(w.en, res, kind);
    }
    return { ok, wrong };
  }
  async function review(r) {
    body.innerHTML = '';
    let d; try { d = await S.api('/api/english/review?child=' + kid()); } catch (e) { return M.err(e.message); }
    if (!d.items.length) { body.append(h('div', { class: 'score' }, 'Сегодня повторять нечего — молодец!')); return setTimeout(() => home(r), 1500); }
    const res = await quiz(d.items, 'Повторение', 'review', r);
    if (!res) return;
    await S.post('/api/english/test_done', { child: S.child(), ok: res.ok, total: d.items.length, wrong: res.wrong, kind: 'review' }).catch(() => {});
    result(`Повторил ${d.items.length} слов: верно ${res.ok}`, res.wrong, r);
  }
  async function test(r) {
    body.innerHTML = '';
    let d; try { d = await S.api('/api/english/test?child=' + kid()); } catch (e) { return M.err(e.message); }
    if (d.items.length < 4) { body.append(h('div', { class: 'score' }, 'Для теста нужно выучить хотя бы 4 слова.')); return; }
    await say('Тест по выученным словам. Отвечай сам, без подсказок!');
    const res = await quiz(d.items, 'Тест', 'test', r);
    if (!res) return;
    await S.post('/api/english/test_done', { child: S.child(), ok: res.ok, total: d.items.length, wrong: res.wrong, kind: 'test' }).catch(() => {});
    result(`Тест: ${res.ok} из ${d.items.length}`, res.wrong, r);
  }
  async function result(text, wrong, r) {
    body.innerHTML = '';
    body.append(h('div', { class: 'en-done' }, h('b', {}, text),
      wrong.length ? h('div', { class: 'muted' }, 'Ещё потренируем: ' + wrong.map((w) => `${(wordInfo[w] || {}).pic || ''} ${w} — ${(wordInfo[w] || {}).ru || ''}`).join(', ')) : h('div', {}, 'Без ошибок! 🎉')),
      h('div', { class: 'en-acts' }, h('button', { class: 'primary', onclick: () => home(r) }, 'К карте уроков')));
    await say(text.replace('Тест:', 'Тест готов:') + (wrong.length ? '' : '. Без ошибок!'));
  }
  async function placement(r) {
    body.innerHTML = '';
    let d; try { d = await S.api('/api/english/placement?child=' + kid()); } catch (e) { return M.err(e.message); }
    await say('Проверим, что ты уже знаешь. Если не знаешь слово — просто выбери наугад, это не оценка.');
    const per = {};
    let miss = 0;
    for (let i = 0; i < d.items.length; i++) {
      if (!M.isLive(r)) return;
      const w = d.items[i];
      remember([w]);
      const head = top(`Проверка уровня · ${i + 1} из ${d.items.length}`, i, d.items.length);
      const ok = await withHead(head, () => qRu(w, ''));
      per[w.unit] = (per[w.unit] || 0) + (ok ? 1 : 0);
      if (!ok) miss++;
      if (i % 2 === 1 && !per[w.unit] && w.unit > 1 && !per[w.unit - 1]) break;   // две темы подряд незнакомы — хватит
    }
    let res = {};
    try { res = await S.post('/api/english/placement_done', { child: S.child(), per_unit: per }); } catch (e) { return M.err(e.message); }
    body.innerHTML = '';
    body.append(h('div', { class: 'en-done' }, h('b', {}, res.known.length ? `Ты уже знаешь темы уроков 1–${res.known.length}!` : 'Начнём с самого начала!'),
      h('div', { class: 'muted' }, `Начинаем с урока ${res.start}. Знакомые слова будем иногда повторять.`)),
      h('div', { class: 'en-acts' }, h('button', { class: 'primary big', onclick: () => lesson(res.start, r) }, `▶ Урок ${res.start}`),
        h('button', { onclick: () => home(r) }, 'К карте уроков')));
    say(res.known.length ? `Отлично! Начнём с урока ${res.start}.` : 'Начнём с самого начала!');
  }

  // ================================================================ МОИ СЛОВА
  async function words(r) {
    body.innerHTML = '';
    let d; try { d = await S.api('/api/english/words?child=' + kid()); } catch (e) { return M.err(e.message); }
    if (!d.items.length) { body.append(h('div', { class: 'score' }, 'Пока нет слов — пройди первый урок!'), h('div', { class: 'en-acts' }, h('button', { onclick: () => home(r) }, 'Назад'))); return; }
    const box = h('div', { class: 'en-words' });
    d.items.forEach((w) => box.append(h('button', { class: 'en-w', onclick: () => en(w.en) },
      h('span', { class: 'p' }, w.pic), h('b', {}, w.en), h('small', {}, w.ru), h('span', { class: 'lv', title: 'насколько выучено' }, '●'.repeat(w.box) + '○'.repeat(5 - w.box)))));
    body.append(h('div', { class: 'score' }, `Мои слова: ${d.items.length}. Нажми на слово — услышишь, как оно звучит.`), box,
      h('div', { class: 'en-acts' }, h('button', { onclick: () => home(r) }, 'К карте уроков')));
  }

  // ================================================================ РАЗГОВОР С ДЖАРВИСОМ ПО-АНГЛИЙСКИ
  function talk(unit, r, after) {
    body.innerHTML = '';
    const log = h('div', { class: 'en-talk' });
    const st = h('div', { class: 'score' }, 'Подключаю Джарвиса…');
    let you = null, him = null, ended = false;
    const line = (cls, t, key) => { if (!key.el) { key.el = h('div', { class: 'msg ' + cls }); log.append(key.el); } key.el.textContent += t; key.el.scrollIntoView({ block: 'end' }); };
    const Y = {}, H = {};
    const stop = () => { if (ended) return; ended = true; window.LIVE_HOOK = null; if (A && A.liveSend) A.liveSend(JSON.stringify({ type: 'end', why: 'ребёнок нажал «Закончить»' })); };
    window.LIVE_HOOK = (m) => {
      if (!M.isLive(r)) return;
      if (m.type === 'ready') { st.textContent = '🎙 Говори по-английски! Джарвис слушает.'; S.orb('listen'); }
      else if (m.type === 'you') { line('me', m.text, Y); }
      else if (m.type === 'him') { line('ai live', m.text, H); S.orb('talk'); }
      else if (m.type === 'turn') { Y.el = null; H.el = null; S.orb('listen'); }
      else if (m.type === 'error') { st.textContent = '⚠ ' + (m.text || 'разговор прервался'); }
      else if (m.type === 'ending') { st.textContent = 'Прощаемся…'; }
      else if (m.type === 'bye') {
        window.LIVE_HOOK = null; S.orb('');
        st.textContent = 'Разговор закончен';
        body.append(h('div', { class: 'en-acts' }, h('button', { class: 'primary', onclick: after }, 'Дальше')));
      }
    };
    body.append(h('div', { class: 'en-top' }, h('b', {}, '🗣 Разговор по-английски')), st, log,
      h('div', { class: 'en-acts' }, h('button', { onclick: stop }, '⏹ Закончить')));
    const err = window.LIVE.startEnglish(unit);
    if (err) { window.LIVE_HOOK = null; st.textContent = '⚠ ' + err; body.append(h('div', { class: 'en-acts' }, h('button', { onclick: after }, 'Дальше'))); }
  }

  window.ENGLISH = { home };
})();
