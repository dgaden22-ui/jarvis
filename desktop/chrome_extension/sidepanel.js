// Боковая панель Джарвиса (1.3.0, 31.12.2026; 1.3.1 — заметная кнопка агента, подсказки, ввод не блокируется на время ответа).
// Вся работа — в background.js; здесь только вид и кнопки.
const $ = id => document.getElementById(id);
let mode = 'page', busy = false, pending = '', pageOk = true, skKey = '', lastSkMsg = '', confirmId = null;
const KIND = {page: 'о странице', summary: 'пересказ', task: 'задача агенту', free: '', tabs: 'вкладки', explain: 'что это',
  translate: 'перевод', note: 'в заметки', yougile: 'в YouGile', reply: 'черновик ответа', calendar: 'в календарь',
  kb_save: 'в знания', patient: 'запись пациента', calendar_add: 'в календарь', skill_run: 'умение'};
const PH = {page: 'Вопрос о странице…', free: 'Напишите Джарвису…', task: '🤖 Что сделать на этой странице? Например: «найди раздел доставки и открой его»',
  tabs: 'Что сравнить по всем вкладкам? (можно пусто)'};
// фразы-задания: в обычном режиме предложим отдать их агенту (одной кнопкой)
const TASK_RE = /^\s*(пожалуйста\s+)?(заполни|впиши|введи|нажми|кликни|найди\s+и|открой|перейди|зайди|выбери|отметь|поставь|добавь|закажи|оформи|скачай|сделай|запиши|авторизуйся|прокрути|закрой|удали|отправь|загрузи|сохрани|подпишись|купи|забронируй)/i;
const send = (m) => new Promise(r => chrome.runtime.sendMessage(m, x => r(x || {})));
const hhmm = ts => { const d = new Date(ts); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };

// ---------------------------------------------------------------- чат
function bubble(m) {
  $('empty').hidden = true;
  const d = document.createElement('div');
  d.className = 'm ' + (m.role === 'user' ? 'user' : 'jarvis') + (m.ok === false ? ' err' : '');
  const k = KIND[m.kind] || '';
  if (k) { const s = document.createElement('span'); s.className = 'k'; s.textContent = k + ' · ' + hhmm(m.ts); d.append(s); }
  d.append(document.createTextNode(m.text || ''));
  if (m.rid) d.dataset.rid = m.rid;
  $('chat').append(d);
  if (m.role === 'user') {             // «думаю…», пока не пришёл ответ на этот вопрос
    const w = document.createElement('div'); w.className = 'm jarvis wait'; w.textContent = 'Думаю…'; w.dataset.wait = m.rid || '';
    $('chat').append(w);
  } else {
    const w = m.rid && $('chat').querySelector(`[data-wait="${m.rid}"]`);
    if (w) { w.remove(); $('chat').append(d); }
  }
  $('chat').scrollTop = $('chat').scrollHeight;
}
async function loadChat() {
  const r = await send({t: 'chat_get'});
  $('chat').querySelectorAll('.m').forEach(x => x.remove());
  const chat = r.chat || [];
  $('empty').hidden = chat.length > 0;
  const answered = new Set(chat.filter(m => m.role !== 'user').map(m => m.rid));
  for (const m of chat) {
    bubble(m);
    if (m.role === 'user' && answered.has(m.rid) === false) {
      // ответ ещё не пришёл (или потерялся) — «думаю» оставляем только для последних 5 минут
      const w = $('chat').querySelector(`[data-wait="${m.rid}"]`);
      if (w && Date.now() - m.ts > 300000) w.remove();
    }
  }
  if (r.confirm) showConfirm(r.confirm);
}

// ---------------------------------------------------------------- «да / нет» агента (засчитывается только настоящий клик)
function showConfirm(c) {
  confirmId = c.id;
  $('cq').textContent = c.question || 'Продолжить?';
  $('cd').hidden = !c.details; $('cd').textContent = c.details || '';
  $('confirm').hidden = false;
  $('confirm').scrollIntoView({block: 'nearest'});
}
function answerConfirm(ev, yes) {
  if (!ev.isTrusted || !confirmId) return;
  send({t: 'confirm_answer', id: confirmId, yes});
  $('confirm').hidden = true; confirmId = null;
}
$('cyes').onclick = ev => answerConfirm(ev, true);
$('cno').onclick = ev => answerConfirm(ev, false);

// ---------------------------------------------------------------- события из фона
const port = chrome.runtime.connect({name: 'panel'});
port.onMessage.addListener(ev => {
  if (ev.t === 'chat') bubble(ev.msg);
  else if (ev.t === 'log') showLog(ev.log);
  else if (ev.t === 'confirm') showConfirm(ev);
  else if (ev.t === 'confirm_done' && ev.id === confirmId) { $('confirm').hidden = true; confirmId = null; }
});
function showLog(log) {
  const lines = (log || []).map(x => hhmm(x.ts) + ' ' + x.text);
  $('log').textContent = lines.length ? lines.join('\n') : 'Пока ничего.';
  $('steps').textContent = lines.slice(-8).join('\n');
  $('steps').scrollTop = $('steps').scrollHeight;
}

// ---------------------------------------------------------------- состояние (связь, агент, запись, умения)
function show(st) {
  document.body.classList.toggle('on', !!st.connected);
  $('hd').classList.toggle('on', !!st.connected);
  $('conn').textContent = st.connected ? 'на связи' : 'нет связи';
  $('err').hidden = !!st.connected;
  $('err').textContent = 'Нет связи с Джарвисом — он запущен на этом компьютере?' + (st.err ? '\n' + st.err : '');
  $('agent').hidden = !(st.connected && st.busy);
  $('step').textContent = 'Агент: ' + (st.step || 'работает…');
  for (const b of ['send', 'bSum', 'bTabs', 'recGo', 'mic', 'agentBtn', 'suggYes', 'suggNo']) $(b).disabled = !st.connected;
  showLog(st.log);
  const r = st.rec || {};
  $('recIdle').hidden = !!(r.on || r.done);
  $('recOn').hidden = !r.on;
  $('recDone').hidden = !r.done;
  if (r.on || r.done) $('recBox').open = true;
  $('recInfo').textContent = `Записываю: ${r.n || 0} шаг.` + (r.paused ? ` (на ${r.paused} не записываю — сайт закрыт)` : '');
  $('recDoneInfo').textContent = `Записано шагов: ${r.n || 0}. Назовите умение — потом его можно запустить кнопкой ▶ или сказать Джарвису «сделай, как я записал …».`;
  if (st.skillsMsg && st.skillsMsg !== lastSkMsg) { lastSkMsg = st.skillsMsg; $('skMsg').hidden = false; $('skMsg').textContent = st.skillsMsg; }
  const sk = st.skills || [];
  const key = JSON.stringify(sk.map(x => x.name));
  if (key !== skKey) {
    skKey = key;
    $('skList').textContent = '';
    for (const x of sk) {
      const d = document.createElement('div'); d.className = 'sk';
      const n = document.createElement('span'); n.textContent = `${x.name} (${x.steps} шаг.)`; n.title = x.name;
      const go = document.createElement('button'); go.textContent = '▶'; go.title = 'Агент повторит это умение (текст из поля ввода — дополнение к задаче)';
      go.onclick = () => { const extra = $('q').value.trim(); $('q').value = ''; send({t: 'skill_run', name: x.name, text: extra}); };
      const del = document.createElement('button'); del.textContent = '×'; del.title = 'Удалить умение';
      del.onclick = () => { if (confirm(`Удалить умение «${x.name}»?`)) send({t: 'skill_delete', name: x.name}).then(() => setTimeout(poll, 600)); };
      d.append(n, go, del); $('skList').append(d);
    }
  }
  if (document.activeElement !== $('port')) $('port').value = st.port || 8765;
  $('blk').textContent = (st.block || []).join(', ');
}
function poll() { send({t: 'status'}).then(show); showPage(); }
// какая страница сейчас открыта (о ней вопрос, на ней работает агент)
async function showPage() {
  let t = null;
  try { [t] = await chrome.tabs.query({active: true, lastFocusedWindow: true}); } catch (e) {}
  const u = (t && t.url) || '';
  pageOk = /^https?:|^file:/.test(u);
  $('pg').textContent = pageOk ? 'Страница: ' + ((t.title || u).slice(0, 120))
    : 'Сейчас открыта служебная страница Chrome — откройте нужный сайт в этой вкладке.';
  $('agentHint').textContent = pageOk ? 'Нажмите и напишите задачу: «заполни…», «найди и открой…»'
    : 'Сначала откройте сайт: на служебных страницах агент не работает.';
}

// ---------------------------------------------------------------- отправка
function setMode(k) {
  mode = k;
  for (const b of $('modes').children) b.classList.toggle('sel', b.dataset.k === k);
  $('agentBtn').classList.toggle('sel', k === 'task');
  document.body.classList.toggle('task', k === 'task');
  $('q').placeholder = PH[k] + ' (Enter — отправить, Shift+Enter — новая строка)';
  $('sugg').hidden = true; pending = '';
  $('q').focus();
}
for (const b of $('modes').children) b.onclick = () => setMode(b.dataset.k);
$('agentBtn').onclick = () => setMode(mode === 'task' ? 'page' : 'task');
for (const x of document.querySelectorAll('.empty .ex')) {
  x.onclick = () => { setMode(x.dataset.m); $('q').value = x.textContent.replace(/^\S+\s*«|»$/g, ''); $('q').focus(); };
}
// ответ приходит в чат сам (через фон), поэтому ввод не блокируется, пока Джарвис думает или агент работает
function ask(kind, text) {
  if ((kind === 'page' || kind === 'free' || kind === 'task') && !text) { $('q').focus(); return; }
  if (busy) return;                     // только защита от двойного нажатия
  busy = true; setTimeout(() => { busy = false; }, 800);
  if (kind !== 'summary') $('q').value = '';
  $('sugg').hidden = true; pending = '';
  send({t: 'ask', kind, text}).then(r => {
    if (r && r.ok === false && !r.chat) {
      // отказ до отправки Джарвису (служебная страница, закрытый сайт) — показать в чате
      bubble({role: 'jarvis', text: r.text, ok: false, ts: Date.now()});
    }
    poll();
  });
  setTimeout(poll, 400);
}
// в режимах «о странице» / «просто спросить» фраза-задание («заполни…», «найди и нажми…») — предложить агента
function submit() {
  const text = $('q').value.trim();
  if ((mode === 'page' || mode === 'free') && text && pageOk && TASK_RE.test(text) && pending !== text) {
    pending = text; $('sugg').hidden = false; return;
  }
  ask(mode, text);
}
$('suggYes').onclick = () => { const t = pending || $('q').value.trim(); setMode('task'); ask('task', t); };
$('suggNo').onclick = () => { const t = pending || $('q').value.trim(); ask(mode, t); };
$('send').onclick = submit;
$('q').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); }
});
$('q').addEventListener('input', () => { if (pending && $('q').value.trim() !== pending) { pending = ''; $('sugg').hidden = true; } });
chrome.tabs.onActivated.addListener(showPage);
chrome.tabs.onUpdated.addListener((id, ch) => { if (ch.title || ch.url) showPage(); });
$('bSum').onclick = () => ask('summary', '');
$('bTabs').onclick = () => ask('tabs', $('q').value.trim());
$('stop').onclick = () => send({t: 'stop'}).then(() => setTimeout(poll, 500));
$('re').onclick = () => send({t: 'reconnect'}).then(() => setTimeout(poll, 1500));
$('clear').onclick = () => { if (confirm('Очистить историю в панели? Чат Джарвиса на компьютере останется.')) send({t: 'chat_clear'}).then(loadChat); };
$('portSave').onclick = () => send({t: 'set_port', port: $('port').value}).then(r => { if (r && r.ok === false) alert(r.text); setTimeout(poll, 1500); });

// запись действий
$('recGo').onclick = () => send({t: 'rec_start'}).then(r => { if (r && !r.ok) { $('skMsg').hidden = false; $('skMsg').textContent = r.text; } poll(); });
$('recStop').onclick = () => send({t: 'rec_stop'}).then(() => { poll(); setTimeout(() => $('recName').focus(), 300); });
$('recDrop').onclick = () => { if (confirm('Выбросить запись?')) send({t: 'rec_discard'}).then(poll); };
$('recSave').onclick = () => send({t: 'rec_save', name: $('recName').value}).then(r => {
  if (r && !r.ok) { $('skMsg').hidden = false; $('skMsg').textContent = r.text; } else $('recName').value = '';
  setTimeout(poll, 600);
});

// ---------------------------------------------------------------- голос: запись в панели → распознаёт Джарвис (локально)
let mr = null, chunks = [], micStream = null;
$('mic').onclick = async () => {
  if (mr && mr.state === 'recording') { mr.stop(); return; }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({audio: true});
  } catch (e) {
    // в боковой панели Chrome не показывает запрос доступа к микрофону — разрешаем один раз на отдельной странице
    if (confirm('Нужно один раз разрешить микрофон для Джарвиса. Открыть страницу разрешения?')) chrome.tabs.create({url: chrome.runtime.getURL('mic.html')});
    return;
  }
  chunks = [];
  const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
  mr = new MediaRecorder(micStream, mime ? {mimeType: mime} : undefined);
  mr.ondataavailable = ev => { if (ev.data.size) chunks.push(ev.data); };
  mr.onstop = async () => {
    micStream.getTracks().forEach(t => t.stop());
    $('mic').classList.remove('rec'); $('mic').textContent = '…'; $('mic').disabled = true;
    const blob = new Blob(chunks, {type: mr.mimeType || 'audio/webm'});
    const b64 = await new Promise(r => { const fr = new FileReader(); fr.onload = () => r(String(fr.result).split(',')[1] || ''); fr.readAsDataURL(blob); });
    const r = await send({t: 'voice', data: b64, mime: blob.type});
    $('mic').textContent = '🎤'; $('mic').disabled = false;
    if (r.ok && r.text) { $('q').value = ($('q').value ? $('q').value + ' ' : '') + r.text; $('q').focus(); }
    else bubble({role: 'jarvis', text: r.text || 'Не распознал голос.', ok: false, ts: Date.now()});
  };
  mr.start();
  $('mic').classList.add('rec'); $('mic').textContent = '■';
  setTimeout(() => { if (mr && mr.state === 'recording') mr.stop(); }, 60000);   // не дольше минуты
};

setMode('page');
loadChat();
poll(); setInterval(poll, 1500);
