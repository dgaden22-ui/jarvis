/* Джарвис · Учёба — экран репетитора на планшете.
   Открывается в приложении (WebView), которое даёт мост window.Android:
     shot() → JPEG base64 с камеры ("" — камеры нет), listen() → потом window.onHeard(text) / window.onListenEnd(err),
     speak(text), stopSpeak(). В обычном браузере — выбор фото из галереи и голос браузера. */
'use strict';
const $ = (s) => document.querySelector(s);
const A = window.Android || null;
const qs = new URLSearchParams(location.search);
let TOKEN = qs.get('t') || localStorage.getItem('st_token') || '';
if (qs.get('t')) localStorage.setItem('st_token', TOKEN);
let CHILD = localStorage.getItem('st_child') || '';
let KIDS = [];
let busy = false;

// ---------------------------------------------------------------- связь с ПК
async function api(path, opts = {}) {
  const headers = Object.assign({'X-Token': TOKEN}, opts.headers || {});
  let r;
  try {
    r = await fetch(path, Object.assign({}, opts, {headers}));
  } catch (e) {
    throw new Error('Нет связи с компьютером. Проверь, что окно «Учёба» на компьютере открыто.');
  }
  const d = await r.json().catch(() => ({}));
  if (r.status === 401) throw new Error('Планшет не подключён к этому компьютеру — нужно ввести код заново.');
  if (!r.ok && d.error) throw new Error(d.error);
  const aw = (d.awards || []).concat(d.award ? [d.award] : []).filter(Boolean);
  if (aw.length && window.onAwards) setTimeout(() => window.onAwards(aw), 50);
  return d;
}
const post = (path, body) => api(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});

// ---------------------------------------------------------------- шар и статус
function orb(mode) {
  $('#orb').className = 'orb' + (mode ? ' ' + mode : '');
  if (A && A.orbState) { try { A.orbState(mode || ''); } catch (e) {} }   // большой шар справа (приложение 0.14+)
}
function status(t) { $('#status').textContent = t; }

// ---------------------------------------------------------------- сообщения
function add(cls, html, scroll = true) {
  const d = document.createElement('div');
  d.className = 'msg ' + cls;
  if (typeof html === 'string') d.textContent = html; else d.appendChild(html);
  $('#chat').appendChild(d);
  if (scroll) d.scrollIntoView({behavior: 'smooth', block: 'end'});
  return d;
}
function aiBubble(say, show, visual) {
  const f = document.createElement('div');
  const s = document.createElement('div'); s.className = 'say'; s.textContent = say || '';
  f.appendChild(s);
  if (show) { const w = document.createElement('div'); w.className = 'show'; w.textContent = show; f.appendChild(w); }
  const v = window.renderVisuals && window.renderVisuals(visual);
  if (v) f.appendChild(v);
  return add('ai', f);
}
function shotBubble(r) {
  const f = document.createElement('details');
  const sm = document.createElement('summary');
  const tasks = (r.tasks || []).map(t => '№' + t.num).join(', ');
  sm.textContent = '📷 ' + [r.subject, r.page ? 'стр. ' + r.page : '', tasks].filter(Boolean).join(' · ') +
    (r.quality && r.quality !== 'хорошо' ? '  (видно ' + r.quality + ')' : '');
  f.appendChild(sm);
  const body = document.createElement('div');
  body.textContent = (r.tasks || []).map(t => '№' + t.num + ': ' + t.text).join('\n') +
    (r.work ? '\n\nВ тетради:\n' + r.work : '') + (r.advice ? '\n\n' + r.advice : '');
  f.appendChild(body);
  return add('shot', f);
}

// ---------------------------------------------------------------- голос
// Голос: русский — Silero с компьютера (как у основного Джарвиса), если включён; иначе — голос планшета.
let VOICE = 'android', audioEl = null, vid = 0;
const pending = {};                       // id → [текст, темп] — чтобы при сбое сказать голосом планшета
function localSay(t, rate, lang, id) {
  if (A && A.say) { A.say(t, rate, lang, id || ''); return; }
  if (A && A.speak) { A.speak(t); if (id && window.onSpeakDone) setTimeout(() => window.onSpeakDone(id), 900 + t.length * 70 / rate); return; }
  try {
    const u = new SpeechSynthesisUtterance(t); u.lang = lang; u.rate = rate;
    u.onend = () => { if (id && window.onSpeakDone) window.onSpeakDone(id); };
    speechSynthesis.cancel(); speechSynthesis.speak(u);
  } catch (e) { if (id && window.onSpeakDone) window.onSpeakDone(id); }
}
window.onPlayError = (id) => { const p = pending[id]; delete pending[id]; if (p) localSay(p[0], p[1], 'ru-RU', id); };
function sayText(t, rate = 1, lang = 'ru-RU', id = '') {
  if (!t) { if (id && window.onSpeakDone) window.onSpeakDone(id); return; }
  if (VOICE !== 'silero' || !lang.startsWith('ru')) return localSay(t, rate, lang, id);
  id = id || ('v' + (++vid));
  pending[id] = [t, rate];
  const url = `/api/tts?t=${encodeURIComponent(TOKEN)}&rate=${rate}&text=${encodeURIComponent(t)}`;
  if (A && A.playAudio) { A.playAudio(location.origin + url, id); return; }
  try {
    if (audioEl) audioEl.pause();
    audioEl = new Audio(url);
    audioEl.onended = () => { delete pending[id]; if (window.onSpeakDone) window.onSpeakDone(id); };
    audioEl.onerror = () => window.onPlayError(id);
    audioEl.play().catch(() => window.onPlayError(id));
  } catch (e) { window.onPlayError(id); }
}
function speak(t) {
  if (!t) return;
  if (window.LIVE && window.LIVE.on() && !window.LIVE.paused) { window.LIVE.say(t); return; }
  orb('talk');
  const id = 'sp' + (++vid);
  sayText(t, 1, 'ru-RU', id);
  setTimeout(() => { if ($('#orb').className === 'orb talk') orb(''); }, Math.min(20000, 1500 + t.length * 80));
}
function stopSpeak() {
  try { if (audioEl) audioEl.pause(); } catch (e) {}
  try { A ? A.stopSpeak() : speechSynthesis.cancel(); } catch (e) {}
}

window.onHeard = (text) => {
  $('#micBtn').classList.remove('on'); orb('');
  text = (text || '').trim();
  if (!text) return;
  if (window.modeHeard) return window.modeHeard(text);
  const low = text.toLowerCase();
  if (/^(посмотри|глянь|смотри)/.test(low)) return act('look', text);
  if (/^(проверь|проверяй)/.test(low)) return act('check', text);
  if (/^(подскажи|подсказк)/.test(low)) return act('hint', text);
  send(text);
};
window.onListenEnd = (err) => {
  $('#micBtn').classList.remove('on'); orb('');
  if (err) add('err', err);
};
function listen() {
  if (window.LIVE && window.LIVE.on()) { status('живой разговор — просто говори'); return; }
  if (window.LIVE && A && A.liveStart && window.LIVE.cfg && window.LIVE.cfg.on && CHILD) { window.LIVE.start('голос'); return; }
  stopSpeak();
  if (!A || !A.listen) { add('err', 'Голос работает в приложении на планшете. Здесь — напиши вопрос.'); return; }
  $('#micBtn').classList.add('on'); orb('listen');
  A.listen();
}

// ---------------------------------------------------------------- камера
function b64ToBlob(b64) {
  const bin = atob(b64); const u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return new Blob([u], {type: 'image/jpeg'});
}
function pickPhoto() {          // запасной путь в обычном браузере
  return new Promise((res) => {
    const i = document.createElement('input'); i.type = 'file'; i.accept = 'image/*'; i.capture = 'environment';
    i.onchange = () => res(i.files[0] || null); i.click();
  });
}
async function grabBlob() {
  let blob = null;
  if (A && A.shot) {
    const b64 = A.shot();
    if (!b64) throw new Error('Камера не подключена или ещё не готова.');
    blob = b64ToBlob(b64);
  } else {
    blob = await pickPhoto();
    if (!blob) throw new Error('Фото не выбрано.');
  }
  return blob;
}
async function takeShot() {
  let blob = null;
  if (A && A.shot) {
    const b64 = A.shot();
    if (!b64) throw new Error('Камера не подключена или ещё не готова.');
    blob = b64ToBlob(b64);
  } else {
    blob = await pickPhoto();
    if (!blob) throw new Error('Фото не выбрано.');
  }
  status('читаю страницу…');
  const r = await api('/api/shot?child=' + encodeURIComponent(CHILD), {method: 'POST', headers: {'Content-Type': 'image/jpeg'}, body: blob});
  if (r.error && !r.kind) throw new Error(r.error);
  shotBubble(r);
  return r;
}

// ---------------------------------------------------------------- действия
async function act(kind, spoken) {
  if (busy) return;
  if (!CHILD) { openKids(); return; }
  stopSpeak();
  if (kind === 'new') {
    await post('/api/new_task', {child: CHILD}).catch(() => {});
    add('sys', '— новое задание —');
    return act('look');
  }
  busy = true; setButtons(false); orb('think');
  try {
    let action = kind, text = spoken || '';
    if (kind === 'look' || kind === 'check') {
      const r = await takeShot();
      if (r.quality === 'плохо' || r.kind === 'ничего не видно') {
        const t = r.advice || 'Плохо видно. Положи тетрадь под камеру и включи свет.';
        aiBubble(t, ''); speak(t); return;
      }
      if (kind === 'look') action = 'explain';
    }
    if (spoken) add('me', spoken);
    status('думаю…');
    const d = await post('/api/chat', {child: CHILD, text, action});
    if (d.error && !d.say) throw new Error(d.error);
    aiBubble(d.say, d.show, d.visual); speak(d.say);
  } catch (e) {
    add('err', e.message || String(e)); orb('');
  } finally {
    busy = false; setButtons(true); if ($('#orb').className === 'orb think') orb(''); refreshState();
  }
}
async function send(text) {
  text = (text ?? $('#text').value).trim();
  if (!text || busy) return;
  if (!CHILD) { openKids(); return; }
  $('#text').value = '';
  add('me', text);
  busy = true; setButtons(false); orb('think'); status('думаю…');
  try {
    const d = await post('/api/chat', {child: CHILD, text, action: ''});
    if (d.error && !d.say) throw new Error(d.error);
    aiBubble(d.say, d.show, d.visual); speak(d.say);
  } catch (e) { add('err', e.message); orb(''); }
  finally { busy = false; setButtons(true); if ($('#orb').className === 'orb think') orb(''); refreshState(); }
}
function setButtons(on) { document.querySelectorAll('#actions button').forEach(b => { if (b.id !== 'micBtn') b.disabled = !on; }); }

// ---------------------------------------------------------------- дети
function kidName() { const k = KIDS.find(k => String(k.id) === String(CHILD)); return k ? k.name + (k.grade ? ', ' + k.grade + ' кл.' : '') : 'Кто занимается?'; }
function openKids() {
  const list = $('#kidList'); list.innerHTML = '';
  KIDS.forEach(k => {
    const b = document.createElement('button'); b.className = 'kid';
    b.innerHTML = '<span></span><small></small>';
    b.firstChild.textContent = k.name; b.lastChild.textContent = (k.grade ? k.grade + ' класс' : '');
    b.onclick = () => { CHILD = String(k.id); localStorage.setItem('st_child', CHILD); $('#kidModal').hidden = true; loadSession(); };
    list.appendChild(b);
  });
  $('#kidAdd').open = KIDS.length === 0;
  $('#kidModal').hidden = false;
}
$('#kSave').onclick = async () => {
  const name = $('#kName').value.trim(); if (!name) return;
  try {
    const d = await post('/api/child', {id: $('#kSave').dataset.id || '', name, grade: $('#kGrade').value, books: $('#kBooks').value});
    $('#kSave').dataset.id = '';
    CHILD = String(d.child.id); localStorage.setItem('st_child', CHILD);
    await refreshState(); $('#kidModal').hidden = true; loadSession();
  } catch (e) { alert(e.message); }
};

// ---------------------------------------------------------------- состояние
async function refreshState() {
  try {
    const s = await api('/api/state');
    KIDS = s.children || [];
    VOICE = s.voice || 'android';
    $('#childBtn').textContent = kidName();
    status('готов' + (s.limit_rub ? ` · сегодня ${s.rub_today} ₽ из ${s.limit_rub}` : ''));
    $('#menuInfo').textContent = `Версия ${s.version} · ИИ: ${s.key} · расход сегодня ${s.rub_today} ₽, лимит ${s.limit_rub} ₽`;
    return s;
  } catch (e) { status(e.message); return null; }
}
async function loadSession() {
  $('#childBtn').textContent = kidName();
  window.dispatchEvent(new Event('st:child'));
  $('#chat').innerHTML = '';
  if (!CHILD) return;
  try {
    const s = await api('/api/session?child=' + encodeURIComponent(CHILD));
    for (const m of s.messages || []) {
      if (m.kind === 'shot') add('sys', '📷 снимок', false);
      else if (m.role === 'assistant') aiBubble(m.say || '', m.show || '', m.visual);
      else if (m.content && m.content.startsWith('[') && /^\[(Чтение|Диктант|Проверочная|Пробная|Повторение)/.test(m.content)) add('sys', m.content.split('\n')[0].slice(1, -1), false);
      else if (m.content && !m.content.startsWith('[')) add('me', m.content, false);
    }
    if (!(s.messages || []).length) aiBubble('Привет! Положи задание под камеру и нажми «Посмотри» — разберёмся вместе.', '');
    const c = $('#chat'); c.scrollTop = c.scrollHeight;
  } catch (e) { add('err', e.message); }
}

// ---------------------------------------------------------------- кнопки
document.querySelectorAll('[data-act]').forEach(b => b.onclick = () => act(b.dataset.act));
$('#micBtn').onclick = () => { if ($('#micBtn').classList.contains('on')) { try { A.stopListen(); } catch (e) {} return; } listen(); };
$('#sendBtn').onclick = () => send();
$('#text').addEventListener('keydown', e => { if (e.key === 'Enter') send(); });
$('#childBtn').onclick = openKids;
$('#menuBtn').onclick = () => { $('#reportOut').textContent = ''; $('#menuModal').hidden = false; refreshState(); };
$('#reportBtn').onclick = async () => {
  if (!CHILD) return;
  $('#reportOut').textContent = 'Собираю отчёт…';
  try { const d = await post('/api/report', {child: CHILD}); $('#reportOut').textContent = d.report; }
  catch (e) { $('#reportOut').textContent = e.message; }
};
$('#editKid').onclick = () => {
  const k = KIDS.find(k => String(k.id) === String(CHILD)); if (!k) return;
  $('#menuModal').hidden = true; openKids();
  $('#kidAdd').open = true; $('#kName').value = k.name; $('#kGrade').value = k.grade || ''; $('#kBooks').value = k.books || '';
  $('#kSave').dataset.id = k.id;
};
document.querySelectorAll('[data-close]').forEach(b => b.onclick = () => b.closest('.modal').hidden = true);

(async () => {
  const s = await refreshState();
  if (s) { if (!CHILD || !KIDS.find(k => String(k.id) === CHILD)) { CHILD = ''; openKids(); } else loadSession(); }
})();

// ---------------------------------------------------------------- для режимов (modes.js)
window.ST = {
  api, post, add, aiBubble, speak, stopSpeak, grabBlob, takeShot, orb, status, refreshState, sayText, act,
  child: () => CHILD, kid: () => KIDS.find(k => String(k.id) === String(CHILD)) || {},
  needKid: () => { if (!CHILD) { openKids(); return true; } return false; },
};
