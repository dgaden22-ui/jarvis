/* Джарвис · Учёба — «Мой голос» (07.12.2026): ребёнок один раз читает вслух ~25 секунд, компьютер запоминает голос,
   и в живом разговоре Джарвис слушает только того, кто занимается (взрослые — через «Джарвис, …»).
   Запись идёт через тот же канал, что живой разговор (Android.liveStart с mode=enroll). */
'use strict';
(function () {
  const M = window.MODE, S = window.ST, A = window.Android || null;
  if (!M || !S) return;
  const { h, say, err, body, live } = M;

  async function screen(r) {
    body.innerHTML = '';
    let d;
    try { d = await S.api(`/api/voice?child=${encodeURIComponent(S.child())}`); } catch (e) { return err(e.message); }
    if (!live(r)) return;
    const name = S.kid().name || '';
    const en = d.enrolled && d.enrolled.sec;
    const tog = h('input', { type: 'checkbox' });
    tog.checked = d.voice_only !== false;
    tog.onchange = () => S.post(`/api/voice/toggle?child=${encodeURIComponent(S.child())}`, { on: tog.checked }).catch((e) => err(e.message));
    body.append(
      h('div', { class: 'bigq small' }, '🎙 Мой голос'),
      h('div', { class: 'score' }, en ? `Голос ${name} записан ${d.enrolled.date} (${d.enrolled.sec} с речи). Джарвис слушает только тебя, `
        + 'а взрослые могут обратиться словами «Джарвис, …».' : `Голос ${name} ещё не записан. Запиши — и Джарвис будет слушать только тебя, `
        + 'а не брата, телевизор или разговоры рядом.'),
      d.ready ? null : h('div', { class: 'score' }, 'Компьютер: ' + d.status),
      h('div', { class: 'ctl' }, h('label', {}, tog, ' Слушать только мой голос')),
      h('div', { class: 'ctl' },
        h('button', { class: 'primary', onclick: () => record(r) }, en ? '🔁 Записать заново' : '🎙 Записать голос'),
        en ? h('button', { onclick: async () => { await S.post(`/api/voice/forget?child=${encodeURIComponent(S.child())}`, {}); screen(r); } }, '🗑 Удалить запись') : null));
  }

  function record(r) {
    if (!A || !A.liveStart) { err('Записать голос можно в приложении на планшете.'); return; }
    body.innerHTML = '';
    const bar = h('div', { class: 'vbar' }, h('i', {}));
    const st = h('div', { class: 'score' }, 'Подключаюсь…');
    const txt = h('div', { class: 'readtext' }, '');
    body.append(h('div', { class: 'bigq small' }, 'Читай вслух, обычным голосом, сидя на своём месте'), txt, bar, st);
    if (window.LIVE && window.LIVE.on()) window.LIVE.stop();
    if (window.LIVE) window.LIVE.enroll = true;
    setTimeout(() => {
      window.LIVE_HOOK = (m) => {
        if (!live(r)) return;
        if (m.type === 'enroll') {
          if (m.text) txt.textContent = m.text;
          const pct = Math.min(100, Math.round((m.sec || 0) * 100 / (m.need || 25)));
          bar.firstChild.style.width = pct + '%';
          st.textContent = m.sec ? `Записано ${m.sec} из ${m.need} секунд — продолжай читать` : 'Начинай читать — я слушаю';
        } else if (m.type === 'bye') {
          if (window.LIVE) window.LIVE.enroll = false;
        } else if (m.type === 'enroll_done') {
          bar.firstChild.style.width = m.ok ? '100%' : bar.firstChild.style.width;
          st.textContent = m.text || '';
          say(m.text || '');
          body.append(h('div', { class: 'ctl' }, h('button', { class: 'primary', onclick: () => screen(r) }, m.ok ? 'Готово' : 'Ещё раз')));
        } else if (m.type === 'error') {
          err(m.text || 'Не получилось');
        }
      };
      const e = A.liveStart(String(S.child()) + '&mode=enroll');
      if (e) err(e);
    }, 600);
  }

  window.VOICEID = { open: () => M.open('Мой голос', screen) };
  const b = document.getElementById('voiceBtn');
  if (b) b.onclick = () => { document.getElementById('menuModal').hidden = true; window.VOICEID.open(); };
})();
