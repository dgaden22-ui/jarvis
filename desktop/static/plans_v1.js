/* Страница «Планы» (31.12.2026, просьба пользователь): поездки, ночные отчёты и пересказы. Одна кнопка в левой ленте, число на ней — непрочитанное.
   Открывает look_v3.js: JPLANS.show(страница); число — JPLANS.count. Сервер — plugins/plans.py (/api/plans…). Стили — plans_v1.css, окно правки — .ps-d из personal_v1.css. */
(function () {
  "use strict";
  const mk = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const btn = (x, c, fn) => { const b = mk("button", c, x); b.type = "button"; b.addEventListener("click", fn); return b; };
  const plural = (n, a, b, c) => (n % 10 === 1 && n % 100 !== 11 ? a : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? b : c);
  const toast = (t) => { if (window.svcToast) window.svcToast(t); };
  const D = (s) => { const p = s.slice(0, 10).split("-").map(Number); return new Date(p[0], p[1] - 1, p[2]); };
  const fmt = (s, o) => D(s).toLocaleDateString("ru-RU", o);
  const dm = (s) => fmt(s, { day: "numeric", month: "long" }), dms = (s) => D(s).getDate() + " " + ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"][D(s).getMonth()], wd = (s) => fmt(s, { weekday: "long" });
  const hm = (s) => s.slice(11, 16).replace(/^0/, "");
  const KIND = { avia: "Самолёт", rail: "Поезд", bus: "Автобус", car: "Машина", ship: "Теплоход" };
  const BY = { avia: "самолётом", rail: "поездом", bus: "автобусом", car: "на машине", ship: "теплоходом" };
  const I = {
    avia: '<path d="M21 3L3 10.500l6.500 2.500L20 4M9.500 13v6l3-3.500M21 3l-5.500 15-6-5"/>', rail: '<rect x="6" y="3" width="12" height="14" rx="3"/><path d="M6 11h12M9 21l2-4M15 21l-2-4M9 14h.1M15 14h.1"/>',
    bus: '<rect x="4" y="5" width="16" height="12" rx="2"/><path d="M4 11h16M8 17v2M16 17v2"/>', car: '<path d="M4 16v-4l2-5h12l2 5v4zM4 12h16M7 16v2M17 16v2"/>', ship: '<path d="M3 14h18l-3 5H6zM6 14V8h12v6M10 8V4h4v4"/>',
    hotel: '<path d="M3 19V6M3 16h18v3M21 16v-3a3 3 0 00-3-3h-8v6"/><circle cx="6.500" cy="11.500" r="1.700"/>', check: '<path d="M5 12.500l4.500 4.500L19 7"/>', file: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"/>',
    report: '<path d="M20 14.500A8.500 8.500 0 119.500 4a7 7 0 0010.500 10.500z"/>', video: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M10.500 9.500v5l4-2.500z"/>', article: '<path d="M4 6h16M4 11h16M4 16h10"/>',
    cal: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>', up: '<path d="M12 16V5M7 9.500L12 4.500l5 5M5 20h14"/>', sun: '<circle cx="12" cy="12" r="3.500"/><path d="M12 4v2M12 18v2M4 12h2M18 12h2"/>',
  };
  const ic = (n, s) => { const e = mk("i", "ic"); e.innerHTML = '<svg width="' + (s || 19) + '" height="' + (s || 19) + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (I[n] || I.file) + "</svg>"; return e; };

  async function call(url, body) {
    let r, j = {};
    try { r = await fetch("/api/plans" + url, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }); }
    catch (_) { throw new Error("Джарвис не отвечает. Попробуйте ещё раз."); }
    try { j = await r.json(); } catch (_) { }
    if (!r.ok) throw new Error(typeof j.error === "string" ? j.error : "Не получилось, попробуйте ещё раз.");
    return body ? j.result || {} : j;
  }

  const V = { at: "list", id: null, d: null, trip: null, wx: null, text: null, got: 0, err: "", busy: false, all: false, sig: "", think: {} };
  const root = mk("div", "pn");
  root.addEventListener("keydown", (e) => e.stopPropagation());      // клавиши окна не срабатывают, пока работаем здесь
  let page = null;
  const top = () => { if (page) page.scrollTop = 0; };

  async function load() {
    V.busy = true; V.got = Date.now();
    try { V.d = await call(""); V.err = ""; api.count = V.d.new; } catch (e) { V.err = e.message; }
    V.busy = false; draw();
  }
  async function loadTrip(id) {
    try { const t = await call("/trip?id=" + id); if (V.id === id) { V.trip = t; V.err = ""; } } catch (e) { if (V.id === id) { V.trip = null; V.err = e.message; } }
    draw();
  }
  async function refresh() { await Promise.all([load(), V.at === "trip" ? loadTrip(V.id) : 0]); }
  async function act(op, body, b) {
    if (b) b.disabled = true;
    try { return await call("/" + op, body); } catch (e) { toast(e.message); return null; } finally { if (b) b.disabled = false; }
  }
  const ask = (q) => { if (window.send) window.send(q, true); };      // чат стоит рядом со страницей

  function open(at, id) {
    V.at = at; V.id = id || null; V.sig = ""; V.err = "";
    if (at === "trip") {
      if (!V.trip || V.trip.id !== id) V.trip = null;
      V.wx = null; loadTrip(id);
      call("/weather?id=" + id).then((w) => { if (V.id === id) { V.wx = w; draw(); } }).catch(() => { if (V.id === id) { V.wx = { fail: true }; draw(); } });
    }
    if (at === "text") {
      V.text = null;
      call("/text?id=" + encodeURIComponent(id)).then((t) => { if (V.id === id) { V.text = t; draw(); load(); } }).catch((e) => { if (V.id === id) { V.err = e.message; draw(); } });
    }
    draw(); top();
  }
  const back = (h, to) => { const b = btn("‹", "lkB ar", () => open(to || "list")); b.title = "Назад"; b.setAttribute("aria-label", "Назад"); h.append(b); };

  // ------------------------------------------------------------ картинка города
  function pic(t, c) {
    const p = mk("div", "pic " + (c || "")), h = [...t.city].reduce((a, x) => a + x.charCodeAt(0), 0) % 3;
    p.dataset.h = h; p.innerHTML = '<svg viewBox="0 0 600 200" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><circle cx="430" cy="92" r="26"/><path class="b" d="M250 200v-70h28v-34h30v52h22V72h16V54h8v18h16v76h24v-30h34v44h26v-22h30v60z"/><path d="M150 200v-40h40v-26h26v40h44v-22h36v30h50v-44h20v-16h10v16h20v44h46v-28h40v20h48v-34h34v40h36v20z"/></svg>';
    const i = mk("img"); i.alt = ""; i.loading = "lazy"; i.addEventListener("load", () => p.classList.add("on")); i.addEventListener("error", () => i.remove());
    i.src = "/api/plans/photo?city=" + encodeURIComponent(t.city) + (t.photo ? "" : "&t=" + Math.floor(Date.now() / 18e5)); p.append(i);
    return p;
  }
  const inDays = (t) => {
    const n = t.left;
    if (n <= 0) return D(t.end) < D(new Date().toLocaleDateString("sv")) ? "прошла" : "сейчас";
    return n === 1 ? "завтра" : n < 28 ? "через " + n + " " + plural(n, "день", "дня", "дней") : n < 60 ? "через " + Math.round(n / 7) + " " + plural(Math.round(n / 7), "неделю", "недели", "недель") : "через " + Math.round(n / 30.4) + " " + plural(Math.round(n / 30.4), "месяц", "месяца", "месяцев");
  };
  function hero(t, small) {
    const h = pic(t, "hero" + (small ? " sm" : "")), x = mk("div", "tx"), w = inDays(t);
    x.append(mk("span", "", w.charAt(0).toUpperCase() + w.slice(1)), mk("h2", "", t.city), mk("span", "", t.span + ", " + wd(t.go) + (t.end !== t.go ? "–" + wd(t.end) : "")));
    h.append(x); return h;
  }
  function todo(t, n) {
    const b = mk("div", "td"), l = t.todo.slice().sort((x, y) => x.done - y.done);
    l.slice(0, n || 99).forEach((x) => {
      const r = mk("div", "ck" + (x.done ? " dn" : "")), lb = mk("label"), c = mk("input"); c.type = "checkbox"; c.checked = x.done;
      c.addEventListener("change", async () => { await act("check", { id: t.id, key: x.key, on: c.checked }); refresh(); });
      lb.append(c, mk("span", "", x.t)); r.append(lb);
      if (x.url && !x.done) { const a = mk("a", "ln", "Открыть"); a.href = x.url; a.target = "_blank"; a.rel = "noopener"; r.append(a); }
      if (x.own && !n) { const d = btn("×", "x", async () => { await act("check", { id: t.id, key: x.key, del: true }); refresh(); }); d.title = "Убрать"; d.setAttribute("aria-label", "Убрать: " + x.t); r.append(d); }
      b.append(r);
    });
    if (n && l.length > n) b.append(mk("small", "", "и ещё " + (l.length - n)));
    if (!l.length) b.append(mk("p", "nt", "Всё готово."));
    return b;
  }
  const legSub = (x) => [[x.num && x.line.split(" ")[0] === x.num.split(" ")[0] ? "" : x.line, x.num].filter(Boolean).join(" "), x.seat && (/^\d+\s*[A-ZА-Я]?$/i.test(x.seat) ? "место " : "") + x.seat, x.ref && "бронь " + x.ref, x.bought ? "" : "не куплено"].filter(Boolean).join(", ");
  const hotelTimes = (h) => [h.in && "заезд " + dm(h.in) + (h.in.length > 10 ? " с " + hm(h.in) : ""), h.out && "выезд " + dm(h.out) + (h.out.length > 10 ? " до " + hm(h.out) : "")].filter(Boolean).join(", ");
  const mapUrl = (t) => "https://yandex.ru/maps/?text=" + encodeURIComponent(t.city + ", " + (t.hotel.addr || t.hotel.name));
  const link = (t, u) => { const a = mk("a", "ln", t); a.href = u; a.target = "_blank"; a.rel = "noopener"; return a; };
  const h3 = (i, t) => { const h = mk("h3"); h.append(ic(i, 18), t); return h; };
  const seekHotel = (t) => "Подбери гостиницу " + t.vi + ", " + (t.end > t.go ? "с " + dm(t.go) + " по " + dm(t.end) : dm(t.go)) + ", билеты не нужны";
  const seekTickets = (t) => "Подбери билеты " + (t.from ? "из города " + t.from + " " : "") + "в город " + t.city + ", туда " + dm(t.go) + (t.back ? ", обратно " + dm(t.back) : ", в одну сторону");

  function big(t) {
    const s = mk("section", "cd big"), g = mk("div", "g3"), a = mk("div"), b = mk("div"), c = mk("div");
    const o = btn("", "op", () => open("trip", t.id)); o.setAttribute("aria-label", "Открыть поездку: " + t.city); o.append(hero(t)); s.append(o, g);
    a.append(h3((t.legs[0] || {}).kind || "avia", "Дорога"));
    t.legs.slice(0, 4).forEach((x) => { const r = mk("div", "lg"); r.append(mk("small", "", dms(x.dep)), mk("b", "", hm(x.dep) + " " + (x.from || "…") + " → " + (x.arr.length > 10 ? hm(x.arr) + " " : "") + (x.to || "…")), mk("small", "s", legSub(x))); a.append(r); });
    if (!t.legs.length) a.append(mk("p", "nt", "Билетов пока нет."), btn("Подобрать билеты", "ln", () => ask(seekTickets(t))));
    b.append(h3("hotel", "Гостиница"));
    if (t.hotel) { b.append(mk("b", "", t.hotel.name), mk("p", "", t.hotel.addr), mk("p", "", hotelTimes(t.hotel)), link("Показать на карте", mapUrl(t))); }
    else if (t.end > t.go) b.append(mk("p", "nt", "Пока не выбрана."), btn("Подобрать гостиницу", "ln", () => ask(seekHotel(t))));
    else b.append(mk("p", "nt", "Не нужна: туда и обратно за день."));
    c.append(h3("check", "Осталось"), todo(t, 4)); g.append(a, b, c);
    return s;
  }
  function mini(t, past) {
    const s = mk("section", "cd mini"), x = mk("div", "tx"), h = mk("div", "h"), tk = t.legs.length, ht = t.hotel, one = t.end === t.go;
    const o = btn("", "nm", () => open("trip", t.id)); o.append(t.city); h.append(o, mk("small", "", past ? D(t.go).getFullYear() : inDays(t)));
    x.append(h, mk("span", "", t.span + (tk ? ", " + BY[t.legs[0].kind] : "")));
    if (!past) {
      x.append(mk("span", "m", !tk && !ht ? "Пока только даты" : (tk ? (t.legs.every((l) => l.bought) ? "Билеты есть" : "Билеты не куплены") : "Билетов нет") + (one ? "" : ht ? (ht.bought ? ", гостиница есть" : ", гостиница не оплачена") : ", гостиницы нет")));
      if (!tk) x.append(btn("Подобрать билеты", "ln", () => ask(seekTickets(t)))); else if (!ht && !one) x.append(btn("Подобрать гостиницу", "ln", () => ask(seekHotel(t))));
    }
    const p = btn("", "op", () => open("trip", t.id)); p.tabIndex = -1; p.setAttribute("aria-hidden", "true"); p.append(pic(t)); s.append(p, x); return s;
  }

  // ------------------------------------------------------------ главная страница
  const when = (t) => { const d = new Date(t * 1000), n = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5); return n <= 0 ? "сегодня" : n === 1 ? "вчера" : d.toLocaleDateString("ru-RU", { day: "numeric", month: "short" }).replace(".", ""); };
  function readBox(d) {
    const s = mk("section", "cd rd"), h = mk("div", "h"); h.append(mk("h2", "", "Почитать"));
    const n = d.night[0];
    if (n) {
      const q = mk("span", "ng"), tx = mk("span", "", "Этой ночью изучу: " + n.topic + (d.night.length > 1 ? " и ещё " + (d.night.length - 1) : "")); tx.title = d.night.map((x) => x.topic).join("\n");
      const b = btn("Отменить", "ln", async () => { if (await act("night_cancel", { task: n.task }, b)) toast("Не буду изучать: " + n.topic); load(); });
      q.append(ic("report", 17), tx, b); h.append(q);
    } else if (d.new > 1) { const b = btn("Отметить всё прочитанным", "ln", async () => { await act("seen", { all: true }, b); load(); }); h.append(b); }
    s.append(h);
    const N = V.all ? 60 : 5;
    d.reads.slice(0, N).forEach((x) => { const r = btn("", "rw" + (x.new ? " new" : ""), () => open("text", x.id)); r.append(ic(x.kind), mk("span", "n", x.title), mk("small", "", x.sub), mk("small", "w", x.new ? "новое" : when(x.t))); r.title = x.title; s.append(r); });
    if (d.reads.length > 5) s.append(btn(V.all ? "Свернуть" : "Показать все: " + d.reads.length, "ln mo", () => { V.all = !V.all; draw(); }));
    if (!d.reads.length) s.append(mk("p", "nt pd", "Здесь появятся отчёты и пересказы. Напишите слева: «Изучи на ночь, какой робот-пылесос купить» или пришлите ссылку на видео."));
    return s;
  }
  function foundRow(x, dlg) {
    const r = mk("div", "fd"), t = mk("div"); t.append(mk("b", "", "В календаре похоже на поездку: " + x.title), mk("small", "", x.span + (x.more ? ", ещё событий: " + x.more : "")));
    const b = btn("Сделать карточку", "lkB", async () => {
      b.textContent = "Читаю…"; const n = await act("from_calendar", { ids: x.ids }, b); b.textContent = "Сделать карточку";
      if (n) { if (dlg) dlg.close(); form(n); }
    });
    r.append(ic("cal", 20), t, b, btn("Не поездка", "ln", async () => { await act("skip", { ids: x.ids }); r.remove(); load(); })); return r;
  }
  function list(d) {
    const h = mk("div", "pn-h"); h.append(mk("h2", "", "Планы"), mk("span", "sp"));
    if (d.past.length) h.append(btn("Прошедшие поездки, " + d.past.length, "lkB", () => open("past")));
    h.append(btn("Добавить поездку", "lkB p", () => form()));
    const out = [h], [a, ...r] = d.trips;
    if (a) out.push(big(a));
    else { const e = mk("section", "cd em"); e.append(mk("h2", "", "Поездок пока нет"), mk("p", "nt", "Перетащите сюда билет или бронь, и я сделаю карточку. Или напишите слева: «Лечу в Москву 20 января, обратно 23-го».")); out.push(e); }
    if (r.length) { const g = mk("div", "g2"); r.forEach((t) => g.append(mini(t))); out.push(g); }
    if (d.found.length && !a) out.push(...d.found.slice(0, 1).map((x) => { const c = mk("section", "cd"); c.append(foundRow(x)); return c; }));
    out.push(readBox(d));
    return out;
  }
  function past(d) {
    const h = mk("div", "pn-h"), g = mk("div", "g2"); back(h); h.append(mk("h2", "", "Прошедшие поездки")); d.past.forEach((t) => g.append(mini(t, true)));
    return [h, g];
  }

  // ------------------------------------------------------------ поездка целиком
  function tripPage(t) {
    const h = mk("div", "pn-h"), g = mk("div", "tp"), L = mk("section", "cd pl"), R = mk("div", "sd"); back(h, t.end < new Date().toLocaleDateString("sv") ? "past" : "list");
    h.append(mk("h2", "", t.city), mk("span", "sp"));
    if (t.cal || t.ext) h.append(btn("Открыть в календаре", "lkB", () => { if (window.JPERS && JPERS.at) JPERS.at(t.go); JLOOK.go("personal"); }));
    else if (V.d && V.d.calendar && t.left >= 0) { const b = btn("Занести в календарь", "lkB", async () => { b.textContent = "Заношу…"; if (await act("calendar", { id: t.id }, b)) toast("Поездка в календаре."); refresh(); }); h.append(b); }
    h.append(btn("Добавить билет или бронь", "lkB", () => form(null, t)));
    const lh = mk("div", "h"); lh.append(mk("h2", "", "План по дням"), btn("Изменить", "ln", () => form(t, t, true))); L.append(lh);
    let offered = false;
    t.plan.forEach((d) => {
      const r = mk("div", "dy"), a = mk("div", "dt"), b = mk("div", "it"); a.append(mk("b", "", dms(d.day)), mk("small", "", wd(d.day)));
      d.items.forEach((x) => { const i = mk("div", "ev"), c = mk("div"); c.append(mk("span", "", x.t)); const s = [x.sub, x.kind === "cal" ? "из календаря" : ""].filter(Boolean).join(", "); if (s) c.append(mk("small", "", s)); i.append(mk("span", "tm", x.tm.replace(/^0/, "")), x.kind && x.kind !== "cal" ? ic(x.kind, 18) : mk("i", "ic"), c); b.append(i); });
      if (d.plan) { const m = mk("div", "md"); m.innerHTML = window.mdToHtml(d.plan); b.append(m); }
      else if (!d.items.length) {
        const i = mk("div", "ev"), c = mk("div"); c.append(mk("span", "", d.day === t.go && t.end > t.go ? "День приезда" : d.day === t.end && t.end > t.go ? "День возвращения" : "Свободный день")); if (!t.days && !offered && t.left > -30) { offered = true; c.append(" ", sug(t, "Предложить, чем заняться")); } i.append(mk("span", "tm"), ic("sun", 18), c); b.append(i);
      }
      r.append(a, b); L.append(r);
    });
    if (t.tips) { const m = mk("div", "md tips"); m.innerHTML = window.mdToHtml(t.tips); L.append(m); }
    if (!offered && t.end > t.go && t.end >= new Date().toLocaleDateString("sv")) { const f = mk("div", "ft"); f.append(sug(t, t.days ? "Составить план заново" : "Предложить, чем заняться")); L.append(f); }
    const box = (n, ...e) => { const s = mk("section", "cd bx"); s.append(mk("h2", "", n), ...e); R.append(s); };
    if (t.hotel) box("Гостиница", mk("b", "", t.hotel.name), ...[t.hotel.addr, hotelTimes(t.hotel), t.hotel.ref && "бронь " + t.hotel.ref, t.hotel.phone].filter(Boolean).map((x) => mk("p", "", x)), link("Показать на карте", mapUrl(t)));
    const w = V.wx, we = mk("div", "wx");
    if (w && w.days && w.days.length) w.days.forEach((x) => { const r = mk("div"); r.append(mk("span", "", dms(x.day)), mk("span", "m", x.sky + (x.rain >= 40 ? ", осадки " + x.rain + "%" : "")), mk("b", "", (x.max > 0 ? "+" : "") + x.max + "° / " + (x.min > 0 ? "+" : "") + x.min + "°")); we.append(r); });
    else we.append(mk("p", "nt", !w ? "Смотрю прогноз…" : w.from ? "Точный прогноз появится " + w.from + "." : "Прогноза на эти дни нет."));
    if (t.end >= new Date().toLocaleDateString("sv")) box("Погода", we);
    if (t.files.length) box("Билеты и брони", ...t.files.map((f) => { const a = mk("a", "fl"); a.href = "/api/plans/file?id=" + t.id + "&name=" + encodeURIComponent(f.name); a.target = "_blank"; a.append(ic("file", 20), mk("span", "", f.name)); return a; }));
    const add = mk("form", "ad"), i = mk("input"); i.placeholder = "Добавить дело"; i.setAttribute("aria-label", "Добавить дело к поездке"); i.maxLength = 160; add.append(i);
    add.addEventListener("submit", async (e) => { e.preventDefault(); const v = i.value.trim(); if (!v) return; i.disabled = true; if (await act("check", { id: t.id, add: v })) i.value = ""; i.disabled = false; i.blur(); refresh(); });
    box("Осталось", todo(t), add);
    R.append(btn("Удалить поездку", "ln del", () => del(t)));
    g.append(L, R); return [h, (() => { const s = mk("section", "cd"); s.append(hero(t, true)); return s; })(), g];
  }
  function sug(t, name) {
    const b = btn(V.think[t.id] ? "Составляю план, это минута-две…" : name, "ln", async () => {
      V.think[t.id] = true; V.sig = ""; draw();
      const r = await act("suggest", { id: t.id }); delete V.think[t.id]; V.sig = ""; if (r) toast("План готов: " + t.city + "."); refresh();
    });
    b.disabled = !!V.think[t.id]; return b;
  }
  function del(t) {
    const d = dialog("Удалить поездку: " + t.city + "?"), c = mk("input"); let l = null;
    d.f.append(mk("p", "nt", "Карточка и приложенные билеты исчезнут со страницы."));
    if (t.cal) { l = mk("label", "ck"); c.type = "checkbox"; c.checked = true; l.append(c, "Убрать её события и из календаря"); d.f.append(l); }
    const b = btn("Удалить", "lkB p", () => d.run(b, "Удаляю…", async () => { await call("/del", { id: t.id, calendar: !!l && c.checked }); open("list"); load(); }));
    d.bs.append(b, btn("Отмена", "lkB", () => d.d.close())); d.show();
  }

  // ------------------------------------------------------------ чтение отчёта или пересказа
  function textPage(x) {
    const h = mk("div", "pn-h"); back(h); h.append(mk("h2", "", x ? { report: "Отчёт", video: "Пересказ видео", article: "Пересказ статьи" }[x.kind] : "Открываю…"), mk("span", "sp"));
    if (!x) return [h, V.err ? mk("p", "nt w", V.err) : mk("p", "nt", "Загружаю…")];
    if (x.url) { const a = link(x.kind === "video" ? "Открыть видео" : "Открыть статью", x.url); a.className = "lkB"; h.append(a); }
    const s = mk("section", "cd tt"), m = mk("div", "md"); m.innerHTML = window.mdToHtml(x.md); s.append(mk("h2", "", x.title), mk("small", "", x.sub + ", " + when(x.t)), m);
    return [h, s];
  }

  // ------------------------------------------------------------ добавить и изменить
  function dialog(name) {
    const d = mk("dialog", "ps-d pn-d"), f = mk("form"), er = mk("p", "er"), bs = mk("div", "bs"); er.setAttribute("role", "alert"); d.setAttribute("aria-label", name);
    f.noValidate = true; f.addEventListener("submit", (e) => e.preventDefault()); f.append(mk("h3", "", name)); d.append(f);
    d.addEventListener("keydown", (e) => e.stopPropagation()); d.addEventListener("close", () => d.remove());
    d.addEventListener("cancel", (e) => { if (d.dataset.busy) e.preventDefault(); });
    const run = async (b, w, fn) => {
      if (d.dataset.busy) return; d.dataset.busy = "1"; const t = b.textContent; b.textContent = w; er.textContent = "";
      try { await fn(); d.close(); } catch (e) { er.textContent = e.message; } finally { delete d.dataset.busy; b.textContent = t; }
    };
    return { d: d, f: f, er: er, bs: bs, run: run, show: () => { f.append(er, bs); document.body.append(d); d.showModal(); } };
  }
  async function upload(f) {
    const r = await fetch("/api/upload", { method: "POST", headers: { "X-Filename": encodeURIComponent(f.name) }, body: f }), j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(f.name + ": " + (j.error || "не загрузился"));
    return j;
  }
  /* n — прочитанное (из билета, календаря) или сама поездка; t — поездка, к которой добавляем; edit — правим её целиком */
  function form(n, t, edit) {
    const dl = dialog(edit ? "Изменить поездку" : t ? "Билет или бронь: " + t.city : "Новая поездка"), f = dl.f, S = { files: [], legs: [], hotel: null, events: (n && n.events) || [], match: (n && n.match) || null, reading: 0 };
    const field = (box, name, type, v, half) => { const l = mk("label", half ? "h" : ""), i = mk("input"); i.type = type; i.value = v || ""; l.append(mk("span", "", name), i); box.append(l); return i; };
    const drop = mk("label", "dz"), inp = mk("input"), dt = mk("div"), fl = mk("div", "fls"); inp.type = "file"; inp.multiple = true; inp.accept = ".pdf,.jpg,.jpeg,.png,.webp";
    dt.append(mk("b", "", "Перетащите сюда билет или бронь"), mk("small", "", "PDF или фото, можно несколько. Или нажмите, чтобы выбрать")); drop.append(ic("up", 26), dt, inp);
    inp.addEventListener("change", () => { take([...inp.files]); inp.value = ""; });
    if (!edit) f.append(drop, fl);
    const mt = mk("p", "nt mt"); f.append(mt);
    const to = field(f, "Куда", "text", "", 1), from = field(f, "Откуда", "text", "", 1), go = field(f, "Туда", "date", "", 1), bk = field(f, "Обратно", "date", "", 1), box = mk("div", "lgs"), hb = mk("div", "lgs"), adds = mk("div", "ads");
    if (t && !edit) [to, from, go, bk].forEach((i) => { i.parentNode.hidden = true; });
    f.append(box, hb, adds);
    const dts = (b, name, v) => { const d = field(b, name + ", дата", "date", (v || "").slice(0, 10), 1), h = field(b, name + ", время (местное)", "time", (v || "").slice(11, 16), 1); return () => d.value + (d.value && h.value ? "T" + h.value : ""); };
    function legRow(x, opened) {
      const e = mk("details", "lr"), s = mk("summary"), g = mk("div", "gr"), r = {}; e.open = !!opened;
      const k = mk("select"), kl = mk("label", "h"); Object.keys(KIND).forEach((v) => { const o = mk("option", "", KIND[v]); o.value = v; k.append(o); }); k.value = x.kind || "avia"; kl.append(mk("span", "", "Чем"), k); g.append(kl);
      const num = field(g, "Рейс или поезд", "text", x.num, 1), a = field(g, "Из города", "text", x.from, 1), b = field(g, "В город", "text", x.to, 1), dep = dts(g, "Отправление", x.dep), arr = dts(g, "Прибытие", x.arr), seat = field(g, "Место", "text", x.seat, 1), ref = field(g, "Номер брони", "text", x.ref, 1);
      r.get = () => Object.assign({}, x, { kind: k.value, num: num.value, from: a.value, to: b.value, dep: dep(), arr: arr(), seat: seat.value, ref: ref.value, bought: x.bought !== false }); r.el = e;
      const name = () => { const v = r.get(); s.replaceChildren(ic(v.kind, 18), mk("span", "", [KIND[v.kind] + (v.num ? " " + v.num : ""), v.dep && dm(v.dep) + (v.dep.length > 10 ? " в " + hm(v.dep) : ""), (v.from || "…") + " → " + (v.to || "…")].filter(Boolean).join(", "))); };
      g.append(btn("Убрать эту дорогу", "ln", () => { S.legs = S.legs.filter((y) => y !== r); e.remove(); })); e.append(s, g); e.addEventListener("input", name); name(); S.legs.push(r); box.append(e);
    }
    function hotelRow(x, opened) {
      hb.replaceChildren(); const e = mk("details", "lr"), s = mk("summary"), g = mk("div", "gr"); e.open = !!opened;
      const nm = field(g, "Гостиница", "text", x.name), ad = field(g, "Адрес", "text", x.addr), a = dts(g, "Заезд", x.in), b = dts(g, "Выезд", x.out), ref = field(g, "Номер брони", "text", x.ref, 1), ph = field(g, "Телефон", "text", x.phone, 1);
      S.hotel = () => Object.assign({}, x, { name: nm.value, addr: ad.value, in: a(), out: b(), ref: ref.value, phone: ph.value, bought: x.bought !== false });
      const name = () => { const v = S.hotel(); s.replaceChildren(ic("hotel", 18), mk("span", "", [v.name || "Гостиница", hotelTimes(v)].filter(Boolean).join(", "))); };
      g.append(btn("Убрать гостиницу", "ln", () => { S.hotel = null; hb.replaceChildren(); aH.hidden = false; })); e.append(s, g); e.addEventListener("input", name); name(); hb.append(e); aH.hidden = true;
    }
    const aL = btn("+ Дорога", "ln", () => legRow({ from: S.legs.length ? to.value : from.value, to: S.legs.length ? from.value : to.value, dep: S.legs.length ? bk.value : go.value }, true)), aH = btn("+ Гостиница", "ln", () => hotelRow({ in: go.value, out: bk.value }, true)); adds.append(aL, aH);
    function fill(x) {
      if (x.city && !to.value) to.value = x.city; if (x.from && !from.value) from.value = x.from;
      if (x.go && (!go.value || x.go < go.value)) go.value = x.go; if (x.back && x.back > bk.value) bk.value = x.back;
      (x.legs || []).forEach((l) => { if (!S.legs.some((r) => { const y = r.get(); return y.dep === l.dep && y.num === l.num; })) legRow(l); });
      if (x.hotel) hotelRow(x.hotel); if (x.match && !t) S.match = x.match;
      mt.textContent = S.match && !t ? "Добавлю к поездке, которая уже есть: " + S.match.city + ", " + S.match.span + "." : "";
    }
    async function take(files) {
      for (const file of files.slice(0, 6)) {
        const r = mk("div", "fr"), st = mk("small", "", "читаю…"); r.append(ic("file", 19), mk("span", "", file.name), st); fl.append(r); S.reading++;
        try {
          if (!/\.(pdf|jpe?g|png|webp)$/i.test(file.name)) throw new Error("нужен PDF или фото");
          const u = await upload(file); S.files.push(u.id); const x = await call("/read", { files: [u.id] }); fill(x);
          st.textContent = x.bad && x.bad.length ? "проверьте: " + x.bad.join(", ") : "прочитан, проверьте";
        } catch (e) { st.className = "w"; st.textContent = e.message; } finally { S.reading--; }
      }
    }
    ["dragenter", "dragover"].forEach((v) => dl.d.addEventListener(v, (e) => { e.preventDefault(); drop.classList.add("on"); }));
    dl.d.addEventListener("dragleave", (e) => { if (!dl.d.contains(e.relatedTarget)) drop.classList.remove("on"); });
    dl.d.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("on"); if (!edit) take([...e.dataTransfer.files]); });
    if (n) fill(n); if (t && !edit) { to.value = t.city; from.value = t.from; }
    const cl = mk("label", "ck"), cc = mk("input"), can = V.d && V.d.calendar; cc.type = "checkbox"; cc.checked = !!can && !S.events.length && (edit ? t.cal : !t || t.cal || !t.ext); cl.append(cc, S.events.length ? "Занести в календарь ещё и билеты (сами события там уже есть)" : "Занести в календарь"); if (can) f.append(cl);
    f.append(mk("p", "nt", "Накануне напомню и скажу, что осталось сделать."));
    const ok = btn("Сохранить", "lkB p", () => {
      if (S.reading) { dl.er.textContent = "Ещё читаю билет, секунду."; return; }
      dl.run(ok, "Сохраняю…", async () => {
        const add = t && !edit, legs = S.legs.map((r) => r.get()), hotel = S.hotel && S.hotel();
        if (legs.some((x) => !x.dep)) throw new Error("Укажите дату отправления или уберите пустую дорогу.");
        if (hotel && !hotel.name.trim()) throw new Error("Напишите название гостиницы или уберите её.");
        if (add && !legs.length && !hotel && !S.files.length) throw new Error("Добавьте билет, дорогу или гостиницу.");
        const r = await call("/save", { id: t ? t.id : undefined, edit: !!edit, city: add ? t.city : to.value, from: add ? t.from : from.value, go: add ? t.go : go.value, back: add ? t.back : bk.value, legs: legs, hotel: hotel, files: S.files, events: S.events });
        if (can && cc.checked) {
          toast("Сохранил, заношу в календарь…");
          call("/calendar", { id: r.id }).then(() => toast("Поездка сохранена, даты в календаре.")).catch((e) => toast("Поездка сохранена, но в календарь не попала. " + e.message)).then(refresh);
        } else toast("Поездка сохранена.");
        open("trip", r.id); load();
      });
    });
    dl.bs.append(ok, btn("Отмена", "lkB", () => dl.d.close()));
    dl.show(); if (!n && !t && V.d) V.d.found.slice(0, 2).forEach((x) => f.append(foundRow(x, dl.d)));
    return { take: take };
  }

  // ------------------------------------------------------------ рисование
  function draw() {
    if (!page || root.parentNode !== page) return;
    const d = V.d, sig = JSON.stringify([V.at, V.id, V.err, V.all, d, V.at === "trip" ? [V.trip, V.wx] : 0, V.at === "text" ? V.text : 0, new Date().toDateString()]);
    if (sig === V.sig) return;
    const a = document.activeElement; if (a && a.tagName === "INPUT" && a.type !== "checkbox" && root.contains(a)) return;      // не перерисовываем под руками
    V.sig = sig;
    let out;
    if (V.at === "text") out = textPage(V.text);
    else if (!d) out = [mk("p", "nt", V.err || "Загружаю…")];
    else if (V.at === "trip") { if (V.trip) out = tripPage(V.trip); else { const h = mk("div", "pn-h"); back(h); h.append(mk("p", "nt", V.err || "Загружаю…")); out = [h]; } }
    else out = V.at === "past" ? past(d) : list(d);
    const y = page.scrollTop; root.replaceChildren(...out); page.scrollTop = y;
  }
  root.addEventListener("dragover", (e) => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); root.classList.add("dg"); } });
  root.addEventListener("dragleave", (e) => { if (!root.contains(e.relatedTarget)) root.classList.remove("dg"); });
  root.addEventListener("drop", (e) => { root.classList.remove("dg"); const f = [...e.dataTransfer.files]; if (!f.length) return; e.preventDefault(); form(null, V.at === "trip" ? V.trip : null).take(f); });

  const poll = async () => { if (document.hidden) return; try { api.count = (await call("/new")).new; } catch (_) { } };
  const api = window.JPLANS = {
    count: 0,
    show(el) {
      page = el; if (root.parentNode !== el || el.children.length !== 1) { el.replaceChildren(root); V.sig = ""; }
      if (!V.busy && Date.now() - V.got > (V.d ? 45e3 : 5e3)) { load(); if (V.at === "trip") loadTrip(V.id); }
      draw();
    },
    home() { if (V.at !== "list") open("list"); else top(); },          // повторный щелчок по кнопке — на главную страницу «Планов»
  };
  setTimeout(poll, 2500); setInterval(poll, 60e3);
})();
