/* Джарвис · Учёба — пояса (очки), план на вечер, взгляд папы с компьютера. */
'use strict';
(function () {
  const $ = (s) => document.querySelector(s);
  const A = window.Android || null;
  const S = window.ST;
  const esc = (t) => String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const kid = () => encodeURIComponent(S.child() || '');

  // ================================================================ пояса
  let BELT = null;
  async function refreshBelt() {
    if (!S.child()) { $('#beltBtn').hidden = true; return; }
    try { BELT = await S.api('/api/belt?child=' + kid()); } catch (e) { return; }
    showBelt();
  }
  function showBelt() {
    if (!BELT) return;
    const b = $('#beltBtn');
    b.hidden = false;
    b.querySelector('i').style.background = BELT.color;
    b.querySelector('span').textContent = `${BELT.total}`;
    b.title = `${BELT.name} пояс`;
  }
  $('#beltBtn').onclick = async () => {
    await refreshBelt();
    if (!BELT) return;
    const left = BELT.next_at != null ? BELT.next_at - BELT.total : 0;
    const pct = BELT.next_at != null ? Math.round(100 * (BELT.total - BELT.from) / (BELT.next_at - BELT.from)) : 100;
    const names = [['белый', '#f2f2f2'], ['жёлтый', '#ffd83a'], ['оранжевый', '#ff9a2e'], ['зелёный', '#3fbf5f'], ['синий', '#3b82f6'], ['коричневый', '#8b5a2b'], ['чёрный', '#111']];
    const idx = names.findIndex((n) => n[0] === BELT.name);
    $('#beltBody').innerHTML = `<div class="beltbig"><div class="band" style="background:${BELT.color}"></div>
      <b>${esc(BELT.name)} пояс</b><div class="muted">${BELT.total} очков · сегодня +${BELT.today}</div>
      ${BELT.next ? `<div class="bar"><i style="width:${pct}%;background:${BELT.next_color}"></i></div>
      <div>До пояса «${esc(BELT.next)}» осталось <b>${left}</b> очков</div>` : '<div>Высший пояс! Ты настоящий мастер! 🏆</div>'}
      <div class="belts">${names.map((n, i) => `<span class="${i <= idx ? 'got' : ''}" style="border-color:${n[1]}">${n[0]}</span>`).join('')}</div></div>
      <p class="muted">Очки дают за: верные ответы в тренажёре, задание без ошибок, ошибку, найденную самому, диктант, чтение,
      параграф, проверочную, повторение ошибок и дела из плана на вечер.</p>`;
    $('#beltModal').hidden = false;
  };

  window.onAwards = (list) => {
    let newBelt = null;
    for (const a of list) {
      if (!a || !a.pts) continue;
      const t = document.createElement('div');
      t.className = 'toast';
      t.textContent = `+${a.pts} ⭐ ${a.why || ''}`;
      $('#toasts').appendChild(t);
      setTimeout(() => t.remove(), 3500);
      BELT = Object.assign(BELT || {}, a.belt, { total: a.total });
      if (a.new_belt) newBelt = a.belt;
    }
    showBelt();
    if (newBelt) {
      setTimeout(() => {
        $('#beltBody').innerHTML = `<div class="beltbig"><div style="font-size:60px">🥋🎉</div><div class="band" style="background:${newBelt.color}"></div>
          <b>Новый пояс: ${esc(newBelt.name)}!</b><div class="muted">Так держать, как на татами!</div></div>`;
        $('#beltModal').hidden = false;
        S.speak(`Поздравляю! Теперь у тебя ${newBelt.name} пояс!`);
      }, 800);
    }
  };

  // ================================================================ план на вечер
  let PLAN = { items: [] };
  function planChip() {
    const n = PLAN.items.length, d = PLAN.items.filter((i) => i.done).length;
    $('#planBtn').textContent = n ? `📋 ${d}/${n}` : '📋 План';
    $('#planBtn').classList.toggle('alldone', n > 0 && d === n);
  }
  async function loadPlan() {
    if (!S.child()) return;
    try { PLAN = await S.api('/api/plan?child=' + kid()); } catch (e) { return; }
    planChip();
    if (!$('#planModal').hidden) renderPlan();
  }
  function renderPlan() {
    $('#planFor').textContent = PLAN.for ? '· на ' + PLAN.for : '';
    const L = $('#planList');
    L.innerHTML = '';
    L.className = 'plist';
    if (!PLAN.items.length) {
      L.innerHTML = '<p class="muted">Пока пусто. Сфотографируй дневник — Джарвис сам выпишет, что задали. Или добавь вручную внизу.</p>';
      return;
    }
    PLAN.items.forEach((it) => {
      const row = document.createElement('div');
      row.className = 'pitem' + (it.done ? ' done' : '');
      row.innerHTML = `<input type="checkbox" ${it.done ? 'checked' : ''}><div class="pt"><b>${esc(it.subject)}</b>${esc(it.task)}</div>
        ${it.done ? '' : '<button class="go">▶ Начать</button>'}<button class="del" title="Убрать">✕</button>`;
      row.querySelector('input').onchange = async (e) => {
        try { PLAN = await S.post('/api/plan/toggle', { child: S.child(), id: it.id, done: e.target.checked }); } catch (er) { $('#planMsg').textContent = er.message; return; }
        planChip(); renderPlan();
        if (e.target.checked && PLAN.items.every((i) => i.done)) S.speak('Ура! Все уроки на сегодня сделаны! Молодец!');
      };
      const go = row.querySelector('.go');
      if (go) go.onclick = async () => {
        await S.post('/api/plan/start', { child: S.child(), id: it.id }).catch(() => {});
        $('#planModal').hidden = true;
        if (window.MODE) window.MODE.close();
        S.add('sys', `— ${it.subject}: ${it.task} —`);
        const t = `Делаем ${it.subject.toLowerCase()}. Положи задание под камеру и нажми «Посмотри».`;
        S.aiBubble(t, it.task); S.speak(t);
      };
      row.querySelector('.del').onclick = async () => {
        if (!confirm('Убрать из плана: ' + it.subject + '?')) return;
        PLAN = await S.post('/api/plan/delete', { child: S.child(), id: it.id }); planChip(); renderPlan();
      };
      L.appendChild(row);
    });
  }
  $('#planBtn').onclick = async () => {
    if (S.needKid()) return;
    $('#planMsg').textContent = '';
    $('#planModal').hidden = false;
    renderPlan();
    loadPlan();
  };
  $('#planShot').onclick = async () => {
    const msg = $('#planMsg');
    msg.textContent = 'Фотографирую дневник…';
    let blob;
    try { blob = await S.grabBlob(); } catch (e) { msg.textContent = e.message; return; }
    msg.textContent = 'Читаю, что задали…';
    try {
      const d = await S.api('/api/plan/shot?child=' + kid(), { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: blob });
      if (d.error) { msg.textContent = d.error; return; }
      PLAN = d.plan; planChip(); renderPlan();
      msg.textContent = d.found ? `Нашёл ${d.found} ${d.found === 1 ? 'задание' : d.found < 5 ? 'задания' : 'заданий'}${d.for ? ' на ' + d.for : ''}.` + (d.quality && d.quality !== 'хорошо' ? ' Видно не всё: ' + (d.advice || 'проверь список') : '')
        : (d.advice || 'Не нашёл заданий. Положи дневник ровно под камеру, раскрытым на нужной неделе.');
      S.speak(d.found ? `Записал план: ${d.found} ${d.found === 1 ? 'дело' : d.found < 5 ? 'дела' : 'дел'}. Начнём с первого?` : msg.textContent);
    } catch (e) { msg.textContent = e.message; }
  };
  $('#planAdd').onclick = async () => {
    const task = $('#planTask').value.trim();
    if (!task || S.needKid()) return;
    PLAN = await S.post('/api/plan/add', { child: S.child(), subject: $('#planSubj').value, task });
    $('#planTask').value = ''; planChip(); renderPlan();
  };

  // ================================================================ взгляд папы с компьютера
  // Окно «Дети» на компьютере просит кадры → планшет шлёт маленькие снимки примерно раз в секунду, пока смотрят.
  let liveOn = false;
  async function liveLoop() {
    if (liveOn || !A || !A.shotSmall) return;
    liveOn = true; $('#liveDot').hidden = false;
    try {
      for (let i = 0; i < 2000; i++) {
        if (document.hidden) break;
        const b64 = A.shotSmall();
        let want = true;
        if (b64) {
          const bin = atob(b64); const u = new Uint8Array(bin.length);
          for (let k = 0; k < bin.length; k++) u[k] = bin.charCodeAt(k);
          try { want = (await S.api('/api/live/frame?child=' + kid(), { method: 'POST', headers: { 'Content-Type': 'image/jpeg' }, body: new Blob([u], { type: 'image/jpeg' }) })).want; } catch (e) { want = false; }
        } else {
          try { want = (await S.api('/api/live/want')).want; } catch (e) { want = false; }
        }
        if (!want) break;
        await new Promise((r) => setTimeout(r, 900));
      }
    } finally { liveOn = false; $('#liveDot').hidden = true; }
  }
  setInterval(async () => {
    if (liveOn || document.hidden || !A || !A.shotSmall) return;
    try { if ((await S.api('/api/live/want')).want) liveLoop(); } catch (e) {}
  }, 4000);

  // ================================================================ обновления
  window.addEventListener('st:child', () => { refreshBelt(); loadPlan(); });
  setInterval(() => { if (!document.hidden) { refreshBelt(); loadPlan(); } }, 60000);
  setTimeout(() => { refreshBelt(); loadPlan(); }, 600);
})();
