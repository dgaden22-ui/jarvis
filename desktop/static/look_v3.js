/* Новый вид окна Джарвиса (23.12.2026, просьба пользователь): лента разделов слева, шапка в строку, балансы под чатами,
   справа только важное, дневная и ночная тема (меняется ТОЛЬКО вручную в настройках), крупнее текст, поиск Ctrl+K,
   карточки ответов, голосовой режим на весь экран, режимы окна голосом. Стили — look_v3.css.
   Место окон даёт layout(), его зовёт JLAY.applyLook() в index.html; старая раскладка не меняется.
   Прежний вид: «Настройки → Вид» или localStorage jarvis.look = {"on":false}. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = document.documentElement, KEY = "jarvis.look", RAIL = 88, SIDE = 260, COL = 344;
  const P = { on: true, day: false, big: false, thr: 0, tw: 0, hide: {} };
  try { Object.assign(P, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (_) { }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(P)); } catch (_) { } };
  const mk = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const btn = (x, c, fn) => { const b = mk("button", c, x); b.type = "button"; b.addEventListener("click", fn); return b; };

  if (!P.on) {                                   // прежний вид: только кнопка возврата
    const back = btn("Новый вид", "", () => { P.on = true; save(); location.reload(); });
    back.id = "lkBack";
    back.style.cssText = "font:inherit;font-size:12px;padding:4px 10px;border-radius:16px;border:1px solid var(--line-2);background:var(--fill);color:var(--text);cursor:pointer";
    const t = setInterval(() => { const h = $("hbar"); if (h) { h.append(back); clearInterval(t); } }, 500);
    window.JLOOK = { on: false };
    return;
  }

  // ------------------------------------------------------------ значки
  const I = {
    person: '<circle cx="12" cy="8" r="4"/><path d="M4 20.500c0-4 3.200-6 8-6s8 2 8 6"/>',
    chat: '<path d="M4 5h16v11H9l-5 4z"/>', clinic: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M12 8v8M8 12h8"/>',
    globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c5 5 5 12 0 17M12 3.5c-5 5-5 12 0 17"/>',
    cal: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>', chart: '<path d="M5 20V11M10 20V5M15 20v-6M20 20H3"/>',
    cam: '<rect x="3" y="7" width="12" height="10" rx="2"/><path d="M15 11l6-3v8l-6-3z"/>', kids: '<path d="M2.5 9.5L12 5l9.5 4.5L12 14zM6.5 11.5V16c3 2.5 8 2.5 11 0v-4.5"/>',
    tg: '<path d="M3 11.5L21 4l-3.5 16-6-5-3 3-.5-5z"/><path d="M8 13l9-6"/>', home: '<path d="M4 11l8-7 8 7v9H4z"/>',
    music: '<circle cx="7" cy="17.5" r="2.5"/><circle cx="17" cy="15.5" r="2.5"/><path d="M9.500 17.500V6l10-2v11.500"/>',
    gear: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>', find: '<circle cx="11" cy="11" r="6.500"/><path d="M16 16l4.500 4.500"/>',
    map: '<path d="M9 4L3 6v14l6-2l6 2l6-2V4l-6 2zM9 4v14M15 6v14"/>', warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v5M12 17.500v.1"/>', file: '<path d="M6 3h8l4 4v14H6zM14 3v4h4"/>', orb: '<circle cx="12" cy="12" r="8.500"/><circle cx="12" cy="12" r="3"/>',
    task: '<path d="M4 6l2 2 3-3M4 16l2 2 3-3M12 7h8M12 17h8"/>', plus: '<path d="M12 5v14M5 12h14"/>', panel: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M15 5v14"/>', list: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  };
  const svg = (n, s) => '<svg width="' + (s || 20) + '" height="' + (s || 20) + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + I[n] + "</svg>";

  // ------------------------------------------------------------ состояние и разделы
  const V = { page: "chat", tab: "view", side: false, col: false, sum: null, voice: false };
  const isOn = (o) => { try { return !!(window[o] && window[o].on); } catch (_) { return false; } };
  const press = (id, on) => { const b = $(id); if (b && b.classList.contains("on") !== on) b.click(); };
  const shown = (id) => { const e = $(id); return !!e && !e.hidden; };
  const SECT = {                                 // разделы со своей раскладкой: место отдаёт их layout()
    browser: { o: "JBR", set: (on) => press("brBtn", on) }, finance: { o: "JFIN", set: (on) => press("finBtn", on) },
    kids: { o: "JKIDS", set: (on) => press("kdBtn", on) }, telegram: { o: "JTG", set: (on) => press("tgBtn", on) },
  };
  const FULL = {                                 // разделы на всё место справа от ленты
    cams: { id: "ccWrap", set: (on) => window.JCCAM && (on ? JCCAM.open() : JCCAM.close()) },
  };
  const NAV = [["chat", "chat", "Чат"], ["browser", "globe", "Браузер"], ["personal", "person", "Личное"], ["plans", "map", "Планы"], 
    ["kids", "kids", "Дети"], ["telegram", "tg", "Телеграм"], ["home", "home", "Дом"], ["music", "music", "Музыка"], null, ["settings", "gear", "Настройки"]];
  const sect = () => Object.keys(SECT).find((k) => isOn(SECT[k].o)) || "";
  const full = () => Object.keys(FULL).find((k) => shown(FULL[k].id)) || "";
  const where = () => full() || sect() || V.page;

  function go(name, tab) {
    if (name === "plans" && where() === "plans" && window.JPLANS) JPLANS.home();
    if (name === "calendar" && window.JPERS) name = "personal";      // календарь живёт в «Личном» (25.12)
    if (name === "schedule") { go("clinic"); setTimeout(() => sched.scrollIntoView({ block: "nearest" }), 60); return; }   // расписание врачей живёт в «Клинике»
    const back = name === "chat" && !thread() && V.th;
    if (name !== "chat" && thread() && document.body.dataset.lk === "chat") { V.th = JTHREADS.cur || "list"; V.keep = true; JTHREADS.close(); V.keep = false; }   // окно задачи ждёт в чате
    if (V.side || V.col) { V.side = V.col = false; apply(); }
    if (back) setTimeout(() => { if (where() === "chat" && !thread()) reopen(back); }, 0);
    Object.keys(FULL).forEach((k) => { if (k !== name && shown(FULL[k].id)) FULL[k].set(false); });
    if (FULL[name]) { FULL[name].set(true); return mark(); }
    Object.keys(SECT).forEach((k) => { if (k !== name && isOn(SECT[k].o)) SECT[k].set(false); });
    if (SECT[name]) { V.page = "chat"; if (!isOn(SECT[name].o)) SECT[name].set(true); }
    else {
      V.page = name; if (tab) V.tab = tab;
      if (name === "home" || name === "evening") window.showTab("home");
      if (name === "clinic") window.refreshSummary();
    }
    apply();
    if (name === "chat") setTimeout(() => { const f = $("feedScroll"), c = $("cmd"); if (f) f.scrollTop = f.scrollHeight; if (c) c.focus(); }, 30);
  }
  const apply = () => { if (window.JLAY && JLAY.apply) { try { JLAY.apply(); } catch (e) { console.warn("[вид]", e); } } };
  function mark() {
    const w = where() === "calendar" ? "" : where();
    rail.querySelectorAll("button").forEach((b) => { const on = b.dataset.n === w; b.classList.toggle("on", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  }

  // ------------------------------------------------------------ место окон (зовёт JLAY.applyLook)
  function box(e, r) { e.hidden = !r; if (r) Object.assign(e.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" }); }
  function layout() {
    const W = window.innerWidth, H = window.innerHeight, s = sect(), pg = s ? "chat" : V.page, B = document.body;
    const area = { x: RAIL, y: 0, w: W - RAIL, h: H }, rects = {};
    let col = null, page = null, nav = null, colTgl = false, sideTgl = false;
    if (s) {
      let L = null;
      try { L = window[SECT[s].o].layout({}, area, 0); } catch (e) { console.warn("[вид]", e); }
      if (L && L.chat) rects.chat = L.chat;
    } else if (pg === "chat") {
      const side = W >= 900, dock = W >= RAIL + SIDE + COL + 420, right = dock, th = thread();
      sideTgl = !side; colTgl = !right; V.dock = dock;
      const cw = th ? wide(P.tw || (W - RAIL - SIDE) * 0.45) : COL;
      if (dock && th) document.documentElement.style.setProperty("--thw", cw + "px");
      if (side || V.side) rects.chats = { x: RAIL, y: 0, w: SIDE, h: H };
      const x = RAIL + (side ? SIDE : 0);
      rects.chat = { x: x, y: 0, w: W - x - (right ? cw : 0), h: H };
      if (right || (!dock && V.col)) col = { x: W - (right ? cw : COL), y: 0, w: right ? cw : COL, h: H };
    } else if (pg === "settings") {
      const nw = W >= 900 ? 232 : 176, x = RAIL + nw, w = W - x;
      nav = { x: RAIL, y: 0, w: nw, h: H };
      if (V.tab === "voice") rects.rightp = { x: x, y: 0, w: w, h: H };
      else if (V.tab === "sys") { const h = Math.round(w / 2); rects.rightp = { x: x, y: 0, w: h, h: H }; col = { x: x + h, y: 0, w: w - h, h: H }; }
      else page = { x: x, y: 0, w: w, h: H };
    } else {
      const cw = W >= 1000 ? Math.max(320, Math.min(440, Math.round(area.w * 0.28))) : 0, r = { x: RAIL + cw, y: 0, w: area.w - cw, h: H };
      if (cw) rects.chat = { x: RAIL, y: 0, w: cw, h: H };
      if (pg === "clinic" || pg === "personal" || pg === "plans") page = r; else if (pg === "home") rects.rightp = r;
      else if (pg === "evening") { const h = Math.round(r.w / 2); rects.rightp = { x: r.x, y: 0, w: h, h: H }; col = { x: r.x + h, y: 0, w: r.w - h, h: H }; }
      else col = r;
    }
    B.dataset.lk = s ? "sect" : pg === "chat" ? "chat" : "page";
    B.dataset.page = s ? "sect" : pg === "evening" ? "music" : pg;
    B.dataset.tab = V.tab;
    B.classList.toggle("lk-col", !!col); B.classList.toggle("lk-over", !!col && pg === "chat" && !s && !V.dock); B.classList.toggle("lk-dock", pg === "chat" && !s && V.dock); B.classList.toggle("lk-side", !!rects.chats && sideTgl);
    const lc = $("leftcol");
    if (col) Object.assign(lc.style, { left: col.x + "px", top: "0", width: col.w + "px", height: H + "px", right: "auto", bottom: "auto" });
    box(pageEl, page); box(navEl, nav); tSide.hidden = !sideTgl; tCol.hidden = !colTgl; tThr.hidden = pg !== "chat" || !!s; tThr.setAttribute("aria-pressed", String(!!thread())); tThr.title = thread() ? "Закрыть окно задачи" : "Открыть окно задачи агента"; dot();
    const cl = !!page && pg === "clinic"; pageEl.classList.toggle("cl", cl); pageEl.classList.toggle("pg", !!page && (pg === "personal" || pg === "plans"));
    if (window.JSCH && JSCH.on !== cl) { if (cl) { JSCH.today(); JSCH.open(); } else JSCH.close(); }
    if (page) drawPage(); if (nav) drawNav();
    mark();
    return { area: area, rects: rects };
  }

  // ------------------------------------------------------------ разметка
  root.classList.add("lk");
  root.classList.toggle("lk-day", !!P.day); root.classList.toggle("lk-big", !!P.big);
  const rail = mk("nav"); rail.id = "lkRail"; rail.setAttribute("aria-label", "Разделы");
  NAV.forEach((n) => {
    if (!n) return rail.append(mk("span", "sp"));
    const b = btn("", "", () => go(n[0])); b.dataset.n = n[0]; b.title = n[2]; b.innerHTML = svg(n[1]);
    b.append(mk("span", "", n[2]), mk("i")); rail.append(b);
  });
  const sched = mk("div"); sched.id = "lkSch"; const dayNav = window.JSCH ? JSCH.embed(sched) : mk("div");
  const pageEl = mk("section"); pageEl.id = "lkPage"; pageEl.hidden = true;
  const navEl = mk("nav"); navEl.id = "lkNav"; navEl.hidden = true;
  document.body.append(rail, pageEl, navEl);
  const tSide = btn("", "lkT", (e) => { e.stopPropagation(); V.side = !V.side; apply(); }), tCol = btn("", "lkT", (e) => { e.stopPropagation(); V.col = !V.col; apply(); }),
    tThr = btn("", "lkT", (e) => { e.stopPropagation(); V.side = V.col = false; if (window.JTHREADS) JTHREADS.toggle(); });
  // окно задачи агента: отдельный широкий чат справа от основного, как треды в Claude; открывается кнопкой в шапке, ширина и открытая задача запоминаются
  const thread = () => !!(window.JTHREADS && JTHREADS.on);
  const wide = (w) => { const m = window.innerWidth - RAIL - SIDE - 420; return Math.round(Math.min(m, Math.max(Math.min(440, m), w))); };
  const reopen = (x) => { if (x > 0) JTHREADS.open(x, 0, true); else JTHREADS.list(true); };
  function threadWidth(w, end) { if (!V.dock) return; P.tw = w; if (end) save(); apply(); }
  function dot() { const d = window.JAGENT && JAGENT.data(), n = d && ((d.questions || []).length || (d.threads || []).some((t) => t.unread)); tThr.classList.toggle("dot", !!n && !thread()); const w = (window.JAGENT && JAGENT.waiting) || 0; if (w && !thread()) tThr.dataset.n = w; else delete tThr.dataset.n; }
  let first = true;
  document.addEventListener("jagent", (e) => {
    dot();
    if (first && e.detail && e.detail.threads) { first = false; if (P.thr && !thread() && where() === "chat" && V.dock && (P.thr < 0 || e.detail.threads.some((t) => t.id === P.thr))) reopen(P.thr); }
  });
  document.addEventListener("jthread", (e) => { if (!V.keep) { V.th = 0; if (document.body.dataset.lk === "chat") { P.thr = e.detail.on ? e.detail.id || -1 : 0; save(); } } apply(); });
  tSide.innerHTML = svg("list"); tCol.innerHTML = svg("task"); tThr.innerHTML = svg("panel"); tSide.title = "Чаты и балансы"; tCol.title = "Агент и заметки"; tThr.setAttribute("aria-label", "Окно задачи агента");
  tSide.setAttribute("aria-label", tSide.title); tCol.setAttribute("aria-label", tCol.title);
  $("chatHead").prepend(tSide); $("chatHead").append(tCol, tThr);
  const find = btn("", "", () => pal(true)); find.id = "lkFind"; find.innerHTML = svg("find", 18); find.append(mk("span", "", "Поиск"), mk("kbd", "", "Ctrl K"));
  $("jNewChat").after(find);
  const att = mk("aside", "no"); att.id = "lkAtt";
  $("leftcol").prepend($("clock")); $("today").after(att);
  if (window.JPERS) { const nx = mk("aside", "no"); nx.id = "lkNext"; att.after(nx); JPERS.next(nx); }   // ближайшие события над заметками
  $("chat").append($("status"));
  const dateEl = $("clock").querySelector(".d"); dateEl.title = "Открыть календарь"; dateEl.addEventListener("click", () => go("calendar"));
  document.addEventListener("click", (e) => {          // шторки на небольшом окне закрываются щелчком мимо
    if ((V.side && !e.target.closest("#jSide")) || (V.col && !e.target.closest("#leftcol,#thDraw,#thView"))) { V.side = V.col = false; apply(); }
  });
  $("jSide").addEventListener("click", (e) => { if (e.target.closest(".crow,#jNewChat") && !["chat"].includes(V.page)) go("chat"); });
  (function bar(n) {                                   // «Мозг», «Агент», «Схема» — в шапку разговора
    const h = $("hbar");
    if (h) { tCol.before(h); if (window.JBAL) JBAL.place(); return; }
    if (n) setTimeout(() => bar(n - 1), 200);
  })(60);
  ["ccWrap"].forEach((id) => { const e = $(id); if (e) new MutationObserver(mark).observe(e, { attributes: true, attributeFilter: ["hidden"] }); });
  function badge() { const b = $("tgBtn") && $("tgBtn").querySelector("b"), i = rail.querySelector('[data-n="telegram"] i'), t = b && !b.hidden ? b.textContent.replace(/\D/g, "") : ""; if (i.textContent !== t) i.textContent = t; const p = rail.querySelector('[data-n="plans"] i'), n = window.JPLANS && JPLANS.count ? String(JPLANS.count) : ""; if (p && p.textContent !== n) p.textContent = n; }

  // ------------------------------------------------------------ шар: маленький в ленте, большой в голосовом режиме
  const big3 = orb.geometry, small3 = sphereGeometry(520, 1.55), blue = COLORS.idle.clone(), orange = new THREE.Color(1, 0.62, 0.2);
  COLORS.thinking.setRGB(0.68, 0.5, 1); COLORS.listening.setRGB(0.24, 0.95, 0.62); COLORS.speaking.setRGB(0.3, 0.75, 1);
  function orbView() {
    orb.geometry = V.voice ? big3 : small3;
    [core, ring, ring2, glow].forEach((o) => { o.visible = V.voice; });
    orbMat.uniforms.uSize.value = V.voice ? 3.2 : 1.6;
    camera.position.z = V.voice ? 6.8 : 4.7;
  }
  window.addEventListener("resize", orbView);
  const agentJob = () => { const d = window.JAGENT && JAGENT.data(); return (d && d.running && d.job) || null; };

  // ------------------------------------------------------------ голосовой режим
  const vo = mk("div"); vo.id = "lkVoice"; vo.hidden = true; vo.setAttribute("role", "dialog"); vo.setAttribute("aria-label", "Голосовой режим");
  const vs = mk("div", "st"), vy = mk("div", "you"), vh = mk("div", "him"), vb = mk("div", "bs"), vm = btn("", "", () => (live() ? jarvisLive.stop("") : setMic(!S.micOff)));
  vb.append(vm, btn("Свернуть", "", () => voice(false))); vo.append(vs, vy, vh, vb); document.body.append(vo);
  const live = () => !!(window.jarvisLive && jarvisLive.on);
  let vt = 0, vLast = "";
  const HEX = { idle: "#7cc9f0", listening: "#4be3a0", thinking: "#b79bff", speaking: "#46c8ff", agent: "#ffb86b" };
  function vtick() {
    const j = S.mode === "idle" && agentJob(), m = j ? "agent" : S.mode;
    vs.textContent = { idle: S.micOff ? "Микрофон выключен" : "Скажите «Джарвис»", listening: "Слушаю", thinking: "Думаю", speaking: "Говорю", agent: "Агент работает" }[m] || "";
    if (live() && m !== "speaking") vs.textContent = !jarvisLive.ready ? "Подключаюсь к Gemini…" : jarvisLive.busy ? "Выполняю" : "Слушаю, говорите";
    vo.style.setProperty("--c", HEX[m] || HEX.idle);
    vy.textContent = S.uiText || "";
    const t = String(S.uiReply || "").replace(/[*_#`]+/g, "").trim() || (j ? String(j.text || j.task || j.title || "") : "");
    if (t !== vLast) { const end = vh.scrollTop + vh.clientHeight > vh.scrollHeight - 60; vLast = t; vh.textContent = t; vh.classList.toggle("l", t.length > 260); if (end) vh.scrollTop = vh.scrollHeight; }
    vm.textContent = live() ? "Закончить разговор" : S.micOff ? "Включить микрофон" : "Выключить микрофон";
  }
  function voice(on) {
    if (V.voice === on) return;
    V.voice = on; vo.hidden = !on; root.classList.toggle("lk-voice", on);
    clearInterval(vt); if (on) { vtick(); vt = setInterval(vtick, 120); }
    resize(); orbView();
  }
  // щелчок по шару: живой разговор включает orbTap в index.html (он срабатывает раньше), здесь — только большой экран
  canvas.title = "Живой разговор с Gemini: нажмите и говорите, ещё раз — закончить";
  canvas.addEventListener("click", () => { if (window.jarvisLive) { V.live = live(); voice(V.live); } else voice(true); });
  document.addEventListener("jlive", (e) => { if (!e.detail.on && V.live) { V.live = false; voice(false); } });   // разговор кончился — экран закрывается

  // ------------------------------------------------------------ «Требует внимания»
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  function problems() {
    const s = V.sum || {}, e = s.err || {}, out = [], nas = (s.nas && s.nas.problems) || [];
    if (nas.length) out.push({ k: "nas", t: "Резервная копия на Synology не в порядке", d: nas.map(cap).join(". "), q: "Что не так с резервной копией на Synology и что мне делать? Ничего пока не меняй." });
    if (s.vpn && s.vpn.ok === false) out.push({ k: "vpn", t: "VPN-сервер не отвечает", d: "", q: "Проверь VPN-сервер: что с ним?" });
    if (false && e.clinic) out.push({ k: "1c", t: "1С не отвечает", d: "Цифры клиники могут быть старыми", q: "Почему не отвечает 1С?" });
    if (s.pc && s.pc.disk_free_gb != null && s.pc.disk_free_gb < 20) out.push({ k: "disk", t: "На диске мало места", d: "Свободно " + s.pc.disk_free_gb + " ГБ", q: "Чем занято место на диске и что можно убрать? Ничего не удаляй." });
    ((window.JBAL && JBAL.items()) || []).filter((x) => x.low && x.text).forEach((x) => out.push({ k: "bal" + x.id, t: x.id === "claude_sub" ? "Лимит Claude заканчивается" : "Заканчивается баланс: " + x.title, d: "Осталось " + x.text, url: x.url }));
    return out.filter((x) => !(P.hide[x.k] > Date.now()));
  }
  let attSig = "";
  const hideB = (fn) => { const b = btn("Скрыть", "lkB", fn); b.title = "Скрыть до завтра"; return b; };
  function drawAtt() {
    const l = problems(), sig = JSON.stringify(l);
    if (sig === attSig) return;
    attSig = sig; att.classList.toggle("no", !l.length);
    att.replaceChildren(mk("h3", "", "Требует внимания"), ...l.map((x) => {
      const w = mk("div"), r = mk("div", "i"), d = mk("div"), b = mk("div", "lkBs");
      r.innerHTML = svg("warn"); d.append(x.t); if (x.d) d.append(mk("small", "", x.d)); r.append(d);
      b.append(x.url ? btn("Открыть", "lkB", () => (window.JBR ? JBR.open(x.url) : window.open(x.url, "_blank", "noopener"))) : btn("Разобраться", "lkB", () => ask(x.q)),
        hideB(() => { const t = new Date(); t.setDate(t.getDate() + 1); t.setHours(6, 0, 0, 0); P.hide[x.k] = +t; save(); drawAtt(); }));
      w.append(r, b); return w;
    }));
  }
  function ask(q) { go("chat"); window.send(q, true); }

  // ------------------------------------------------------------ цифры клиники: страница и карточка
  const nf = (x) => x == null ? "—" : Math.round(x).toLocaleString("ru-RU"), rub = (x) => x == null ? "—" : nf(x) + " ₽";
  const nums = (l) => { const g = mk("div", "lkN"); l.forEach(([v, t, w]) => { const d = mk("div", w ? "w" : ""); d.append(mk("b", "", v), mk("span", "", t)); g.append(d); }); return g; };
  const bars = (l) => { const m = Math.max(1, ...l.map((x) => x[1])); return l.map(([n, v, t]) => { const r = mk("div", "lkR"), i = mk("i"); i.style.setProperty("--w", Math.round(Math.max(0, v) / m * 100) + "%"); const s = mk("span", "", n); s.title = n; r.append(s, i, mk("em", "", t)); return r; }); };
  const count = (d) => d.n != null ? d.n : d.visits || 0;
  const doctors = (c) => (c.doctors || []).slice().sort((a, b) => count(b) - count(a));
  const ago = (t) => { if (!t) return ""; const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? "обновлено только что" : m < 60 ? "обновлено " + m + " мин назад" : "обновлено в " + new Date(t * 1000).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" }); };
  const people = (c) => [[nf(c.booked), "записано"], [nf(c.visits), "принято"], [nf(c.first), "первичных"], [nf(c.noshow), "неявки", c.noshow > 0]];
  const row = (...b) => { const r = mk("div", "lkBs"); r.append(...b); return r; };
  function drawPage() {
    if (V.page === "personal") { pageEl.dataset.sig = "personal"; return window.JPERS && JPERS.show(pageEl); }
    if (V.page === "plans") { pageEl.dataset.sig = "plans"; return window.JPLANS && JPLANS.show(pageEl); }
    const s = V.sum || {}, c = s.clinic, sig = V.page + V.tab + JSON.stringify([P.day, P.big, V.page === "clinic" ? [c, (s.at || {}).clinic, (s.err || {}).clinic, V.day, V.days[V.day], iso()] : 0]);
    if (pageEl.dataset.sig === sig) return;
    pageEl.dataset.sig = sig;
    if (V.page === "settings") return V.tab === "links" ? drawLinks() : drawView();
    const f = V.day !== iso(), d = f ? V.days[V.day] || {} : { c: c && c.date && c.date !== iso() ? null : c, at: (s.at || {}).clinic, err: (s.err || {}).clinic }, x = d.c, ahead = V.day > iso(), top = mk("div", "lkTop"), D = new Date(V.day + "T12:00:00");
    const near = Math.round((D - new Date(iso() + "T12:00:00")) / 864e5), name = { "-1": "вчера", 0: "сегодня", 1: "завтра" }[near];
    cT.textContent = "Клиника " + (name || D.toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: D.getFullYear() === new Date().getFullYear() ? undefined : "numeric" }).replace(" г.", ""));
    cS.textContent = [D.toLocaleDateString("ru-RU", name ? { weekday: "long", day: "numeric", month: "long" } : { weekday: "long" }), x ? ago(d.at) : ""].filter(Boolean).join(" · ");
    const pc = (v) => v == null ? "—" : Math.round(v > 1.5 ? v : v * 100) + "%", hrs = (l) => l.some((r) => r.free != null) ? nf(l.reduce((a, r) => a + (r.free || 0), 0)) + " ч" : "—";
    if (!x) { top.append(mk("p", "", d.err ? "1С не отвечает. " + (f ? "Нажмите «Обновить»." : "Попробую ещё раз через минуту.") : "Загружаю из 1С…")); const o = pageEl.querySelector(".lkTop"); if (o && !d.err) top.style.minHeight = o.offsetHeight + "px"; }   // высота прежняя: страница не прыгает
    else top.append(tiles(ahead ? [[nf(x.booked), "записано"], [nf(x.first), "первичных"], [pc(x.fill), "заполнено"], [hrs(x.doctors || []), "свободно"]]
      : [[nf(x.booked), "записано"], [nf(x.visits), "принято"], [nf(x.first), "первичных"], [pc(x.fill), "заполнено"],
        [rub(x.revenue), "выручка"], [rub(x.avg_check), "средний чек"], [nf(x.noshow), "неявки", x.noshow > 0], [nf(x.cancel), "отменено", x.cancel > 0]]), table(x, ahead));
    if (sched.parentNode === pageEl) sched.previousSibling.replaceWith(top);   // шапка с выбором дня и прокрутка расписания не сбиваются
    else pageEl.replaceChildren(cH, top, sched);
  }
  // шапка «Клиники»: один выбор дня и для цифр, и для расписания (просьба пользователь 23.12)
  const iso = () => { const d = new Date(); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
  V.day = iso(); V.days = {};
  const cH = mk("h2"), cT = mk("span"), cS = mk("small"); dayNav.classList.add("lkDay");
  cH.append(cT, dayNav, cS, row(btn("Финансы", "lkB", () => go("finance")), btn("Обновить", "lkB", () => { if (V.day === iso()) { window.refreshSummary(true); setTimeout(window.refreshSummary, 6000); } else loadDay(true); JSCH.reload(); })));
  let dayT = 0;
  function loadDay(force) {
    const k = V.day; clearTimeout(dayT);
    const had = V.days[k]; if (k === iso() || (!force && had && had.c && Date.now() / 1000 - had.at < 300)) return drawPage();
    if (!had || !had.c) V.days[k] = {};
    drawPage();
    dayT = setTimeout(async () => {                      // листают быстро: 1С спрашиваем только про последний день
      try { const q = await fetch("/api/clinic/day?date=" + k, { cache: "no-store" }), j = await q.json(); if (!q.ok) throw new Error(j.error); V.days[k] = { c: j, at: j.at }; }
      catch (e) { V.days[k] = Object.assign({}, had && had.c ? had : {}, { err: String(e.message || e) }); }
      if (V.page === "clinic" && !pageEl.hidden) drawPage();
    }, force ? 0 : 300);
  }
  document.addEventListener("jschdoc", (e) => { V.doc = e.detail; pageEl.querySelectorAll(".lkTb tr[data-doc]").forEach((r) => r.setAttribute("aria-selected", String(r.dataset.doc === V.doc))); });
  document.addEventListener("jschday", (e) => { V.day = e.detail; if (V.page === "clinic" && !pageEl.hidden) loadDay(); });
  const tiles = (l) => { const g = mk("div", "lkC"); l.forEach(([v, t, w]) => { const d = mk("div", w ? "w" : ""); d.append(mk("span", "", t), mk("b", "", v)); g.append(d); }); return g; };
  function table(c, ahead) {
    const l = doctors(c), t = mk("table", "lkTb"), hd = mk("tr"), sum = (f) => l.reduce((a, x) => a + (f(x) || 0), 0), m = Math.max(1, ...l.map(count)), wrap = mk("div", "lkTw");
    const line = (v, tag, cls) => { const r = mk("tr", cls); v.forEach((x, i) => { const d = mk(tag, i === 1 ? "g" : "", typeof x === "string" ? x : null); if (typeof x !== "string") d.append(x); r.append(d); }); return r; };
    const bar = (v) => { const i = mk("i"); i.style.setProperty("--w", Math.round(v / m * 100) + "%"); return i; };
    ["Врач", "Загрузка", "Записано", ...(ahead ? ["Свободно"] : ["Принято", "Выручка"])].forEach((x, i) => { const th = mk("th", i === 1 ? "g" : "", x); th.scope = "col"; hd.append(th); });
    const pickDoc = (r, x) => {                        // щелчок по врачу: ниже его неделя
      r.dataset.doc = x.name; r.tabIndex = 0; r.title = "Показать неделю врача"; r.setAttribute("aria-selected", String(x.name === V.doc));
      const f = () => { JSCH.doc(x.name); sched.scrollIntoView({ block: "nearest", behavior: "smooth" }); };
      r.addEventListener("click", f); r.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); f(); } }); return r;
    };
    t.append(hd, ...l.map((x) => pickDoc(line([x.name, bar(count(x)), nf(count(x)), ...(ahead ? [x.free == null ? "—" : nf(x.free) + " ч"] : [nf(x.visits || 0), rub(x.revenue || 0)])], "td"), x)));
    if (l.length) t.append(line(["Всего", "", nf(sum(count)), ...(ahead ? [nf(sum((x) => x.free)) + " ч"] : [nf(sum((x) => x.visits)), rub(sum((x) => x.revenue))])], "td", "s")); else t.append(line(["Записей на этот день нет", "", "", ...(ahead ? [""] : ["", ""])], "td"));
    wrap.append(t); return wrap;
  }
  const say = (q) => window.send(q, true);             // вопрос с открытой страницы: чат уже рядом

  // ------------------------------------------------------------ настройки
  const TABS = [["view", "Вид"], ["voice", "Голос и ответы"], ["links", "Скиллы и подключения"], ["sys", "Системы"]];
  function drawNav() {
    navEl.replaceChildren(mk("b", "", "Настройки"), ...TABS.map(([k, t]) => btn(t, V.tab === k ? "on" : "", () => { V.tab = k; if (k === "voice") window.showTab("set"); if (k === "sys") window.showTab("sum"); apply(); })),
      btn("Что умеет Джарвис", "", () => $("helpBtn").click()));
  }
  function opt(title, note, l, cur, fn) {
    const o = mk("div", "lkO"), t = mk("div", "", title), g = mk("div", "lkS"); t.append(mk("small", "", note)); g.setAttribute("role", "group"); g.setAttribute("aria-label", title);
    l.forEach(([v, n]) => { const b = btn(n, "", () => fn(v)); b.setAttribute("aria-pressed", String(v === cur)); g.append(b); });
    o.append(t, g); return o;
  }
  const act = (title, note, text, fn) => { const o = mk("div", "lkO"), t = mk("div", "", title); t.append(mk("small", "", note)); o.append(t, btn(text, "lkB", fn)); return o; };
  function drawView() {
    pageEl.replaceChildren(mk("h2", "", "Вид"),
      opt("Тема", "Меняется только здесь, сама не переключается", [[false, "Ночная"], [true, "Дневная"]], !!P.day, (v) => { P.day = v; look(); }),
      opt("Размер текста", "Во всём окне", [[false, "Обычный"], [true, "Крупный"]], !!P.big, (v) => { P.big = v; look(); }),
      act("Уведомления Windows", "Когда задача агента готова или он ждёт ответа, а окно Джарвиса свёрнуто или закрыто другим", { granted: "Проверить", denied: "Запрещены в браузере" }[window.JNOTE && JNOTE.state()] || "Разрешить", () => JNOTE.ask(true).then(() => { pageEl.dataset.sig = ""; drawPage(); })),
      act("Корзина", "Удалённые чаты и задачи хранятся 30 дней", "Открыть", () => JTRASH.open()),
      act("Голосовой режим", "Большой шар и субтитры на весь экран. Закрыть: Esc", "Открыть", () => voice(true)),
      act("Прежний вид окна", "Вернуться сюда можно кнопкой «Новый вид» в шапке", "Включить", () => { P.on = false; save(); location.reload(); }));
  }
  function drawLinks() {
    pageEl.replaceChildren(mk("h2", "", "Скиллы и подключения"),
      act("Скиллы", "Инструкции, как Джарвису делать определённую работу", "Открыть", () => $("jfSkBtn") && $("jfSkBtn").click()),
      act("MCP", "Подключённые сервисы и инструменты", "Открыть", () => $("mcpBtn") && $("mcpBtn").click()),
      act("Телефон", "Приложение Джарвиса на телефоне", "Открыть", () => $("phoneBtn") && $("phoneBtn").click()));
  }
  function look() { save(); root.classList.toggle("lk-day", P.day); root.classList.toggle("lk-big", P.big); repaint(true); apply(); if (typeof window.growCmd === "function") window.growCmd(); }

  // ------------------------------------------------------------ старые стили окна: мельче 13 px не бывает, дневные цвета
  const orig = new Map();
  const hsl = (r, g, b) => { r /= 255; g /= 255; b /= 255; const x = Math.max(r, g, b), n = Math.min(r, g, b), l = (x + n) / 2, d = x - n; if (!d) return [0, 0, l]; return [(x === r ? (g - b) / d + (g < b ? 6 : 0) : x === g ? (b - r) / d + 2 : (r - g) / d + 4) * 60, d / (1 - Math.abs(2 * l - 1)), l]; };
  function day(c) {                                    // тёмное → светлое и наоборот, оттенок остаётся
    let r, g, b, a = 1;
    if (c[0] === "#") { let h = c.slice(1); if (h.length < 6) h = h.replace(/./g, "$&$&"); [r, g, b] = [0, 2, 4].map((i) => parseInt(h.substr(i, 2), 16)); if (h.length > 6) a = parseInt(h.substr(6, 2), 16) / 255; }
    else { const m = c.match(/[\d.]+/g); if (!m || m.length < 3) return c; [r, g, b] = m.map(Number); if (m[3] != null) a = +m[3]; }
    let [h, s, l] = hsl(r, g, b);
    l = l < 0.25 ? 1 - l * 0.35 : l < 0.5 ? 0.91 - (l - 0.25) * 1.96 : 0.42 - (l - 0.5) * 0.62;
    if (l > 0.8) s *= 0.4;
    return "hsla(" + Math.round(h) + "," + Math.round(Math.min(1, s) * 100) + "%," + Math.round(l * 100) + "%," + Math.round(a * 1000) / 1000 + ")";
  }
  const COLOR = /#[0-9a-f]{3,8}\b|rgba?\([^)]*\)/gi;
  function convert(text) {
    const keep = []; text = text.replace(/url\((?:"[^"]*"|'[^']*'|[^)]*)\)/g, (u) => "\u0001" + (keep.push(u) - 1) + "\u0001");
    const add = P.big ? 2 : 0;
    return text.split(";").map((d) => {
      const i = d.indexOf(":"); if (i < 0) return d;
      const k = d.slice(0, i).trim().toLowerCase(); let v = d.slice(i + 1);
      if (k === "font-size" || k === "font") v = v.replace(/([\d.]+)px/, (_, n) => (+n < 2 ? n : Math.max(13, +n) + (+n <= 20 ? add : 0)) + "px");
      else if (k === "text-transform" && /uppercase/.test(v)) v = v.replace("uppercase", "none");
      else if (k === "letter-spacing") v = v.replace(/[\d.]+(em|px)/, "0px");
      if (P.day) { if (k === "text-shadow") v = " none" + (/!important/.test(v) ? " !important" : ""); else if (k === "box-shadow") v = v.replace(/rgba\(0, 0, 0, ([\d.]+)\)/g, (_, a) => "rgba(30,60,80," + (a * 0.3).toFixed(2) + ")").replace(/#[0-9a-f]{3,8}\b/gi, day); else v = v.replace(COLOR, day); }
      return k + ":" + v;
    }).join(";").replace(/\u0001(\d+)\u0001/g, (_, n) => keep[n]);
  }
  function walk(rules, again) {
    for (const r of rules) {
      if (r.style && !(r instanceof CSSFontFaceRule)) {
        const known = orig.has(r);
        if (known && !again) continue;
        const src = known ? orig.get(r) : r.style.cssText; if (!known) orig.set(r, src);
        const out = convert(src); if (out !== r.style.cssText) r.style.cssText = out;
      }
      if (r.cssRules && r.cssRules.length) walk(r.cssRules, again);
    }
  }
  function repaint(again) { for (const s of document.styleSheets) { if (s.href) continue; try { walk(s.cssRules, again); } catch (e) { console.warn("[вид]", e); } } }
  let rp = 0;
  const later = () => { clearTimeout(rp); rp = setTimeout(() => repaint(false), 40); };
  new MutationObserver((l) => { if (l.some((m) => [...m.addedNodes].some((n) => n.nodeName === "STYLE"))) later(); }).observe(root, { childList: true, subtree: true });
  repaint(true);

  // ------------------------------------------------------------ карточки ответов
  const LONG = /(сделай|создай|напиши|подготовь|собери|отч[её]т|презентац|таблиц|агент|построй|найди|поставь|добавь|запиши|перенеси|удали|напомни)/i;
  function kindOf(q) {
    q = String(q || ""); if (q.length > 110 || LONG.test(q)) return null;
    if (/погод|градус|дожд|снег|(холодно|тепло) (ли )?(на улице|сегодня|завтра)/i.test(q)) return { k: "weather" };
    const past = /вчера|прошл/i.test(q), wide = /недел|месяц|(^|\s)год/i.test(q);
    if (/финанс|расход|прибыл|доход|выручк/i.test(q) && !/вчера/i.test(q)) { const p = /прошл\S* месяц/i.test(q) ? "last_month" : /недел/i.test(q) ? "week" : /месяц/i.test(q) ? "month" : /(^|\s)год/i.test(q) ? "year" : "today"; if (!/прошл/i.test(q) || p === "last_month") return { k: "finance", p: p }; }
    if (/клиник|неявк|не приш[её]?л|(сколько|кто).{0,20}(запис|при[её]м|пациент|первичн)/i.test(q) && !past && !wide && !/завтра/i.test(q)) return { k: "clinic" };
    if (/календар|встреч|(что|какие|есть).{0,25}(планы|дела|событи)|что у меня (сегодня|завтра)/i.test(q) && !past) return { k: "calendar", d: /завтра/i.test(q) ? "tomorrow" : wide ? "week" : "today" };
    return null;
  }
  const getJ = async (u) => { const r = await fetch(u, { cache: "no-store" }), d = await r.json(); if (!r.ok || d.error) throw new Error(d.error || r.status); return d; };
  const shell = (t, note) => { const c = mk("div", "lkCard"), h = mk("div", "h", t); if (note) h.append(mk("small", "", note)); c.append(h); return c; };
  const DAY = (s) => new Date(s + "T12:00").toLocaleDateString("ru-RU", { weekday: "short", day: "numeric" });
  const CARD = {
    async clinic() {
      const s = await getJ("/api/summary"), c = s.clinic; if (!c) return null;
      const e = shell("Клиника сегодня", ago((s.at || {}).clinic));
      e.append(nums(people(c)), ...bars(doctors(c).slice(0, 6).map((x) => [x.name, count(x), nf(count(x)) + " зап."])), row(btn("Открыть записи", "lkB p", () => go("schedule")), btn("Вся клиника", "lkB", () => go("clinic")))); return e;
    },
    async weather() {
      const w = await getJ("/api/look/weather"), e = shell("Погода" + (w.city ? ", " + w.city : ""), w.desc), sg = (t) => (t > 0 ? "+" : "") + t + "°";
      const strip = (l) => { const d = mk("div", "lkW"); l.forEach(([a, b, c]) => { const i = mk("div", "", a); i.append(mk("b", "", b)); if (c) i.append(c); d.append(i); }); return d; };
      e.append(nums([[sg(w.temp), "сейчас"], [sg(w.feels), "ощущается"], [w.wind + " м/с", "ветер"]]), strip(w.hours.map((x) => [x.h, sg(x.t)])), strip(w.days.map((x) => [DAY(x.date), sg(x.max), sg(x.min) + (x.rain >= 30 ? ", осадки " + x.rain + "%" : "")]))); return e;
    },
    async calendar(o) {
      const d = (await getJ("/api/dashboard")).calendar; if (!d) return null;
      const l = d[o.d]; if (!Array.isArray(l)) return null;
      const e = shell("Календарь: " + { today: "сегодня", tomorrow: "завтра", week: "неделя" }[o.d]);
      l.slice(0, 8).forEach((x) => { const r = mk("div", "ev"); const t = new Date(x.start * 1000); r.append(mk("b", "", (o.d === "week" ? t.toLocaleDateString("ru-RU", { weekday: "short" }) + " " : "") + (x.all_day ? "весь день" : t.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" }))), mk("span", "", x.title || "Событие")); e.append(r); });
      if (!l.length) e.append(mk("div", "ev", o.d === "today" ? "Больше событий нет" : "Событий нет"));
      e.append(row(btn("Открыть календарь", "lkB p", () => go("calendar")))); return e;
    },
    async finance(o) {
      const d = await getJ("/api/finance/summary?preset=" + o.p), t = d.totals; if (!t) return null;
      const e = shell("Финансы: " + String((d.period || {}).label || "").toLowerCase(), ago(d.updated));
      e.append(nums([[rub(t.income), "доходы"], [rub(t.expenses), "расходы"], [rub(t.profit), "прибыль", t.profit < 0]]),
        ...bars(((d.expenses || {}).groups || []).filter((g) => g.total > 0).sort((a, b) => b.total - a.total).slice(0, 5).map((g) => [g.name, g.total, rub(g.total)])), row(btn("Открыть финансы", "lkB p", () => go("finance")))); return e;
    },
  };
  let want = null;
  function placeCard() {                               // карточка встаёт под ответ на этот вопрос
    if (!want || !want.el || want.el.isConnected) return;
    if (Date.now() - want.t > 180000) { want = null; return; }
    const us = [...document.querySelectorAll("#feedList .msg.user")].reverse().find((m) => String(m.__raw || m.textContent).startsWith(want.q));
    if (!us) return;
    let a = us.nextElementSibling; while (a && !a.matches(".msg.assistant:not(.pending)")) { if (a.matches(".msg.user")) return; a = a.nextElementSibling; }
    if (!a || a.id === "pendingMsg") return;
    a.after(want.el); const f = $("feedScroll"); if (f.scrollHeight - f.scrollTop - f.clientHeight < want.el.offsetHeight + 160) f.scrollTop = f.scrollHeight;
  }
  new MutationObserver(placeCard).observe($("feedList"), { childList: true });

  // ------------------------------------------------------------ режимы окна словами: «режим клиника», «режим вечер»
  const MODES = [[/^клиник[аиу]$/, "clinic", "Открыл клинику"], [/^вечер(а|ний)?$/, "evening", "Вечерний режим: дом и музыка"], [/^(обычный|чата?|разговора?)$/, "chat", "Обычный вид окна"], [/^голос(а|овой)?$/, "voice", "Голосовой режим"]];
  const send0 = window.send;
  window.send = function (text, typed) {
    const q = String(text || "").trim(), m = q.toLowerCase().match(/^(?:джарвис[,\s]+)?(?:включи\s+|открой\s+)?режим\s+([а-яё]+)[.!]?$/), md = m && !ATT.length && MODES.find((x) => x[0].test(m[1]));
    if (md) {
      S.awaiting = false; showYou(typed ? "" : q); setMode("idle"); if (md[1] === "voice") voice(true); else { voice(false); go(md[1]); }
      svcToast(md[2]); resumeRec(); return Promise.resolve();
    }
    const k = ATT.length ? null : kindOf(q);
    want = null;
    if (k) { const w = want = { q: q, t: Date.now(), el: null }; CARD[k.k](k).then((el) => { if (el && want === w) { w.el = el; placeCard(); } }).catch((e) => console.warn("[карточка]", e)); }
    return send0.apply(this, arguments);
  };

  // ------------------------------------------------------------ поиск и команды Ctrl+K
  const pl = mk("div"), pb = mk("div"), pi = mk("input"), pu = mk("ul"); pl.id = "lkPal"; pl.hidden = true;
  pl.setAttribute("role", "dialog"); pl.setAttribute("aria-label", "Поиск"); pi.placeholder = "Чат, слова из переписки, файл или команда"; pi.setAttribute("aria-label", pi.placeholder); pi.setAttribute("aria-controls", "lkPalL"); pu.id = "lkPalL"; pu.setAttribute("role", "listbox");
  pb.append(pi, pu); pl.append(pb); document.body.append(pl);
  let opts = [], sel = 0, found = null, pseq = 0, ptm = 0, before = null;
  const norm = (s) => String(s).toLowerCase().replace(/ё/g, "е");
  const CMDS = [["plus", "Новый чат", () => { go("chat"); jarvisSidebar.newChat(); }], ["orb", "Голосовой режим", () => voice(true)], ["home", "Вечерний режим: дом и музыка", () => go("evening")],
    ["cal", "Календарь", () => go("calendar")], ["gear", "Сменить тему: дневная или ночная", () => { P.day = !P.day; look(); }], ["gear", "Настройки голоса", () => { window.showTab("set"); go("settings", "voice"); }],
    ["gear", "Скиллы", () => $("jfSkBtn").click()], ["gear", "MCP", () => $("mcpBtn").click()], ["task", "Проверить системы и бэкапы", () => { window.showTab("sum"); go("settings", "sys"); }]];
  function palDraw() {
    const q = pi.value.trim(), w = norm(q).split(/\s+/).filter(Boolean), hit = (t) => w.every((x) => norm(t).includes(x)), G = [];
    G.push(["Команды", CMDS.filter((c) => hit(c[1]))]);
    G.push(["Разделы", NAV.filter((n) => n && hit(n[2])).map((n) => [n[1], n[2], () => go(n[0])])]);
    if (q && found && found.q === q) {
      G.unshift(["Чаты", found.chats.map((c) => ["chat", c.title, () => { go("chat"); jarvisSidebar.openChat({ id: c.id, title: c.title }, c.text ? q : ""); }, when(c.t), c.text])],
        ["Задачи агента", found.threads.map((t) => ["task", t.title, () => JTHREADS.open(t.id), when(t.t), t.text])],
        ["Файлы", found.files.map((f) => ["file", f.name, () => openFile(f.path), f.folder])]);
    }
    if (q) G.push(["Джарвис", [["send", "Спросить: " + q, () => ask(q)]]]);
    opts = []; pu.replaceChildren();
    G.forEach(([t, l]) => { if (!l.length) return; pu.append(mk("li", "g", t)); l.forEach((o) => { const li = mk("li", "o"), n = opts.length; li.innerHTML = svg(I[o[0]] ? o[0] : "chat", 18); li.append(mk("span", "", o[1])); if (o[4]) li.lastChild.append(mk("em", "", o[4])); if (o[3]) li.append(mk("small", "", o[3])); li.setAttribute("role", "option"); li.id = "lkO" + n; li.addEventListener("click", () => run(n)); li.addEventListener("mousemove", () => { if (sel !== n) pick(n, true); }); opts.push([li, o[2]]); pu.append(li); }); });
    pick(0);
  }
  const when = (t) => t ? new Date(t * 1000).toLocaleDateString("ru-RU", { day: "numeric", month: "short" }) : "";
  function pick(n, still) { sel = Math.max(0, Math.min(opts.length - 1, n)); opts.forEach((o, i) => o[0].setAttribute("aria-selected", String(i === sel))); if (opts[sel]) { pi.setAttribute("aria-activedescendant", "lkO" + sel); if (!still) opts[sel][0].scrollIntoView({ block: "nearest" }); } }
  function run(n) { const o = opts[n]; pal(false); if (o) o[1](); }
  function pal(on) { if (on === !pl.hidden) return; pl.hidden = !on; if (on) { before = document.activeElement; pi.value = ""; found = null; palDraw(); pi.focus(); } else if (before && before.focus) before.focus(); }
  async function openFile(p) {
    try { const r = await fetch("/api/look/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: p }) }); if (!r.ok) throw new Error((await r.json()).error || "не открылся"); }
    catch (e) { svcToast("Файл не открылся: " + e.message); }
  }
  pi.addEventListener("input", () => {
    palDraw(); const q = pi.value.trim(), my = ++pseq; clearTimeout(ptm);
    if (q.length > 1) ptm = setTimeout(async () => { try { const d = await getJ("/api/look/search?q=" + encodeURIComponent(q)); if (my === pseq) { found = Object.assign({ q: q }, d); palDraw(); } } catch (e) { console.warn("[поиск]", e); } }, 140);
  });
  pl.addEventListener("mousedown", (e) => { if (e.target === pl) pal(false); });
  window.addEventListener("keydown", (e) => {
    if (e.ctrlKey && !e.shiftKey && !e.altKey && e.code === "KeyK") { e.preventDefault(); e.stopImmediatePropagation(); pal(pl.hidden); return; }
    if (!pl.hidden) {
      const f = { Escape: () => pal(false), Enter: () => run(sel), ArrowDown: () => pick(sel + 1), ArrowUp: () => pick(sel - 1) }[e.key];
      if (f && !e.isComposing) { e.preventDefault(); f(); }
      e.stopPropagation(); return;
    }
    if (V.voice && e.key === "Escape") voice(false);
  }, true);

  // ------------------------------------------------------------ данные и запуск
  const rs = window.renderSummary;
  window.renderSummary = function (j) { V.sum = j; try { rs(j); } finally { drawAtt(); if (!pageEl.hidden) drawPage(); } };
  document.addEventListener("jbalance", drawAtt);
  function tick() {
    badge();
    COLORS.idle.copy(agentJob() ? orange : blue);
const pl = $("player"), ya = $("ymNow") && $("ymNow").querySelector(".a"), yt = pl.classList.contains("video") || (typeof MQ !== "undefined" && !!MQ.on);
    document.body.classList.toggle("lk-music", yt || (!!ya && !!ya.textContent && !/не играет/i.test(ya.textContent)));
  }
  setInterval(tick, 1500);
  setInterval(() => { if (!document.hidden) window.refreshSummary(); }, 60000);
  window.JLOOK = { on: true, threadWidth: threadWidth, layout: layout, go: go, voice: voice, find: () => pal(true), where: where };
  if (window.JBAL) JBAL.place();
  resize(); orbView(); apply(); tick();
  [600, 2500, 6000].forEach((t) => setTimeout(() => { apply(); badge(); }, t));
})();
