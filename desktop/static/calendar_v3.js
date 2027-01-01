// Окно «Календарь» v3 (23.11.2026): события можно менять прямо в окне, есть вид «Месяц».
// • щелчок по событию — редактор (название, дата, время, весь день, место, удалить);
// • «＋» — новое событие; в «Месяце» двойной щелчок по дню — новое событие на этот день;
// • «Месяц» — сетка месяца, ‹ › листают, снизу — события выбранного дня.
// Подключается из index.html после ui_v2.js. Если что-то пошло не так — удалите строку <script src="/static/calendar_v3.js">,
// окно вернётся к прежнему календарю. Сервер: /api/calendar/range | add | update | delete (server.py).
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const pad = (n) => String(n).padStart(2, "0");
  const ymd = (d) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  const hm = (d) => pad(d.getHours()) + ":" + pad(d.getMinutes());
  const MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
  const WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

  const css = `
  #calTabs{display:flex;flex-wrap:wrap;align-items:center;gap:5px}
  #calTabs #calAdd{margin-left:auto;font-size:13px;line-height:1;padding:1px 8px;color:var(--accent)}
  #calTabs #calAdd:hover{background:rgba(70,200,255,.14)}
  .calrow.ed{cursor:pointer;border-radius:5px}
  .calrow.ed:hover{background:rgba(70,200,255,.08)}
  .calrow.ed:hover .tx b::after{content:"  ✎";color:var(--muted);font-weight:400;font-size:11px}
  .calrow .rep{color:var(--muted);font-size:10px;margin-left:4px}
  .calnav{display:flex;align-items:center;gap:6px;padding:2px 6px 4px}
  .calnav b{flex:1;text-align:center;font-weight:500;font-size:12.5px;color:#e6f8ff;letter-spacing:.02em}
  .calnav button{background:none;border:1px solid rgba(70,200,255,.25);border-radius:6px;color:#cfefff;cursor:pointer;
    font:inherit;font-size:12px;padding:1px 8px;line-height:1.4}
  .calnav button:hover{border-color:var(--accent)}
  .calnav .td{font-size:10.5px;color:var(--muted)}
  .calgrid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:2px;padding:0 4px 6px;align-items:stretch}
  .calgrid .wd{font-size:9.5px;color:var(--muted);text-align:center;letter-spacing:.08em;padding:2px 0}
  .calgrid .wd.we{color:#ffb38a}
  .calgrid .dc{min-height:34px;border-radius:5px;padding:2px 3px;cursor:pointer;background:rgba(70,200,255,.03);
    border:1px solid transparent;overflow:hidden;display:flex;flex-direction:column;gap:1px}
  .calgrid .dc:hover{border-color:rgba(70,200,255,.35)}
  .calgrid .dc .n{font-size:11px;color:#cfefff;line-height:1.2}
  .calgrid .dc.out{opacity:.38}
  .calgrid .dc.we .n{color:#ffb38a}
  .calgrid .dc.today{background:rgba(70,200,255,.14)}
  .calgrid .dc.today .n{color:var(--accent);font-weight:600}
  .calgrid .dc.sel{border-color:var(--accent)}
  .calgrid .dc .ev{font-size:9.5px;line-height:1.25;color:#bfe6f7;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
    background:rgba(70,200,255,.13);border-radius:3px;padding:0 3px}
  .calgrid .dc .ev.ad{background:rgba(93,255,176,.16);color:#c9ffe6}
  .calgrid .dc .more{font-size:9px;color:var(--muted)}
  .calgrid .dc .dots{display:flex;gap:2px;flex-wrap:wrap}
  .calgrid .dc .dots i{width:5px;height:5px;border-radius:50%;background:var(--accent);display:block}
  .calgrid.narrow .dc .ev,.calgrid.narrow .dc .more{display:none}
  .calgrid:not(.narrow) .dc .dots{display:none}
  .calday{display:flex;align-items:center;padding:6px 8px 3px}
  .calday .lbl{padding:0!important;flex:1}
  .calday button{background:none;border:none;color:var(--accent);cursor:pointer;font:inherit;font-size:11px}
  #calDlgBack{position:fixed;inset:0;z-index:300;background:rgba(0,6,12,.55);display:flex;align-items:center;justify-content:center}
  #calDlg{width:360px;max-width:calc(100vw - 30px);background:#071624;border:1px solid rgba(70,200,255,.4);border-radius:10px;
    box-shadow:0 20px 60px rgba(0,0,0,.7);padding:14px 16px;color:#e6f8ff;font-size:12.5px}
  #calDlg h4{margin:0 0 10px;font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted);font-weight:500}
  #calDlg label{display:block;font-size:10.5px;color:var(--muted);margin:8px 0 3px}
  #calDlg input[type=text],#calDlg input[type=date],#calDlg input[type=time]{width:100%;box-sizing:border-box;background:rgba(70,200,255,.06);
    border:1px solid rgba(70,200,255,.28);border-radius:6px;color:#e6f8ff;font:inherit;font-size:13px;padding:6px 8px;color-scheme:dark}
  #calDlg input:focus{outline:none;border-color:var(--accent)}
  #calDlg input:disabled{opacity:.5}
  #calDlg .two{display:flex;gap:8px}#calDlg .two>div{flex:1}
  #calDlg .chk{display:flex;align-items:center;gap:6px;margin-top:9px;font-size:12px;color:#cfefff;cursor:pointer}
  #calDlg .chk input{margin:0}
  #calDlg .info{font-size:11px;color:#7fa3b6;margin-top:8px}
  #calDlg .err{font-size:11.5px;color:#ffb38a;margin-top:8px;white-space:pre-wrap}
  #calDlg .err:empty,#calDlg .info:empty{display:none}
  #calDlg .btns{display:flex;gap:8px;margin-top:14px;align-items:center}
  #calDlg .btns .sp{flex:1}
  #calDlg .btns button{font:inherit;font-size:12px;border-radius:6px;padding:6px 12px;cursor:pointer;border:1px solid rgba(70,200,255,.3);
    background:none;color:#cfefff}
  #calDlg .btns .ok{background:var(--accent);color:#04121c;border-color:var(--accent);font-weight:500}
  #calDlg .btns .del{color:#ff9d8a;border-color:rgba(255,120,100,.35)}
  #calDlg .btns .del.sure{background:#c8432f;color:#fff;border-color:#c8432f}
  #calDlg .btns button:disabled{opacity:.5;cursor:default}
  `;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);

  // ---------- вкладка «Месяц» и кнопка «＋»
  const tabs = $("calTabs"), list = $("calList");
  if (!tabs || !list) return;
  if (!tabs.querySelector('[data-t="month"]')) {
    const b = mk("button", "pill", "Месяц"); b.type = "button"; b.dataset.t = "month"; tabs.append(b);
  }
  const addBtn = mk("button", "pill", "＋"); addBtn.type = "button"; addBtn.id = "calAdd"; addBtn.title = "Новое событие";
  tabs.append(addBtn);

  // ---------- данные «Месяца»
  const M = { y: 0, m: 0, sel: "", items: null, key: "", at: 0, loading: false, err: "" };
  (function initMonth() {
    const d = new Date(); M.y = d.getFullYear(); M.m = d.getMonth(); M.sel = ymd(d);
  })();
  function gridRange() {
    const first = new Date(M.y, M.m, 1);
    const shift = (first.getDay() + 6) % 7;            // понедельник — первый
    const s = new Date(M.y, M.m, 1 - shift);
    const e = new Date(s); e.setDate(s.getDate() + 41);
    return [s, e];
  }
  async function loadMonth(force) {
    const [s, e] = gridRange();
    const key = ymd(s) + "|" + ymd(e);
    if (!force && M.key === key && Date.now() - M.at < 120000) return;
    if (M.loading) return;
    M.loading = true;
    try {
      const r = await fetch("/api/calendar/range?start=" + ymd(s) + "&end=" + ymd(e));
      const j = await r.json();
      if (!r.ok) { M.err = j.error || "Не удалось загрузить календарь"; }
      else { M.err = ""; M.items = j.items; M.key = key; M.at = Date.now(); }
    } catch (_) { M.err = "Нет связи с Джарвисом"; }
    M.loading = false;
    if (window.CAL_TAB === "month" || CAL_TAB === "month") { calSig = ""; render(); }
  }
  setInterval(() => { if (CAL_TAB === "month") loadMonth(false); }, 60000);

  // ---------- рисование
  const fmtT = (ts) => hm(new Date(ts * 1000));
  function evRow(ev, t) {
    const past = !ev.all_day && ev.end < t;
    const on = !ev.all_day && ev.start <= t && ev.end > t;
    const row = mk("div", "row calrow" + (past ? " past" : "") + (on ? " now" : "") + (ev.id ? " ed" : ""));
    row.title = ev.id ? (ev.recurring ? "Повторяющееся событие — меняется в самом Google Календаре" : "Щёлкните, чтобы изменить")
      : ev.title + (ev.where ? " · " + ev.where : "");
    const tm = ev.all_day ? "весь день" : fmtT(ev.start) + (ev.end > ev.start ? "–" + fmtT(ev.end) : "");
    row.append(mk("span", "tm", tm));
    const tx = mk("span", "tx");
    const b = mk("b", "", ev.title); if (ev.recurring) b.append(mk("span", "rep", "↻"));
    tx.append(b);
    if (ev.where) tx.append(mk("small", "", ev.where));
    row.append(tx);
    if (ev.id) row.addEventListener("click", () => openEditor(ev));
    return row;
  }
  function empty(text) { list.append(mk("div", "empty2", text)); }

  function renderList(t) {
    const cal = DASH && DASH.calendar;
    if (!DASH) return;
    if (!cal) { empty("Календарь не подключён или ещё загружается. Подключить: файл «Подключить Google Календарь.bat»."); return; }
    let evs = CAL_TAB === "today" ? cal.today : CAL_TAB === "tomorrow" ? cal.tomorrow : (cal.today || []).concat(cal.week || []);
    evs = evs || [];
    const cnt = $("calCnt"); if (cnt && evs.length) cnt.textContent = evs.length;
    if (!evs.length) {
      empty(CAL_TAB === "today" ? "На сегодня больше событий нет." : CAL_TAB === "tomorrow" ? "На завтра событий нет." : "На ближайшую неделю событий нет.");
      return;
    }
    let day = "";
    for (const ev of evs) {
      if (CAL_TAB === "week") {
        const d = new Date(ev.start * 1000).toLocaleDateString("ru-RU", { weekday: "short", day: "numeric", month: "long" });
        if (d !== day) { day = d; list.append(mk("div", "lbl", d)); }
      }
      list.append(evRow(ev, t));
    }
  }

  function byDay(items) {
    const map = {};
    for (const ev of items || []) {
      // событие на несколько дней — показываем в каждом дне
      const s = new Date(ev.start * 1000);
      let e = new Date(ev.end * 1000);
      if (ev.all_day) e = new Date(e.getTime() - 1000); else if (e <= s) e = s;
      const d = new Date(s.getFullYear(), s.getMonth(), s.getDate());
      for (let i = 0; i < 40 && d <= e; i++) {
        (map[ymd(d)] = map[ymd(d)] || []).push(ev);
        d.setDate(d.getDate() + 1);
      }
    }
    return map;
  }

  function renderMonth(t) {
    const nav = mk("div", "calnav");
    const prev = mk("button", "", "‹"); prev.title = "Предыдущий месяц";
    const next = mk("button", "", "›"); next.title = "Следующий месяц";
    const now = new Date();
    const isCur = M.y === now.getFullYear() && M.m === now.getMonth();
    const td = mk("button", "td", "сегодня"); td.title = "К текущему месяцу"; td.style.visibility = isCur ? "hidden" : "";
    nav.append(prev, mk("b", "", MONTHS[M.m] + " " + M.y), next, td);
    prev.onclick = () => { M.m--; if (M.m < 0) { M.m = 11; M.y--; } M.items = null; calSig = ""; render(); loadMonth(true); };
    next.onclick = () => { M.m++; if (M.m > 11) { M.m = 0; M.y++; } M.items = null; calSig = ""; render(); loadMonth(true); };
    td.onclick = () => { M.y = now.getFullYear(); M.m = now.getMonth(); M.sel = ymd(now); M.items = null; calSig = ""; render(); loadMonth(true); };
    list.append(nav);

    const grid = mk("div", "calgrid calrow");       // «calrow» — чтобы панель не сворачивалась как пустая
    if (list.clientWidth && list.clientWidth < 300) grid.classList.add("narrow");
    WD.forEach((w, i) => grid.append(mk("div", "wd" + (i > 4 ? " we" : ""), w)));
    const [s] = gridRange();
    const map = byDay(M.items);
    const today = ymd(now);
    for (let i = 0; i < 42; i++) {
      const d = new Date(s); d.setDate(s.getDate() + i);
      const k = ymd(d), evs = map[k] || [];
      const c = mk("div", "dc" + (d.getMonth() !== M.m ? " out" : "") + (i % 7 > 4 ? " we" : "") + (k === today ? " today" : "") + (k === M.sel ? " sel" : ""));
      c.append(mk("span", "n", String(d.getDate())));
      const sorted = evs.slice().sort((a, b) => (b.all_day - a.all_day) || (a.start - b.start));
      sorted.slice(0, 2).forEach((ev) => {
        const x = mk("div", "ev" + (ev.all_day ? " ad" : ""), (ev.all_day ? "" : fmtT(ev.start) + " ") + ev.title);
        x.title = x.textContent; c.append(x);
      });
      if (sorted.length > 2) c.append(mk("div", "more", "+" + (sorted.length - 2)));
      if (sorted.length) { const dots = mk("div", "dots"); sorted.slice(0, 4).forEach(() => dots.append(mk("i"))); c.append(dots); }
      c.title = evs.length ? evs.length + " соб. · двойной щелчок — новое событие" : "Двойной щелчок — новое событие";
      c.addEventListener("click", () => {
        M.sel = k;
        if (d.getMonth() !== M.m) { M.y = d.getFullYear(); M.m = d.getMonth(); M.items = null; loadMonth(true); }
        calSig = ""; render();
      });
      c.addEventListener("dblclick", () => openEditor(null, k));
      grid.append(c);
    }
    list.append(grid);

    if (M.err) { empty(M.err); return; }
    if (!M.items) { empty("Загружаю…"); return; }
    const sd = new Date(M.sel + "T12:00:00");
    const head = mk("div", "calday");
    head.append(mk("div", "lbl", sd.toLocaleDateString("ru-RU", { weekday: "long", day: "numeric", month: "long" })));
    const add = mk("button", "", "＋ событие"); add.onclick = () => openEditor(null, M.sel);
    head.append(add);
    list.append(head);
    const evs = (map[M.sel] || []).slice().sort((a, b) => (b.all_day - a.all_day) || (a.start - b.start));
    const cnt = $("calCnt");
    const inMonth = (M.items || []).filter((e) => new Date(e.start * 1000).getMonth() === M.m).length;
    if (cnt) cnt.textContent = inMonth || "";
    if (!evs.length) empty("В этот день событий нет.");
    evs.forEach((ev) => list.append(evRow(ev, t)));
  }

  let sig = "";
  function render(now) {
    const t = now || Date.now() / 1000;
    const cal = DASH && DASH.calendar;
    const s = CAL_TAB + "|" + Math.floor(t / 60) + "|" + (calSig === "" ? Math.random() : "") + "|" +
      (CAL_TAB === "month" ? M.y + "-" + M.m + "|" + M.sel + "|" + M.at + "|" + M.err + "|" + list.clientWidth
        : (cal ? JSON.stringify([cal.today, cal.tomorrow, cal.week]) : (DASH ? "none" : "load")));
    if (s === sig) return;
    sig = s; calSig = "v3";
    tabs.querySelectorAll(".pill[data-t]").forEach((b) => b.classList.toggle("on", b.dataset.t === CAL_TAB));
    const keep = list.scrollTop;
    list.innerHTML = "";
    const cnt = $("calCnt"); if (cnt) cnt.textContent = "";
    if (CAL_TAB === "month") { renderMonth(t); loadMonth(false); } else renderList(t);
    list.scrollTop = keep;
  }
  window.renderCalendar = render;          // index.html зовёт renderCalendar() каждую секунду и при смене вкладки
  addBtn.addEventListener("click", () => openEditor(null, CAL_TAB === "month" ? M.sel : CAL_TAB === "tomorrow" ? ymd(new Date(Date.now() + 864e5)) : ""));
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => { if (CAL_TAB === "month") render(); }).observe(list);

  // ---------- редактор
  function openEditor(ev, dayKey) {
    closeEditor();
    const isNew = !ev;
    const back = mk("div"); back.id = "calDlgBack";
    const dlg = mk("div"); dlg.id = "calDlg";
    dlg.append(mk("h4", "", isNew ? "Новое событие" : "Событие"));
    const f = (lab, inp) => { const w = mk("div"); w.append(mk("label", "", lab), inp); return w; };
    const inp = (type, val) => { const i = document.createElement("input"); i.type = type; i.value = val || ""; return i; };

    let s, e;
    if (ev) { s = new Date(ev.start * 1000); e = new Date(ev.end * 1000); if (ev.all_day) e = new Date(e.getTime() - 1000); }
    else {
      const base = dayKey ? new Date(dayKey + "T12:00:00") : new Date();
      s = new Date(base);
      if (!dayKey || ymd(base) === ymd(new Date())) {
        const n = new Date(); s.setHours(n.getHours() + 1, 0, 0, 0);
        if (s.getDate() !== base.getDate()) s.setHours(23, 0, 0, 0);
      } else s.setHours(10, 0, 0, 0);
      e = new Date(s.getTime() + 3600e3);
    }
    const iTitle = inp("text", ev ? ev.title : ""); iTitle.placeholder = "Что за событие";
    const iDate = inp("date", ymd(s));
    const iAll = inp("checkbox"); iAll.checked = !!(ev && ev.all_day);
    const iS = inp("time", hm(s)), iE = inp("time", ev && ev.all_day ? hm(new Date(s.getTime() + 3600e3)) : hm(e));
    if (ev && ev.all_day) { iS.value = "10:00"; iE.value = "11:00"; }
    const iWhere = inp("text", ev ? ev.where : ""); iWhere.placeholder = "Необязательно";
    const chk = mk("label", "chk"); chk.append(iAll, document.createTextNode("Весь день"));
    const times = mk("div", "two"); times.append(f("Начало", iS), f("Конец", iE));
    dlg.append(f("Название", iTitle), f("Дата", iDate), chk, times, f("Место", iWhere));
    const info = mk("div", "info", ev ? [ev.cal ? "Календарь: " + ev.cal : "", ev.recurring ? "Повторяющееся событие — изменить или удалить его можно только в самом Google Календаре." : ""].filter(Boolean).join("\n") : "");
    const err = mk("div", "err");
    dlg.append(info, err);
    const syncAll = () => { iS.disabled = iE.disabled = iAll.checked || (ev && ev.recurring); times.style.opacity = iAll.checked ? ".45" : ""; };
    iAll.addEventListener("change", syncAll);
    // сдвиг начала сдвигает конец на ту же длительность
    let dur = Math.max(5, (e - s) / 60000);
    iS.addEventListener("change", () => { const [h, m] = iS.value.split(":").map(Number); if (isNaN(h)) return; const x = new Date(2000, 0, 1, h, m + dur); iE.value = hm(x); });
    iE.addEventListener("change", () => { const a = iS.value.split(":").map(Number), b = iE.value.split(":").map(Number); let d = (b[0] * 60 + b[1]) - (a[0] * 60 + a[1]); if (d <= 0) d += 1440; dur = d; });

    const btns = mk("div", "btns");
    const del = mk("button", "del", "Удалить"); del.type = "button";
    const cancel = mk("button", "", "Отмена"); cancel.type = "button";
    const ok = mk("button", "ok", isNew ? "Добавить" : "Сохранить"); ok.type = "button";
    if (!isNew) btns.append(del);
    btns.append(mk("span", "sp"), cancel, ok);
    dlg.append(btns);
    if (ev && ev.recurring) { [iTitle, iDate, iAll, iWhere, ok, del].forEach((x) => { x.disabled = true; }); }
    syncAll();
    back.append(dlg);
    document.body.append(back);
    setTimeout(() => { if (!iTitle.disabled) { iTitle.focus(); iTitle.select(); } }, 30);

    back.addEventListener("mousedown", (x) => { if (x.target === back) closeEditor(); });
    cancel.onclick = closeEditor;
    dlg.addEventListener("keydown", (x) => {
      if (x.key === "Escape") { x.preventDefault(); closeEditor(); }
      if (x.key === "Enter" && x.target.tagName === "INPUT" && x.target.type !== "checkbox") { x.preventDefault(); ok.click(); }
      x.stopPropagation();                         // чтобы горячие клавиши окна не срабатывали при наборе
    });

    const busy = (on, label) => { [ok, del, cancel].forEach((b) => { b.disabled = on; }); if (label) ok.textContent = label; };
    async function send(url, body) {
      try {
        const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.error) return j.error || "Не получилось (" + r.status + ")";
        return "";
      } catch (_) { return "Нет связи с Джарвисом"; }
    }
    const ref = ev ? { id: ev.id, cal_id: ev.cal_id || "", orig: ev.orig || new Date(ev.start * 1000).toISOString(), recurring: !!ev.recurring } : {};

    ok.onclick = async () => {
      err.textContent = "";
      const title = iTitle.value.trim();
      if (!title) { err.textContent = "Напишите название."; iTitle.focus(); return; }
      if (!iDate.value) { err.textContent = "Укажите дату."; return; }
      if (!iAll.checked && !iS.value) { err.textContent = "Укажите время начала."; return; }
      const body = Object.assign({}, ref, { title, where: iWhere.value.trim(), all_day: iAll.checked, date: iDate.value,
        start: iAll.checked ? "" : iS.value, end: iAll.checked ? "" : iE.value });
      if (!isNew) {   // отправляем только то, что изменили (время без изменения названия умеет и старый мост)
        const same = ev.all_day === iAll.checked && iDate.value === ymd(s) && (iAll.checked || (iS.value === hm(s) && iE.value === hm(e)));
        if (same) { body.date = ""; body.start = body.end = ""; }
        if (title === ev.title) body.title = null;
        if (iWhere.value.trim() === (ev.where || "")) body.where = null;
        if (body.title === null && body.where === null && !body.date) { closeEditor(); return; }
      }
      busy(true, isNew ? "Добавляю…" : "Сохраняю…");
      const e2 = await send(isNew ? "/api/calendar/add" : "/api/calendar/update", body);
      if (e2) { busy(false, isNew ? "Добавить" : "Сохранить"); err.textContent = e2; return; }
      closeEditor(); afterChange(isNew ? "Добавил в календарь: " + title : "Сохранил: " + title);
    };
    let sure = false;
    del.onclick = async () => {
      if (!sure) { sure = true; del.classList.add("sure"); del.textContent = "Точно удалить?"; setTimeout(() => { if (document.body.contains(del) && !del.disabled) { sure = false; del.classList.remove("sure"); del.textContent = "Удалить"; } }, 4000); return; }
      busy(true);
      const e2 = await send("/api/calendar/delete", ref);
      if (e2) { busy(false, "Сохранить"); err.textContent = e2; sure = false; del.classList.remove("sure"); del.textContent = "Удалить"; return; }
      closeEditor(); afterChange("Удалил: " + ev.title);
    };
  }
  function closeEditor() { const b = $("calDlgBack"); if (b) b.remove(); }

  function afterChange(msg) {
    try { if (typeof notice === "function") { notice(msg); setTimeout(() => notice(""), 3500); } } catch (_) { }
    M.at = 0; loadMonth(true);
    // сервер обновляет данные календаря в фоне — забираем их через пару секунд
    [1500, 4000, 9000].forEach((ms) => setTimeout(() => { try { refreshDash(); } catch (_) { } }, ms));
  }

  calSig = ""; render();
})();
