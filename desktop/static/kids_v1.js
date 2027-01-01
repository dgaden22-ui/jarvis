/* Раздел «Дети» в окне Джарвиса (04.12.2026; 05.12 — камера, пояса, план, типы ошибок): репетитор «Джарвис · Учёба» для детского планшета.
   Кнопка в шапке — между «Камеры» и «Скиллы». Как «Финансы»: разговор уходит влево, в центре — панель
   (раскладку считает JLAY.apply() в index.html через JKIDS.layout).
   Данные — у сервера Учёбы на этом компьютере: http://127.0.0.1:8790/api/admin/* (study/study_server.py, только с localhost).
   Если что-то пошло не так — удалите строку <script src="/static/kids_v1.js"> в index.html. */
(function () {
  "use strict";
  const SRV = "http://127.0.0.1:8790";
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const SUBJ = ["Математика", "Русский язык", "Литературное чтение", "Окружающий мир", "Английский язык", "Другое"];
  const TABS = [["ov", "Обзор"], ["live", "Камера"], ["ses", "Занятия"], ["books", "Учебники"], ["set", "Настройки"]];
  const dshort = (d) => d.slice(8, 10) + "." + d.slice(5, 7);
  const hm = (t) => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };

  const css = document.createElement("style");
  css.textContent = `
  #kdBtn{margin:0 0 0 6px;border-radius:16px;font-size:11.5px;padding:4px 10px;cursor:pointer;background:rgba(70,200,255,.06);
    border:1px solid rgba(70,200,255,.25);color:#cfefff;font-family:inherit;pointer-events:auto}
  #kdBtn:hover,#kdBtn.on{border-color:var(--accent);background:rgba(70,200,255,.14)}
  #kdBtn.on{color:var(--accent)}
  #kdBox{position:fixed;display:flex;flex-direction:column;z-index:4;color:var(--text,#d6f3ff);min-width:0;
    background:linear-gradient(180deg,rgba(6,22,38,.62),rgba(3,12,22,.5));border:1px solid rgba(70,200,255,.18);backdrop-filter:blur(4px)}
  #kdBox[hidden],#kdBox [hidden]{display:none!important}
  #kdBox button{font-family:inherit}
  #kdBox .kh{display:flex;flex-direction:column;gap:8px;padding:9px 14px;border-bottom:1px solid rgba(70,200,255,.14);flex:none}
  #kdBox .r1{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  #kdBox .ttl{font-size:10px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted,#93bdd1);margin-right:6px}
  #kdBox .sp{flex:1}
  #kdBox .stt{font-size:11.5px;color:var(--muted,#93bdd1)}
  #kdBox .stt.ok{color:#5be39a} #kdBox .stt.err{color:#ff9b7a}
  #kdBox .code{font-size:12px;color:var(--muted,#93bdd1)} #kdBox .code b{font-size:18px;color:var(--accent);letter-spacing:.15em;margin:0 4px}
  #kdBox .chips{display:flex;gap:5px;flex-wrap:wrap}
  #kdBox .chip{background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.22);color:#cfefff;border-radius:14px;font-size:12px;padding:4px 11px;cursor:pointer}
  #kdBox .chip:hover{border-color:var(--accent);background:rgba(70,200,255,.14)}
  #kdBox .chip.on{background:var(--accent);border-color:var(--accent);color:#04121c}
  #kdBox .fb{white-space:nowrap;background:none;border:1px solid rgba(70,200,255,.25);border-radius:8px;color:#cfefff;cursor:pointer;font-size:12px;padding:4px 10px}
  #kdBox .fb:hover{border-color:var(--accent);background:rgba(70,200,255,.1)}
  #kdBox .fb.pr{background:rgba(70,200,255,.18);border-color:var(--accent)}
  #kdBox .fb.dg:hover{border-color:#ff9b7a;color:#ff9b7a}
  #kdBox .fb.sq{width:28px;height:26px;padding:0;font-size:15px}
  #kdBox .body{flex:1;min-height:0;overflow:auto;padding:14px;display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;align-content:start}
  #kdBox .col{background:rgba(8,22,34,.4);border:1px solid rgba(70,200,255,.14);border-radius:12px;padding:14px 16px;min-width:0}
  #kdBox .col.wide{grid-column:1/-1}
  #kdBox h3{margin:0 0 8px;font-size:10.5px;font-weight:normal;letter-spacing:.22em;text-transform:uppercase;color:var(--muted,#93bdd1);display:flex;align-items:center;gap:8px}
  #kdBox h3 .sp{flex:1}
  #kdBox .name{font-size:22px;font-weight:300;margin-bottom:4px}
  #kdBox .kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:8px 0 12px}
  #kdBox .kpi{background:rgba(70,200,255,.05);border-radius:8px;padding:6px 8px}
  #kdBox .kpi b{display:block;font-size:20px;font-weight:300;font-variant-numeric:tabular-nums}
  #kdBox .kpi small{font-size:10.5px;color:var(--muted,#93bdd1)}
  #kdBox .bars{display:flex;align-items:flex-end;gap:3px;height:70px;border-bottom:1px solid rgba(70,200,255,.2)}
  #kdBox .bars div{flex:1;background:rgba(70,200,255,.55);min-height:1px;border-radius:2px 2px 0 0;position:relative}
  #kdBox .bars div.today{background:var(--accent)}
  #kdBox .bl{display:flex;gap:3px;font-size:9.5px;color:var(--muted,#93bdd1)} #kdBox .bl span{flex:1;text-align:center}
  #kdBox .sub{font-size:12px;color:var(--muted,#93bdd1);line-height:1.5}
  #kdBox .note{font-size:12px;color:#ffb48a;line-height:1.45;margin:6px 0}
  #kdBox .rep{white-space:pre-wrap;font-size:13px;line-height:1.5;background:rgba(70,200,255,.05);border-radius:8px;padding:8px 10px;margin-top:8px}
  #kdBox input[type=text],#kdBox input[type=number],#kdBox select,#kdBox textarea{background:rgba(8,22,34,.85);border:1px solid rgba(70,200,255,.3);
    color:var(--text,#dff);font:inherit;font-size:12.5px;padding:5px 8px;border-radius:6px;color-scheme:dark;outline:none;box-sizing:border-box}
  #kdBox textarea{width:100%;min-height:60px;resize:vertical}
  #kdBox input:focus,#kdBox select:focus,#kdBox textarea:focus{border-color:var(--accent)}
  #kdBox label{display:flex;flex-direction:column;gap:3px;font-size:11.5px;color:var(--muted,#93bdd1);margin:6px 0}
  #kdBox .two{display:grid;grid-template-columns:2fr 1fr;gap:8px}
  #kdBox .row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0}
  #kdBox .li{display:flex;align-items:center;gap:8px;padding:7px 0;border-bottom:1px solid rgba(70,200,255,.08);font-size:13px}
  #kdBox .li .g{flex:1;min-width:0} #kdBox .li small{color:var(--muted,#93bdd1);font-size:11.5px}
  #kdBox .dates{display:flex;gap:5px;flex-wrap:wrap;margin-bottom:10px}
  #kdBox .tr{display:flex;flex-direction:column;gap:8px}
  #kdBox .m{max-width:86%;padding:8px 11px;border-radius:10px;font-size:13px;line-height:1.45;white-space:pre-wrap}
  #kdBox .m.u{align-self:flex-end;background:rgba(70,200,255,.14)}
  #kdBox .m.a{align-self:flex-start;background:rgba(8,22,34,.7);border:1px solid rgba(70,200,255,.14)}
  #kdBox .m.a .sh{margin-top:6px;padding:6px 8px;border-left:2px solid var(--accent);background:rgba(0,0,0,.2);font-size:12.5px}
  #kdBox .m.s{align-self:center;max-width:96%;background:rgba(40,120,80,.12);border:1px dashed rgba(91,227,154,.35);display:flex;gap:10px}
  #kdBox .m.s img{width:220px;max-height:150px;object-fit:contain;cursor:zoom-in;background:#000;border-radius:6px;flex:none}
  #kdBox .m .t{font-size:10.5px;color:var(--muted,#93bdd1);display:block;margin-bottom:2px}
  #kdBox .log{font:11.5px/1.4 Consolas,monospace;white-space:pre-wrap;max-height:220px;overflow:auto;color:#a9c9da}
  #kdBox .belt{display:inline-block;width:34px;height:11px;border-radius:3px;border:1px solid rgba(255,255,255,.35);vertical-align:middle;margin-right:6px}
  #kdBox .pbar{height:8px;background:rgba(70,200,255,.08);border-radius:5px;overflow:hidden;margin:6px 0}
  #kdBox .pbar i{display:block;height:100%}
  #kdBox .hb{display:flex;align-items:center;gap:8px;font-size:12.5px;margin:3px 0}
  #kdBox .hb span:first-child{width:150px;color:var(--muted,#93bdd1)} #kdBox .hb i{height:9px;background:#ffb48a;border-radius:3px;display:block}
  #kdBox .liveimg{width:100%;max-height:calc(100% - 40px);object-fit:contain;background:#000;border-radius:10px;min-height:200px}
  #kdBox .pl{font-size:13px;padding:3px 0} #kdBox .pl.d{color:#5be39a}
  #kdBig{position:fixed;inset:0;z-index:96;background:rgba(0,3,6,.92);display:flex;align-items:center;justify-content:center;cursor:zoom-out}
  #kdBig img{max-width:96vw;max-height:94vh}
  `;
  document.head.appendChild(css);

  // ---------- кнопка в шапке — после «Камеры» (перед «Скиллы»)
  const btn = document.createElement("button");
  btn.id = "kdBtn"; btn.type = "button"; btn.textContent = "Дети";
  btn.title = "Учёба детей: репетитор на планшете — настройки, учебники, статистика";
  function place() {
    const after = $("ccBtn") || $("finBtn") || $("schBtn") || $("brBtn");
    if (after && after.parentNode) { if (btn.previousSibling !== after) after.after(btn); }
    else if (!btn.parentNode) { const h = document.querySelector("header"); if (h) h.appendChild(btn); }
  }
  place(); setTimeout(place, 1800); setTimeout(place, 4500); setTimeout(place, 8000);

  const box = document.createElement("aside");
  box.id = "kdBox"; box.hidden = true;
  box.innerHTML = `
    <div class="kh"><div class="r1"><span class="ttl">Дети · Учёба</span><span class="stt"></span><span class="sp"></span>
      <span class="code" title="Этот код вводится на планшете один раз при подключении"></span>
      <button class="fb sq rf" type="button" title="Обновить">⟳</button>
      <button class="fb sq cl" type="button" title="Закрыть раздел (окно вернётся как было)">✕</button></div>
      <div class="chips">${TABS.map((t) => `<button class="chip" type="button" data-t="${t[0]}">${t[1]}</button>`).join("")}</div></div>
    <div class="body"></div>`;
  document.body.appendChild(box);
  const Q = (s) => box.querySelector(s);
  const body = Q(".body"), stt = Q(".stt"), codeEl = Q(".code");

  const K = { on: false, tab: localStorage.getItem("jarvis.kids.tab") || "ov", ov: null, child: "", date: "", poll: 0 };

  // ---------- раскладка (зовёт JLAY.apply)
  window.JKIDS = {
    get on() { return K.on; },
    layout: function (D, A, GAP) {
      const r = D.rightp || null;
      if (A.w < 760) { place2({ x: A.x, y: A.y, w: A.w, h: A.h }); return {}; }
      const right = r ? r.x - GAP : A.x + A.w;
      let cw = Math.max(300, Math.min(440, Math.round(A.w * 0.26)));
      if (right - A.x - cw - GAP < 480) cw = Math.max(260, right - A.x - GAP - 480);
      const out = { chat: { x: A.x, y: A.y, w: cw, h: A.h } };
      if (r) out.rightp = r;
      const bx = A.x + cw + GAP;
      place2({ x: bx, y: A.y, w: Math.max(300, right - bx), h: A.h });
      return out;
    }
  };
  function place2(r) { const s = box.style; s.left = r.x + "px"; s.top = r.y + "px"; s.width = r.w + "px"; s.height = r.h + "px"; }
  function relayout() { if (window.JLAY && typeof JLAY.apply === "function") { try { JLAY.apply(); } catch (e) { console.warn(e); } } }

  function setOn(on) {
    if (on === K.on) return;
    if (on) {                                     // браузер и финансы с «Детьми» одновременно не живут
      ["brBtn", "finBtn"].forEach((id) => { const b = $(id); if (b && b.classList.contains("on")) b.click(); });
    }
    K.on = on; box.hidden = !on;
    btn.classList.toggle("on", on);
    document.body.classList.toggle("j-kids", on);
    relayout();
    if (on) load(); else clearInterval(K.poll);
  }
  btn.addEventListener("click", () => setOn(!K.on));
  Q(".cl").addEventListener("click", () => setOn(false));
  Q(".rf").addEventListener("click", () => load());
  new MutationObserver(() => {
    const c = document.body.classList;
    if (K.on && (c.contains("j-browser") || c.contains("j-finance"))) setOn(false);
  }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  window.addEventListener("resize", () => { if (K.on) relayout(); });
  box.querySelectorAll(".chip[data-t]").forEach((b) => b.addEventListener("click", () => {
    K.tab = b.dataset.t; localStorage.setItem("jarvis.kids.tab", K.tab); render();
  }));

  // ---------- связь с сервером Учёбы
  async function api(path, data, raw) {
    let r;
    try {
      r = await fetch(SRV + path, data === undefined ? { cache: "no-store" } :
        raw ? { method: "POST", headers: { "Content-Type": "application/pdf" }, body: data } :
          { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    } catch (e) {
      throw new Error("down");
    }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || ("ошибка " + r.status));
    return d;
  }

  async function load() {
    try {
      K.ov = await api("/api/admin/overview");
      stt.textContent = "Учёба работает · ИИ: " + K.ov.key + " · сегодня " + K.ov.rub_today + " ₽ из " + K.ov.settings.day_rub;
      stt.className = "stt ok";
      codeEl.innerHTML = 'Код для планшета:<b>' + esc(K.ov.code) + '</b><button class="fb nc" type="button" title="Новый код">новый</button>';
      codeEl.querySelector(".nc").onclick = async () => { await api("/api/admin/newcode", {}); load(); };
      if (!K.child && K.ov.children.length) K.child = String(K.ov.children[0].id);
      render();
    } catch (e) {
      K.ov = null;
      stt.className = "stt err";
      stt.textContent = e.message === "down" ? "Учёба не запущена" : e.message;
      codeEl.textContent = "";
      body.innerHTML = `<div class="col wide"><h3>Учёба не отвечает</h3><div class="sub">
        ${location.hostname === "localhost" || location.hostname === "127.0.0.1" ? "" : "Этот раздел работает только в окне Джарвиса на основном компьютере.<br>"}
        Репетитор для планшета запускается вместе с Джарвисом (умение <b>study</b>). Если Джарвис только что обновился —
        перезапустите его. Можно и вручную: «Учёба для планшета.bat» в папке Джарвиса.</div></div>`;
    }
    syncChips();
  }
  function syncChips() { box.querySelectorAll(".chip[data-t]").forEach((b) => b.classList.toggle("on", b.dataset.t === K.tab)); }

  function kidOptions(sel) {
    return (K.ov.children || []).map((c) => `<option value="${esc(c.id)}"${String(c.id) === String(sel) ? " selected" : ""}>${esc(c.name)}${c.grade ? ", " + esc(c.grade) + " кл." : ""}</option>`).join("");
  }

  function render() {
    syncChips();
    if (!K.ov) return;
    clearInterval(K.poll);
    ({ ov: renderOverview, live: renderLive, ses: renderSessions, books: renderBooks, set: renderSettings }[K.tab] || renderOverview)();
  }

  // ================================================================ ОБЗОР
  async function renderOverview() {
    const kids = K.ov.children || [];
    if (!kids.length) {
      body.innerHTML = `<div class="col wide"><h3>С чего начать</h3><div class="sub">1. Во вкладке «Настройки» добавьте детей (имя, класс, учебники).<br>
        2. На планшете откройте «Джарвис · Учёба» и введите код <b style="color:var(--accent)">${esc(K.ov.code)}</b>.<br>
        3. Во вкладке «Учебники» загрузите PDF учебников — Джарвис будет брать из них точный текст заданий.</div></div>` + devicesCol();
      bindDevices(); return;
    }
    body.innerHTML = '<div class="col wide sub">Загружаю статистику…</div>';
    let st;
    try { st = await api("/api/admin/stats?days=14"); } catch (e) { body.innerHTML = `<div class="col wide note">${esc(e.message)}</div>`; return; }
    let html = "";
    for (const c of kids) {
      const rows = st.children[String(c.id)] || [];
      const t = rows[rows.length - 1] || {};
      const max = Math.max(10, ...rows.map((r) => r.minutes || 0));
      const week = rows.slice(-7).reduce((a, r) => a + (r.minutes || 0), 0);
      const rub14 = rows.reduce((a, r) => a + (r.rub || 0), 0);
      html += `<div class="col"><h3>${esc(c.grade ? c.grade + " класс" : "ребёнок")}<span class="sp"></span>
        <button class="fb rp" data-c="${esc(c.id)}" type="button">Отчёт за сегодня</button></h3>
        <div class="name">${esc(c.name)}</div>
        <div class="kpis"><div class="kpi"><b>${t.minutes || 0}</b><small>минут сегодня</small></div>
          <div class="kpi"><b>${t.shots || 0}</b><small>снимков</small></div><div class="kpi"><b>${t.checks || 0}</b><small>проверок</small></div>
          <div class="kpi"><b>${t.hints || 0}</b><small>подсказок</small></div><div class="kpi"><b>${Math.round(t.rub || 0)}</b><small>₽ на ИИ</small></div></div>
        <div class="bars" title="Минуты занятий по дням">${rows.map((r, i) => `<div class="${i === rows.length - 1 ? "today" : ""}" style="height:${Math.round((r.minutes || 0) / max * 100)}%" title="${dshort(r.date)}: ${r.minutes || 0} мин, снимков ${r.shots || 0}"></div>`).join("")}</div>
        <div class="bl">${rows.map((r, i) => `<span>${i % 2 === rows.length % 2 ? dshort(r.date) : ""}</span>`).join("")}</div>
        <div class="sub" style="margin-top:8px">За 7 дней — ${week} мин · за 14 дней на ИИ ${Math.round(rub14)} ₽</div>
        <div class="rep" hidden></div></div>`;
    }
    for (const c of kids) {                         // успехи: чтение, тетрадь ошибок, тренажёры, диктанты, проверочные
      const pr = await api("/api/admin/practice?child=" + encodeURIComponent(c.id)).catch(() => null);
      if (!pr) continue;
      const rd = pr.reading || [];
      const last = rd[rd.length - 1];
      const maxw = Math.max(40, ...rd.map((r) => r.wpm || 0));
      const dr = pr.drills || {};
      const pc = (k) => dr[k] ? Math.round(100 * dr[k].ok / ((dr[k].ok + dr[k].err) || 1)) + "% из " + (dr[k].ok + dr[k].err) : "—";
      const mist = (pr.mistakes || []).filter((m) => !m.done).slice(0, 6);
      const P = pr.points || {}, B = P.belt || {};
      const bpct = B.next_at != null ? Math.round(100 * (B.total - B.from) / ((B.next_at - B.from) || 1)) : 100;
      const pts14 = (P.days || []).reduce((a, r) => a + r.pts, 0);
      const kinds = pr.kinds || [], kmax = Math.max(1, ...kinds.map((k) => k.count));
      const plan = (pr.plan || {}).items || [];
      const nar = pr.narrations || [];
      html += `<div class="col"><h3>Пояс и план · ${esc(c.name)}<span class="sp"></span>
          <button class="fb gift" data-c="${esc(c.id)}" type="button" title="Подарить очки за старание">🎁 +20</button></h3>
        <div class="name" style="font-size:18px"><span class="belt" style="background:${esc(B.color || "#eee")}"></span>${esc(B.name || "белый")} пояс · ${B.total || 0} очков</div>
        ${B.next ? `<div class="pbar"><i style="width:${bpct}%;background:${esc(B.next_color)}"></i></div><div class="sub">до пояса «${esc(B.next)}» — ${B.next_at - B.total} очков · сегодня +${B.today || 0} · за 14 дней +${pts14}</div>` : '<div class="sub">чёрный пояс — высший</div>'}
        ${Object.keys(P.by_kind || {}).length ? `<div class="sub" style="margin-top:4px">За что: ${Object.entries(P.by_kind).sort((a, b) => b[1] - a[1]).map(([k, v]) => esc(k) + " " + v).join(" · ")}</div>` : ""}
        <div class="sub" style="margin-top:10px"><b>План на сегодня${(pr.plan || {}).for ? " (на " + esc(pr.plan.for) + ")" : ""}:</b> ${plan.length ? plan.filter((i) => i.done).length + " из " + plan.length + " сделано" : "не составлен"}</div>
        ${plan.map((i) => `<div class="pl${i.done ? " d" : ""}">${i.done ? "✅" : "⬜"} ${esc(i.subject)} — ${esc(i.task)}${i.done && i.done_t ? ` <small>${hm(i.done_t)}</small>` : ""}</div>`).join("")}
        <div class="sub" style="margin-top:10px"><b>Какие ошибки повторяются</b> (30 дней)${kinds.length ? "" : ": пока нет данных"}</div>
        ${kinds.slice(0, 6).map((k) => `<div class="hb"><span>${esc(k.kind)}</span><i style="width:${Math.round(k.count / kmax * 120)}px"></i>${k.count}</div>`).join("")}
        ${c.self_check ? '<div class="sub">Включена самопроверка: Джарвис называет только строку с ошибкой.</div>' : ""}
        ${pr.english ? (() => { const E = pr.english; return `<div class="sub" style="margin-top:10px"><b>🇬🇧 Английский</b>
          (${E.track === "kid" ? "с нуля" : "начальный"}): урок ${E.unit} из ${E.units_total}, пройдено ${E.done} · выучено слов ${E.learned},
          учит ${E.learning}${E.due ? `, ждут повторения ${E.due}` : ""} · сегодня ${Math.round(E.today_min)} мин, за неделю ${E.week_min} мин
          ${E.tests && E.tests.length ? `<br>Тесты: ${E.tests.filter((t) => t.kind === "test").slice(-3).map((t) => t.ok + "/" + t.total).join(", ") || "ещё не было"}` : ""}
          ${E.hard && E.hard.length ? `<br>Трудные слова: ${esc(E.hard.join(", "))}` : ""}</div>`; })() : ""}
        ${nar.length ? `<div class="sub" style="margin-top:10px"><b>Параграфы:</b> ${nar.slice(-4).map((n) => esc(n.title || "?") + " — " + n.ok + " из " + n.questions + ", пересказ " + esc(n.retell || "—")).join("; ")}</div>` : ""}
      </div>`;
      html += `<div class="col"><h3>Успехи · ${esc(c.name)}<span class="sp"></span><small>14 дней</small></h3>
        <div class="sub"><b>Чтение вслух:</b> ${last ? `последнее ${last.wpm} сл/мин, верно ${last.accuracy}%` : "ещё не проверяли"}${pr.norm ? " · норма " + esc(pr.norm.replace(/^к концу \d класса — /, "")) : ""}</div>
        ${rd.length ? `<div class="bars" style="height:46px" title="Слов в минуту">${rd.slice(-14).map((r) => `<div style="height:${Math.round((r.wpm || 0) / maxw * 100)}%" title="${new Date(r.t * 1000).toLocaleDateString("ru-RU")}: ${r.wpm} сл/мин, ${r.accuracy}%"></div>`).join("")}</div>` : ""}
        <div class="sub" style="margin-top:8px"><b>Тренажёры:</b> умножение ${pc("mult")} · счёт ${pc("mental")} · словарные ${pc("words")} · English ${pc("english")}</div>
        ${(pr.hard_facts || []).length ? `<div class="note">Трудные примеры: ${esc(pr.hard_facts.join(", "))}</div>` : ""}
        ${Object.keys(pr.blitz || {}).length ? `<div class="sub"><b>Блиц (рекорд верных):</b> ${Object.entries(pr.blitz).map(([k, v]) => ({ mult: "умножение", mental: "счёт", words: "слова" }[k.replace(/\d+$/, "")] || k) + " за " + k.match(/\d+$/)[0] + " мин — " + v).join(" · ")}</div>` : ""}
        ${(pr.quizzes || []).length ? `<div class="sub"><b>Вечерние викторины:</b> ${pr.quizzes.slice(-5).map((q) => esc(q.topic || "викторина") + " " + q.score + "/5").join("; ")}</div>` : ""}
        ${(pr.explains || []).length ? `<div class="sub"><b>Объяснял Джарвису:</b> ${pr.explains.slice(-5).map((q) => esc(q.topic || "тема") + " — понял на " + q.score + "/5" + ((q.gaps || []).length ? " (не уверен: " + esc(q.gaps.join(", ")) + ")" : "")).join("; ")}</div>` : ""}
        <div class="sub" style="margin-top:8px"><b>Тетрадь ошибок:</b> ${mist.length ? "" : "пусто"}</div>
        ${mist.map((m) => `<div class="li"><div class="g">${esc(m.topic)}<br><small>${esc(m.subject || "")} · ошибок ${m.count}${m.due ? " · пора повторить" : ""}${(m.examples || []).length ? " · " + esc(m.examples.slice(-2).join("; ")) : ""}</small></div></div>`).join("")}
        ${(pr.dictations || []).length ? `<div class="sub" style="margin-top:8px"><b>Диктанты:</b> ${pr.dictations.map((d) => esc(d.title) + " — ошибок " + d.errors + (d.grade_hint ? " (" + esc(d.grade_hint) + ")" : "")).join("; ")}</div>` : ""}
        ${(pr.tests || []).length ? `<div class="sub"><b>Проверочные:</b> ${pr.tests.map((d) => esc(d.title) + " — " + esc(d.score || "") + (d.mark ? ", оценка " + esc(d.mark) : "")).join("; ")}</div>` : ""}
      </div>`;
    }
    const tot = (st.total || []).reduce((a, r) => a + r.rub, 0);
    html += `<div class="col"><h3>Расход на ИИ</h3><div class="name">${Math.round(K.ov.rub_today)} ₽ <span class="sub">сегодня из ${esc(K.ov.settings.day_rub)} ₽</span></div>
      <div class="sub">За 14 дней: ${Math.round(tot)} ₽. Лимит меняется во вкладке «Настройки».</div></div>` + devicesCol();
    body.innerHTML = html;
    body.querySelectorAll(".gift").forEach((b) => b.onclick = async () => {
      try { await api("/api/admin/gift", { child: b.dataset.c, pts: 20, why: "подарок от папы за старание" }); renderOverview(); } catch (e) { alert(e.message); }
    });
    body.querySelectorAll(".rp").forEach((b) => b.onclick = async () => {
      const out = b.closest(".col").querySelector(".rep");
      out.hidden = false; out.textContent = "Собираю отчёт…";
      try { const d = await api("/api/admin/report", { child: b.dataset.c }); out.textContent = d.report; } catch (e) { out.textContent = e.message; }
    });
    bindDevices();
  }

  function devicesCol() {
    const devs = K.ov.devices || [];
    return `<div class="col"><h3>Планшеты</h3>${devs.length ? devs.map((d) => `<div class="li"><div class="g">${esc(d.name)}<br><small>${esc(d.ip || "")}${d.t ? " · подключён " + new Date(d.t * 1000).toLocaleDateString("ru-RU") : ""}</small></div>
      <button class="fb dg dv" data-id="${esc(d.id)}" type="button">Отключить</button></div>`).join("") : '<div class="sub">Пока ни одного. Код для планшета — вверху справа.</div>'}
      <div class="sub" style="margin-top:8px">Адрес в сети: ${esc((K.ov.ips || []).map((i) => i + ":" + K.ov.port).join(", "))}<br>Версия ${esc(K.ov.version)} · приложение для планшета: ${esc(K.ov.apk || "—")}</div></div>`;
  }
  function bindDevices() {
    body.querySelectorAll(".dv").forEach((b) => b.onclick = async () => {
      if (!confirm("Отключить этот планшет? Чтобы подключить снова, нужно будет ввести код.")) return;
      await api("/api/admin/device_delete", { id: b.dataset.id }); load();
    });
  }

  // ================================================================ КАМЕРА (взгляд издалека)
  function renderLive() {
    body.innerHTML = `<div class="col wide" style="display:flex;flex-direction:column;min-height:420px"><h3>Сейчас за столом<span class="sp"></span><span class="lv-st"></span></h3>
      <img class="liveimg" alt=""><div class="sub" style="margin-top:6px">Кадр примерно раз в секунду, пока открыта эта вкладка.
      На планшете в это время горит значок 📹. Работает, когда на планшете открыто приложение Учёбы.</div></div>`;
    const img = Q(".liveimg"), st = Q(".lv-st");
    let url = "", t0 = Date.now(), busy = false;
    st.textContent = "подключаюсь к планшету (до 5 секунд)…";
    const tick = async () => {
      if (busy || K.tab !== "live" || !K.on) return;
      busy = true;
      try {
        const r = await fetch(SRV + "/api/admin/live", { cache: "no-store" });
        if (r.status === 200) {
          const b = await r.blob();
          if (url) URL.revokeObjectURL(url);
          url = URL.createObjectURL(b); img.src = url;
          const age = parseFloat(r.headers.get("X-Age") || "0");
          const who = decodeURIComponent(r.headers.get("X-Child") || "");
          st.textContent = (who ? who + " · " : "") + (age < 4 ? "в эфире" : `последний кадр ${Math.round(age)} с назад`);
          st.className = "lv-st stt " + (age < 4 ? "ok" : "");
        } else if (Date.now() - t0 > 8000) {
          st.textContent = "планшет не отвечает — приложение Учёбы закрыто или планшет спит"; st.className = "lv-st stt err";
        }
      } catch (e) { st.textContent = "Учёба не отвечает"; st.className = "lv-st stt err"; }
      busy = false;
    };
    tick();
    K.poll = setInterval(tick, 1000);
  }

  // ================================================================ ЗАНЯТИЯ
  async function renderSessions() {
    if (!(K.ov.children || []).length) { body.innerHTML = '<div class="col wide sub">Сначала добавьте детей во вкладке «Настройки».</div>'; return; }
    body.innerHTML = `<div class="col wide"><div class="row"><select class="kid">${kidOptions(K.child)}</select><span class="sp"></span>
      <button class="fb rp" type="button">Отчёт за этот день</button></div><div class="dates"></div><div class="rep" hidden></div><div class="tr"></div></div>`;
    const sel = Q(".kid"), dates = Q(".dates"), tr = Q(".tr"), rep = Q(".rep");
    sel.onchange = () => { K.child = sel.value; K.date = ""; renderSessions(); };
    const d = await api("/api/admin/sessions?child=" + encodeURIComponent(K.child)).catch(() => ({ dates: [] }));
    if (!d.dates.length) { tr.innerHTML = '<div class="sub">Занятий ещё не было.</div>'; return; }
    if (!K.date || d.dates.indexOf(K.date) < 0) K.date = d.dates[0];
    dates.innerHTML = d.dates.slice(0, 30).map((x) => `<button class="chip${x === K.date ? " on" : ""}" data-d="${x}" type="button">${dshort(x)}</button>`).join("");
    dates.querySelectorAll(".chip").forEach((b) => b.onclick = () => { K.date = b.dataset.d; renderSessions(); });
    const s = await api(`/api/admin/session?child=${encodeURIComponent(K.child)}&date=${K.date}`).catch((e) => ({ messages: [], error: e.message }));
    if (s.report) { rep.hidden = false; rep.textContent = s.report; }
    Q(".rp").onclick = async () => {
      rep.hidden = false; rep.textContent = "Собираю отчёт…";
      try { const r = await api("/api/admin/report", { child: K.child }); rep.textContent = r.report; } catch (e) { rep.textContent = e.message; }
    };
    const st = s.stats || {};
    let html = `<div class="sub">Около ${st.minutes || 0} мин · снимков ${st.shots || 0} · проверок ${st.checks || 0} · подсказок ${st.hints || 0}</div>`;
    for (const m of s.messages || []) {
      const tm = m.t ? `<span class="t">${hm(m.t)}</span>` : "";
      if (m.kind === "shot") {
        const txt = (m.content || "").split("\n[Точный текст")[0];
        html += `<div class="m s">${m.file ? `<img src="${SRV}/api/admin/shot?file=${encodeURIComponent(m.file)}" alt="снимок">` : ""}<div>${tm}${esc(txt)}</div></div>`;
      } else if (m.role === "assistant") {
        html += `<div class="m a">${tm}${esc(m.say || "")}${m.show ? `<div class="sh">${esc(m.show)}</div>` : ""}</div>`;
      } else if (m.kind === "new") {
        html += `<div class="sub" style="align-self:center">— новое задание —</div>`;
      } else {
        if (["reading", "dictation", "test", "review", "narrate", "plan"].includes(m.kind)) { html += `<div class="sub" style="align-self:center;white-space:pre-wrap">${tm}${esc((m.content || "").replace(/^\[|\]$/g, ""))}</div>`; continue; }
        const label = { check: "✅ Проверь", hint: "💡 Подсказка", explain: "❓ Объясни" }[m.kind];
        const text = (m.content || "").replace(/^\[[^\]]*\]\s*/, "");
        html += `<div class="m u">${tm}${label ? esc(label) + (text ? ": " : "") : ""}${esc(text)}</div>`;
      }
    }
    tr.innerHTML = html;
    tr.querySelectorAll("img").forEach((im) => im.onclick = () => {
      const w = document.createElement("div"); w.id = "kdBig"; w.innerHTML = `<img src="${im.src}">`;
      w.onclick = () => w.remove(); document.body.appendChild(w);
    });
  }

  // ================================================================ УЧЕБНИКИ
  async function renderBooks() {
    const kids = K.ov.children || [];
    if (!kids.length) { body.innerHTML = '<div class="col wide sub">Сначала добавьте детей во вкладке «Настройки».</div>'; return; }
    const bl = (await api("/api/admin/books").catch(() => ({ books: [] }))).books;
    const name = (id) => (kids.find((c) => String(c.id) === String(id)) || {}).name || "?";
    let html = `<div class="col"><h3>Загрузить учебник (PDF)</h3>
      <label>Чей<select class="bk">${kidOptions(K.child)}</select></label>
      <label>Предмет<select class="bs">${SUBJ.map((s) => `<option>${s}</option>`).join("")}</select></label>
      <label>Название<input type="text" class="bt" placeholder="Моро, Математика 3 класс, часть 1"></label>
      <label>Файл<input type="file" class="bf" accept="application/pdf,.pdf"></label>
      <div class="row"><button class="fb pr up" type="button">Загрузить</button><span class="sub upst"></span></div>
      <div class="sub">Подойдёт любой PDF: электронная версия или скан. Скан Джарвис один раз прочитает сам (Gemini, по 3 страницы):
        текст, номера заданий, формулы, рисунки, схемы и карты. Потом ребёнок говорит «номер 654 на странице 65» — без фото.
        На 300 страниц уходит примерно полчаса; стоимость видна в списке и в дневной лимит детей не входит.
        Учебники хранятся только на этом компьютере.</div></div>`;
    html += `<div class="col"><h3>Учебники</h3>${bl.length ? bl.map((b) => `<div class="li"><div class="g">${esc(b.title)}<br>
      <small>${esc(name(b.child))} · ${esc(b.subject)} · ${b.pages || "?"} стр. · ${esc(b.status)}${b.tasks ? ` · заданий: ${b.tasks}` : ""}${b.cost_rub ? ` · ≈${b.cost_rub} ₽` : ""}</small></div>
      <button class="fb dg bd" data-id="${esc(b.id)}" type="button">Удалить</button></div>`).join("") : '<div class="sub">Пока нет.</div>'}</div>`;
    body.innerHTML = html;
    if (bl.some((b) => /обрабатываю|читаю|распознаю/.test(b.status))) K.poll = setInterval(() => { if (K.tab === "books") renderBooks(); }, 3000);
    Q(".up").onclick = async () => {
      const f = Q(".bf").files[0], stx = Q(".upst");
      if (!f) { stx.textContent = "Выберите PDF-файл"; return; }
      const title = Q(".bt").value.trim() || f.name.replace(/\.pdf$/i, "");
      stx.textContent = `Загружаю ${(f.size / 1048576).toFixed(1)} МБ…`;
      try {
        await api(`/api/admin/book?child=${encodeURIComponent(Q(".bk").value)}&subject=${encodeURIComponent(Q(".bs").value)}&title=${encodeURIComponent(title)}`, f, true);
        renderBooks();
      } catch (e) { stx.textContent = e.message; }
    };
    body.querySelectorAll(".bd").forEach((b) => b.onclick = async () => {
      if (!confirm("Удалить учебник с этого компьютера?")) return;
      await api("/api/admin/book_delete", { id: b.dataset.id }); renderBooks();
    });
  }

  // ================================================================ НАСТРОЙКИ
  function kidForm(c) {
    c = c || {};
    return `<div class="col kf" data-id="${esc(c.id || "")}"><h3>${c.id ? "Ребёнок" : "Добавить ребёнка"}<span class="sp"></span>
      ${c.id ? '<button class="fb dg kdel" type="button">Удалить</button>' : ""}</h3>
      <div class="two"><label>Имя<input type="text" class="kn" maxlength="40" value="${esc(c.name || "")}"></label>
      <label>Класс<input type="number" class="kg" min="1" max="11" value="${esc(c.grade || "")}"></label></div>
      <label>Учебники (кратко)<input type="text" class="kb" value="${esc(c.books || "")}" placeholder="Математика — Моро; Русский — Канакина"></label>
      <label style="flex-direction:row;align-items:center;gap:8px;color:var(--text)"><input type="checkbox" class="ksc"${c.self_check ? " checked" : ""}>
        Самопроверка: при ошибке называть только строку и просить перепроверить самому (против досадных ошибок)</label>
      <label>Особые указания Джарвису<textarea class="kno" placeholder="Например: путает таблицу умножения на 7 и 8 — чаще спрашивай; любит футбол — примеры про футбол; не торопи">${esc(c.notes || "")}</textarea></label>
      <div class="row"><button class="fb pr ksave" type="button">${c.id ? "Сохранить" : "Добавить"}</button><span class="sub kst"></span></div></div>`;
  }

  function renderSettings() {
    const s = K.ov.settings;
    const gptName = "ChatGPT по подписке" + (s.chatgpt_ready ? "" : " (не подключён)");
    const opt = (cur, list) => { if (cur && !list.some((o) => o[0] === cur)) list = [[cur, cur]].concat(list);
      return list.map(([v, t]) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}${v.startsWith("chatgpt") && !s.chatgpt_ready ? " disabled" : ""}>${esc(t)}</option>`).join(""); };
    let html = (K.ov.children || []).map(kidForm).join("") + kidForm(null);
    html += `<div class="col"><h3>Правила и расходы</h3>
      <label>Лимит на ИИ в день, ₽ (0 — без лимита)<input type="number" class="lim" min="0" step="10" value="${esc(s.day_rub)}"></label>
      <label style="flex-direction:row;align-items:center;gap:8px;color:var(--text)"><input type="checkbox" class="fin"${s.allow_final_answer ? " checked" : ""}>
        Разрешить показать полное решение, если ребёнок не справился после всех подсказок</label>
      <label>Репетитор — кто объясняет<select class="mt">${opt(s.tutor, [
        ["deepseek-v4-pro", "DeepSeek V4 Pro (быстро, дёшево)"], ["deepseek-flash", "DeepSeek Flash (дешевле)"],
        ["gemini-3.8-flash", "Gemini 3.8 Flash (умнее в математике)"], ["chatgpt-sub", gptName]])}</select></label>
      <label>Чертежи и геометрия<select class="mg">${opt(s.geo + "|" + s.geo_think, [
        ["gemini-3.8-flash|low", "Gemini 3.8 Flash — быстро, 5–15 с"], ["gemini-3.8-flash|medium", "Gemini 3.8 Flash — подумать дольше, 15–25 с"],
        ["chatgpt-sub|", gptName + " — медленнее"], ["deepseek-v4-pro|", "DeepSeek V4 Pro (как раньше, рисует хуже)"]])}</select></label>
      <label>Кто читает тетрадь (снимки)<select class="mr">${opt(s.read, [
        ["gemini-3.8-flash", "Gemini 3.8 Flash"], ["deepseek-flash", "DeepSeek Flash"]])}</select></label>
      <div class="sub">Не ответила Gemini или ChatGPT — отвечает DeepSeek, ребёнок не ждёт зря.${s.chatgpt_ready ? "" :
        " ChatGPT по подписке появится, когда его подключат в основном Джарвисе."}</div>
      <label style="flex-direction:row;align-items:center;gap:8px;color:var(--text)"><input type="checkbox" class="gf"${s.read_fallback === "gemini" ? " checked" : ""}>
        Если плохо прочитал — перечитать через Gemini (через VPN-прокси Джарвиса)</label>
      <label>Голос Джарвиса на планшете<select class="vc">
        <option value="silero"${s.voice !== "android" ? " selected" : ""}>Silero с этого компьютера (как у основного Джарвиса)</option>
        <option value="android"${s.voice === "android" ? " selected" : ""}>Голос планшета</option></select></label>
      <label>Кто говорит (Silero)<select class="sp2"><option value="">как у основного Джарвиса (${esc((K.ov.speakers || {})[K.ov.default_speaker] || K.ov.default_speaker || "")})</option>
        ${Object.entries(K.ov.speakers || {}).map(([k, v]) => `<option value="${esc(k)}"${s.speaker === k ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <div class="sub">${esc(K.ov.voice_status || "")}. Английские слова всегда произносит планшет.</div>
      <label style="flex-direction:row;align-items:center;gap:8px;color:var(--text)"><input type="checkbox" class="pf"${s.page_find !== false ? " checked" : ""}>
        Искать страницу в кадре и выпрямлять (если тетрадь сдвинули или лежит криво)</label>
      <div class="row"><button class="fb pr ssave" type="button">Сохранить</button><span class="sub sst"></span></div></div>
      <div class="col"><h3>Журнал<span class="sp"></span><button class="fb lg" type="button">Показать</button></h3><div class="log"></div></div>`;
    const L = K.ov.live || {}, R = L.ready || {};
    const ck = (cls, on, txt) => `<label style="flex-direction:row;align-items:center;gap:8px;color:var(--text)"><input type="checkbox" class="${cls}"${on ? " checked" : ""}>${txt}</label>`;
    html = html.replace('<div class="col"><h3>Журнал', `<div class="col"><h3>Живой разговор (Gemini)</h3>
      <div class="sub">${R.why ? "⚠ " + esc(R.why) : "Голос Gemini через сервер-посредник. Доступа к Джарвису, клинике и 1С у детского разговора нет."}</div>
      ${ck("lon", L.on !== false, "Включён")}
      ${ck("lau", L.auto !== false, "Начинать сам, когда ребёнок сел заниматься (иначе — кнопка «🗣 Поговорить»)")}
      <label>Голос<select class="lvo">${Object.entries(K.ov.live_voices || {}).map(([k, v]) => `<option value="${esc(k)}"${L.voice === k ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <label>Кадр с камеры для Джарвиса раз в, секунд (0 — только по просьбе)<input type="number" class="lve" min="0" max="600" step="5" value="${esc(L.video_every ?? 45)}"></label>
      <label>Предложить помощь, если ребёнок молчит, минут (0 — никогда)<input type="number" class="lnu" min="0" max="60" value="${esc(L.nudge_min ?? 4)}"></label>
      <label>Закончить разговор после тишины, минут<input type="number" class="lid" min="2" max="120" value="${esc(L.idle_min ?? 12)}"></label>
      ${ck("laf", L.affective !== false, "Эмоциональный голос и проактивность (работает только с моделью Gemini 2.5)")}
      <div class="sub">Расход Gemini считается в общий лимит на ИИ. Сейчас идёт: ${Object.values(K.ov.live_now || {}).map((x) => esc(x.child) + " (" + Math.round((Date.now() / 1000 - x.since) / 60) + " мин)").join(", ") || "нет"}.</div>
      <div class="row"><button class="fb pr lsave" type="button">Сохранить</button><span class="sub lst"></span></div></div>
      <div class="col"><h3>Журнал`);
    body.innerHTML = html;
    body.querySelectorAll(".kf").forEach((f) => {
      const g = (c) => f.querySelector(c);
      g(".ksave").onclick = async () => {
        const name = g(".kn").value.trim();
        if (!name) { g(".kst").textContent = "Нужно имя"; return; }
        try {
          const d = await api("/api/admin/child", { id: f.dataset.id, name, grade: g(".kg").value, books: g(".kb").value, notes: g(".kno").value, self_check: g(".ksc").checked });
          g(".kst").textContent = "Сохранено"; K.child = String(d.child.id); await load();
        } catch (e) { g(".kst").textContent = e.message; }
      };
      const del = g(".kdel");
      if (del) del.onclick = async () => {
        if (!confirm("Удалить ребёнка из Учёбы? Записи занятий останутся на диске.")) return;
        await api("/api/admin/child_delete", { id: f.dataset.id }); K.child = ""; load();
      };
    });
    Q(".ssave").onclick = async () => {
      try {
        await api("/api/admin/settings", { day_rub: Q(".lim").value, allow_final_answer: Q(".fin").checked, tutor: Q(".mt").value,
          geo: Q(".mg").value.split("|")[0], geo_think: Q(".mg").value.split("|")[1] || "",
          read: Q(".mr").value, read_fallback: Q(".gf").checked ? "gemini" : "", voice: Q(".vc").value, speaker: Q(".sp2").value,
          page_find: Q(".pf").checked });
        Q(".sst").textContent = "Сохранено"; load();
      } catch (e) { Q(".sst").textContent = e.message; }
    };
    Q(".lsave").onclick = async () => {
      try {
        await api("/api/admin/settings", { live: { on: Q(".lon").checked, auto: Q(".lau").checked, voice: Q(".lvo").value,
          video_every: Q(".lve").value, nudge_min: Q(".lnu").value, idle_min: Q(".lid").value, affective: Q(".laf").checked } });
        Q(".lst").textContent = "Сохранено — со следующего разговора"; load();
      } catch (e) { Q(".lst").textContent = e.message; }
    };
    Q(".lg").onclick = async () => { const d = await api("/api/admin/log").catch(() => ({ lines: [] })); Q(".log").textContent = d.lines.join("\n") || "пусто"; };
  }

  window.JKIDSAPI = { open: () => setOn(true), close: () => setOn(false), reload: load };
})();
