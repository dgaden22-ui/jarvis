/* Джарвис · Учёба — живой разговор (Gemini Live), 05.12.2026.
   Начинается сам, когда выбран ребёнок и приложение на экране; заканчивается по «Закончить», после долгой тишины,
   при лимите или когда планшет убрали. Во время тренажёров — пауза (микрофон нужен им). Реплики — в чате. */
'use strict';
(function () {
  const $ = (s) => document.querySelector(s);
  const A = window.Android || null;
  const S = window.ST;
  const L = { state: 'off', cfg: null, youEl: null, himEl: null, stoppedByKid: false, lastAct: 0, failUntil: 0 };
  window.LIVE = L;
  const can = () => !!(A && A.liveStart && L.cfg && L.cfg.on);
  L.on = () => L.state === 'on' || L.state === 'connecting' || L.state === 'ending';
  L.paused = false;

  // тихий режим: Джарвис молчит, пока не позовут «Джарвис» или касанием шара (06.12.2026)
  L.quietOn = false;
  function qbtn() {
    const q = $('#quietBtn');
    if (!q) return;
    q.hidden = !(L.state === 'on' && !L.english);
    q.classList.toggle('on', L.quietOn || L.readingOn);
    q.textContent = L.readingOn ? '✅ Я дочитал' : L.quietOn ? '🔔 Позвать Джарвиса' : '✍ Я пишу';
  }
  const sorb = (m) => S.orb(L.quietOn || L.readingOn ? 'quiet' : m);

  function btn() {
    qbtn();
    const b = $('#liveBtn');
    if (!b) return;
    b.hidden = !can();
    const t = { off: '🗣 Поговорить', connecting: '⏳ Подключаюсь…', on: '⏹ Закончить', ending: '👋 Прощаемся…' }[L.state];
    b.textContent = L.paused && L.state === 'on' ? '⏸ Пауза' : t;
    b.classList.toggle('on', L.state === 'on');
  }

  L.start = (why) => {
    if (!can() || L.on() || !S.child()) return;
    if (Date.now() < L.failUntil) return;
    const err = A.liveStart(String(S.child()));
    if (err) { S.add('err', err); return; }
    L.state = 'connecting'; L.paused = false; btn();
    S.status('подключаю живой разговор…');
  };
  /** Разговор по-английски на уроке: отдельный короткий разговор (общий на это время закрывается). */
  L.startEnglish = (unit) => {
    if (!A || !A.liveStart || !S.child()) return 'нет живого разговора';
    if (L.on()) { A.liveStop(); }
    L.paused = false;
    const err = A.liveStart(String(S.child()) + '&mode=english&unit=' + unit);
    if (err) return err;
    L.state = 'connecting'; L.english = true; btn();
    return '';
  };
  L.stop = () => { if (A && A.liveStop) A.liveStop(); L.state = 'off'; btn(); S.orb(''); };
  L.end = () => {
    if (L.state !== 'on') return L.stop();
    L.stoppedByKid = true;
    A.liveSend(JSON.stringify({ type: 'end', why: 'ребёнок нажал «Закончить»' }));
    L.state = 'ending'; btn();
  };
  L.say = (t) => {
    if (L.quiet) { L.quiet = false; return; }       // ответ на вызов из разговора — Джарвис сам перескажет
    if (L.state === 'on' && !L.paused && t) A.liveSend(JSON.stringify({ type: 'say', text: t }));
  };
  L.event = (t) => { if (L.state === 'on' && t) A.liveSend(JSON.stringify({ type: 'event', text: t })); };
  // кнопки «Объясни мне» и «Викторина»: разговор идёт — сразу; нет — включаем и просим, когда подключится (06.12.2026)
  L.ask = (t) => {
    if (L.state === 'on') { if (L.quietOn && A.liveWake) A.liveWake('button'); L.event(t); return; }
    L.pending = t; L.stoppedByKid = false; L.failUntil = 0; L.start('кнопка');
  };
  L.activity = () => {
    if (L.state !== 'on' || Date.now() - L.lastAct < 15000) return;
    L.lastAct = Date.now();
    A.liveSend('{"type":"activity"}');
  };
  L.pause = (on) => {
    if (!L.on() || L.paused === on) return;
    L.paused = on;
    A.livePause(on);
    btn();
  };

  function bubble(cls, text, key) {
    if (!L[key]) {
      L[key] = S.add(cls, '', true) || null;
      if (!L[key]) { const d = document.createElement('div'); d.className = 'msg ' + cls; $('#chat').appendChild(d); L[key] = d; }
    }
    L[key].textContent += text;
    L[key].scrollIntoView({ block: 'end' });
  }

  window.onLive = (raw) => {
    let m; try { m = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch (e) { return; }
    if (m.type === 'award' && window.onAwards) window.onAwards(m.awards || []);
    if (window.LIVE_HOOK) {                       // разговор по-английски на экране урока
      if (m.type === 'ready') { L.state = 'on'; btn(); }
      if (m.type === 'bye') { L.state = 'off'; L.paused = false; L.english = false; btn(); }
      if (m.type === 'ending') { L.state = 'ending'; btn(); }
      window.LIVE_HOOK(m);
      return;
    }
    switch (m.type) {
      case 'ready':
        L.state = 'on'; btn(); S.status('живой разговор — просто говори'); S.orb('listen');
        if (L.pending) { const t = L.pending; L.pending = ''; setTimeout(() => L.event(t), 2500); }
        break;
      case 'you': bubble('me', m.text, 'youEl'); break;
      case 'him': bubble('ai live', m.text, 'himEl'); sorb('talk'); break;
      case 'interrupted': sorb('listen'); break;
      case 'turn': L.youEl = null; L.himEl = null; sorb('listen'); break;
      case 'quiet':
        L.quietOn = !!m.on; qbtn();
        if (m.on) {
          setTimeout(() => { if (L.quietOn) S.orb('quiet'); }, Math.max(0, m.ack_ms || 0));
          S.status(m.kind === 'write' ? 'пиши спокойно — позови «Джарвис», когда нужно' : 'думай спокойно — позови «Джарвис», когда будешь готов');
        } else {
          S.orb('listen');
          S.status(m.by === 'nudge' ? 'Джарвис спрашивает, как дела' : 'живой разговор — просто говори');
        }
        break;
      case 'reading':                              // «Слушаю чтение» (07.12.2026): Джарвис молча слушает до «всё»
        L.readingOn = !!m.on; qbtn();
        if (m.on) { S.orb('quiet'); S.status('слушаю — читай спокойно, скажи «всё», когда закончишь'); }
        else { S.orb('listen'); S.status('живой разговор — просто говори'); }
        break;
      case 'tool': S.status({ look_at_page: 'смотрю на страницу…', check_work: 'проверяю…', give_hint: 'думаю над подсказкой…',
        explain_task: 'готовлю объяснение…' }[m.name] || 'секунду…'); break;
      case 'cmd': cmd(m); break;
      case 'ending': L.state = 'ending'; btn(); break;
      case 'error':
        S.add('err', m.text || 'Живой разговор прервался');
        if (L.state === 'connecting') L.failUntil = Date.now() + 60000;
        break;
      case 'bye':
        L.state = 'off'; L.paused = false; L.quietOn = false; L.readingOn = false; L.youEl = L.himEl = null; btn(); S.orb(''); S.status('');
        break;
    }
  };

  function cmd(m) {
    const fail = (kind, text) => { S.add('err', text); A.liveSend(JSON.stringify({ type: 'tool_fail', kind, text })); };
    if (m.cmd === 'look') return S.takeShot().catch((e) => fail('shot', e.message));
    if (m.cmd === 'check' && A.camReady && !A.camReady()) return fail('chat', 'Камера не подключена или ещё не готова.');
    if (m.cmd === 'check' || m.cmd === 'hint' || m.cmd === 'explain') {
      L.quiet = true;
      if (m.cmd === 'explain') return S.post('/api/chat', { child: S.child(), text: '', action: 'explain' })
        .then((d) => S.aiBubble(d.say, d.show, d.visual)).catch((e) => S.add('err', e.message));
      return S.act(m.cmd);
    }
    if (m.cmd === 'mode' && m.mode === 'poem') { if (window.POEM) window.POEM.open(); return; }
    if (m.cmd === 'mode') {
      const map = { mult: 'drill', mental: 'drill', words: 'drill', english: 'eng', dictation: 'dict', reading: 'read',
        narrate: 'narrate', test: 'test', review: 'review' };
      const b = document.querySelector(`[data-mode="${map[m.mode] || m.mode}"]`);
      if (!b) return;
      b.click();
      const sub = { mult: 'Таблица умножения', mental: 'Устный счёт', words: 'Словарные слова' }[m.mode];
      if (sub) setTimeout(() => { const x = [...document.querySelectorAll('#modeBody .pick button')].find((e) => e.textContent.includes(sub)); if (x) x.click(); }, 150);
      return;
    }
    if (m.cmd === 'book') {                       // задание из учебника — без фото (06.12.2026)
      const esc = (t) => String(t || '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
      const tok = new URLSearchParams(location.search).get('t') || '';
      const img = m.img ? `<img class="bookpg" src="/api/book/page?book=${encodeURIComponent(m.book)}&n=${m.page_index}&t=${encodeURIComponent(tok)}" alt="страница">` : '';
      S.add('ai', `<b>📘 ${esc(m.title)} · стр. ${esc(m.printed || m.page_index)}</b>` +
        (m.task ? `<div class="booktask">${m.num ? '№ ' + esc(m.num) + ' ' : ''}${esc(m.task)}</div>` : '') + img);
      return;
    }
    if (m.cmd === 'quiz') { S.add('ai', `<b>🌙 Вечерняя викторина${m.title ? ': ' + String(m.title).replace(/[<>&]/g, '') : ''}</b> — ${m.n || 5} вопросов, отвечай голосом.`); return; }
    if (m.cmd === 'plan') { const b = $('#planBtn'); if (b) b.click(); return; }
    if (m.cmd === 'plan_refresh') { window.dispatchEvent(new Event('st:child')); if (m.awards && window.onAwards) window.onAwards(m.awards); }
  }

  // тренажёры и чтение — пауза; вернулся — продолжаем и сообщаем Джарвису
  window.addEventListener('mode:open', (e) => { if (L.on()) { L.pause(true); } });
  window.addEventListener('mode:close', (e) => {
    window.LIVE_HOOK = null;
    if (L.english) { L.english = false; L.stop(); }
    if (L.enroll) { L.enroll = false; L.stop(); }
    if (!L.on()) { L.stoppedByKid = false; setTimeout(auto, 800); return; }
    L.pause(false);
    L.event(`Ребёнок закончил режим «${(e.detail && e.detail.title) || 'тренажёр'}» и вернулся к разговору`);
  });

  // любая кнопка — активность (чтобы не закончить занятие «по тишине»)
  document.addEventListener('click', () => L.activity(), true);

  $('#explainBtn') && ($('#explainBtn').onclick = () => L.ask('Режим «Объясни мне»: ребёнок хочет сам объяснить тебе тему. Спроси, какую тему он объяснит (если не сказал), и будь учеником.'));
  $('#quizBtn') && ($('#quizBtn').onclick = () => L.ask('Ребёнок нажал «Вечерняя викторина» — вызови evening_quiz и начни.'));
  $('#quietBtn') && ($('#quietBtn').onclick = () => {
    if (L.state !== 'on') return;
    if (L.readingOn) { A.liveSend(JSON.stringify({ type: 'quiet', on: false, by: 'button' })); return; }
    if (L.quietOn) { if (A.liveWake) A.liveWake('button'); else A.liveSend(JSON.stringify({ type: 'quiet', on: false, by: 'button' })); }
    else A.liveSend(JSON.stringify({ type: 'quiet', on: true, kind: 'write' }));
  });
  $('#liveBtn') && ($('#liveBtn').onclick = () => { if (L.on()) L.end(); else { L.stoppedByKid = false; L.failUntil = 0; L.start('кнопка'); } });

  async function loadCfg() {
    try { const st = await S.api('/api/state'); L.cfg = st.live || null; } catch (e) { return; }
    btn();
    auto();
  }
  function auto() {
    if (!can() || !L.cfg.auto || L.on() || L.stoppedByKid || document.hidden || !S.child()) return;
    setTimeout(() => { if (!document.hidden && !L.on()) L.start('авто'); }, 1500);
  }
  window.addEventListener('st:child', () => {
    if (L.on()) { L.stop(); setTimeout(auto, 1500); } else auto();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { if (L.on()) { L.state = 'off'; btn(); } }   // приложение само закрыло разговор
    else { L.stoppedByKid = false; auto(); }
  });
  setTimeout(loadCfg, 800);
  setInterval(() => { if (!L.on()) loadCfg(); }, 120000);
})();
