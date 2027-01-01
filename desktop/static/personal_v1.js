/* Раздел «Личное» (25.12.2026, просьба пользователь): календарь Google (день, неделя, месяц), дела, здоровье, траты, семья.
   Открывает look_v3.js: JPERS.show(страница) при каждом обновлении, JPERS.next(карточка) — «Ближайшее» на главном экране.
   Сервер: /api/calendar/range | add | update | delete (server_parts/home.py), /api/personal (plugins/personal.py). Стили — personal_v1.css. */
(function () {
  "use strict";
  const mk = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const btn = (x, c, fn) => { const b = mk("button", c, x); b.type = "button"; b.addEventListener("click", fn); return b; };
  const pad = (n) => String(n).padStart(2, "0");
  const ymd = (d) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  const day = (s) => { const p = s.split("-").map(Number); return new Date(p[0], p[1] - 1, p[2]); };
  const plus = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  const monday = (d) => plus(d, -((d.getDay() + 6) % 7));
  const hm = (d) => pad(d.getHours()) + ":" + pad(d.getMinutes());
  const dm = (d) => d.toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  const rub = (x) => Math.round(x || 0).toLocaleString("ru-RU") + " ₽";
  const plural = (n, a, b, c) => (n % 10 === 1 && n % 100 !== 11 ? a : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? b : c);
  const near = (d) => { const n = Math.round((plus(d, 0) - plus(new Date(), 0)) / 864e5); return { "-1": "вчера", 0: "сегодня", 1: "завтра" }[n] || dm(d); };
  const toast = (t) => { if (window.svcToast) window.svcToast(t); };
  const WD = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"], HOUR = 42;
  const REP = [["", "Не повторять"], ["day", "Каждый день"], ["week", "Каждую неделю"], ["month", "Каждый месяц"], ["year", "Каждый год"]];

  const KEY = "jarvis.personal", S = { view: "week", mine: true, fam: true };
  try { Object.assign(S, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (_) { }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (_) { } };
  const V = { at: plus(new Date(), 0), ev: [], info: {}, key: "", got: 0, err: "", off: false, me: null, meAt: 0, busy: 0, scroll: null };

  async function call(url, body) {
    let r, j = {};
    try { r = await fetch(url, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }); }
    catch (_) { throw new Error("Джарвис не отвечает. Попробуйте ещё раз."); }
    try { j = await r.json(); } catch (_) { }
    if (!r.ok) throw new Error(typeof j.error === "string" ? j.error : "Не получилось, попробуйте ещё раз.");
    return j;
  }

  // ------------------------------------------------------------ разметка страницы
  const root = mk("div", "ps"), title = mk("span", "lb"), views = mk("div", "lkS"), stat = mk("span", "st"), body = mk("div", "ps-cal"), cards = mk("div", "ps-cards");
  const arrow = (t, l, n) => { const b = btn(t, "lkB ar", () => shift(n)); b.setAttribute("aria-label", l); b.title = l; return b; };
  [["day", "День"], ["week", "Неделя"], ["month", "Месяц"]].forEach(([k, t]) => { const b = btn(t, "", () => { S.view = k; save(); V.scroll = null; load(); }); b.dataset.v = k; views.append(b); });
  const head = mk("div", "ps-h"), legend = mk("div", "ps-leg");
  head.append(mk("h2", "", "Личное"), title, arrow("‹", "Назад", -1), btn("Сегодня", "lkB", () => { V.at = plus(new Date(), 0); V.scroll = null; load(); }), arrow("›", "Вперёд", 1), views, btn("Новое событие", "lkB p", () => edit(null, { date: V.at })));
  const flt = (k, t) => { const l = mk("label", k), c = mk("input"); c.type = "checkbox"; c.checked = S[k]; c.addEventListener("change", () => { S[k] = c.checked; save(); draw(); }); l.append(c, t); return l; };
  legend.append(flt("mine", "Моё"), flt("fam", "Семья"), stat, btn("Обновить", "ps-ln", () => { load(true); loadMe(); }));
  root.append(head, legend, body, cards);
  root.addEventListener("keydown", (e) => e.stopPropagation());      // клавиши окна (пробел — говорить и т.п.) не срабатывают при наборе здесь

  function shift(n) {
    const d = V.at;
    V.at = S.view === "month" ? new Date(d.getFullYear(), d.getMonth() + n, 1) : plus(d, S.view === "week" ? 7 * n : n);
    load();
  }
  function range() {
    if (S.view === "day") return [V.at, V.at];
    if (S.view === "week") { const a = monday(V.at); return [a, plus(a, 6)]; }
    const a = monday(new Date(V.at.getFullYear(), V.at.getMonth(), 1)); return [a, plus(a, 41)];
  }
  let turn = 0;
  async function load(force) {
    const [a, b] = range(), key = ymd(a) + ymd(b), my = ++turn;
    if (key !== V.key) { V.ev = V.ev.filter((x) => x.end * 1000 > +a && x.start * 1000 < +plus(b, 1)); V.key = key; }   // пока грузится — то, что уже знаем
    V.busy = 1; draw();
    try {
      const j = await call("/api/calendar/range?start=" + ymd(a) + "&end=" + ymd(b) + (force ? "&force=1" : ""));
      if (my !== turn) return;
      V.off = j.items === null; V.ev = j.items || []; V.info = j; V.err = "";
    } catch (e) { if (my !== turn) return; V.err = e.message; }
    V.busy = 0; V.got = Date.now(); draw();
  }
  async function loadMe() {
    V.meAt = Date.now();
    try { V.me = await call("/api/personal"); } catch (e) { V.me = V.me || { fail: e.message }; }
    draw();
  }

  // ------------------------------------------------------------ календарь
  const seen = (x) => (x.fam ? S.fam : S.mine);
  function onDay(d) {                                  // события дня: на весь день и по часам
    const a = +d / 1000, b = +plus(d, 1) / 1000, l = V.ev.filter((x) => seen(x) && x.start < b && (x.end > a || x.start >= a));
    const bd = S.fam ? ((V.me && V.me.birthdays) || []).filter((x) => x.day.slice(0, 5) === pad(d.getDate()) + "." + pad(d.getMonth() + 1)).map((x) => ({ bd: true, fam: true, title: "День рождения: " + x.name })) : [];
    return { all: bd.concat(l.filter((x) => x.all_day)), timed: l.filter((x) => !x.all_day).sort((x, y) => x.start - y.start || y.end - x.end) };
  }
  function chip(x, time) {
    const b = btn("", "ev" + (x.fam ? " f" : ""), (e) => { e.stopPropagation(); if (!x.bd) edit(x); });
    b.append(mk("b", "", x.title || "Без названия")); if (time) b.append(mk("span", "", time));
    b.title = [x.title, x.all_day || x.bd ? "" : hm(new Date(x.start * 1000)) + "–" + hm(new Date(x.end * 1000)), x.where].filter(Boolean).join("\n");
    return b;
  }
  function columns(l, a) {                             // пересекающиеся события встают рядом
    const out = []; let grp = [], end = 0;
    const flush = () => { const n = Math.max(0, ...grp.map((g) => g.c)) + 1; grp.forEach((g) => { g.n = n; out.push(g); }); grp = []; end = 0; };
    l.forEach((x) => {
      const s = Math.max(0, (x.start * 1000 - a) / 36e5), e = Math.min(24, Math.max(s + 0.5, (x.end * 1000 - a) / 36e5));
      if (grp.length && s >= end) flush();
      let c = 0; while (grp.some((g) => g.c === c && g.e > s)) c++;
      grp.push({ x: x, s: s, e: e, c: c }); end = Math.max(end, e);
    });
    flush(); return out;
  }
  function hours(days) {
    const w = mk("section", "ps-w"), top = mk("div", "hd"), sc = mk("div", "sc"), gr = mk("div", "gr"), ax = mk("div", "ax"), today = ymd(new Date());
    w.style.setProperty("--n", days.length); w.style.setProperty("--h", HOUR + "px");
    top.append(mk("div"));
    for (let h = 1; h < 24; h++) { const s = mk("span", "", h + ":00"); s.style.top = h * HOUR + "px"; ax.append(s); }
    gr.append(ax);
    days.forEach((d) => {
      const o = onDay(d), now = ymd(d) === today, hd = mk("div", now ? "now" : ""), col = mk("div", "col" + (now ? " now" : ""));
      const nm = btn(WD[(d.getDay() + 6) % 7] + " " + d.getDate(), "dn", () => { V.at = d; S.view = "day"; save(); load(); }); nm.title = "Открыть день";
      hd.append(nm, ...o.all.map((x) => chip(x)));
      top.append(hd);
      columns(o.timed, +d).forEach((g) => {
        const b = chip(g.x, g.e - g.s >= 0.9 ? hm(new Date(g.x.start * 1000)) + (g.n > 1 ? "" : "–" + hm(new Date(g.x.end * 1000))) + (g.x.where && g.e - g.s >= 1.4 ? "\n" + g.x.where : "") : "");
        b.style.cssText = "top:" + (g.s * HOUR + 1) + "px;height:" + ((g.e - g.s) * HOUR - 2) + "px;left:calc(" + 100 * g.c / g.n + "% + 2px);width:calc(" + 100 / g.n + "% - 4px)";
        col.append(b);
      });
      if (now) { const t = new Date(), i = mk("i"); i.style.top = (t.getHours() + t.getMinutes() / 60) * HOUR + "px"; col.append(i); }
      col.title = "Щёлкните по свободному месту, чтобы добавить событие";
      col.addEventListener("click", (e) => {
        if (e.target !== col) return;
        const h = Math.min(23, Math.floor((e.clientY - col.getBoundingClientRect().top) / HOUR * 2) / 2);
        edit(null, { date: d, from: pad(Math.floor(h)) + ":" + (h % 1 ? "30" : "00") });
      });
      gr.append(col);
    });
    sc.append(gr); w.append(top, sc);
    sc.addEventListener("scroll", () => { if (sc.isConnected && sc.dataset.set) V.scroll = sc.scrollTop; });
    return w;
  }
  function month() {
    const w = mk("section", "ps-m"), a = range()[0], today = ymd(new Date());
    WD.forEach((n) => w.append(mk("div", "wd", n)));
    for (let i = 0; i < 42; i++) {
      const d = plus(a, i), o = onDay(d), l = o.all.concat(o.timed), c = mk("div", "c" + (d.getMonth() !== V.at.getMonth() ? " out" : "") + (ymd(d) === today ? " now" : ""));
      const nm = btn(String(d.getDate()), "dn", (e) => { e.stopPropagation(); V.at = d; S.view = "day"; save(); load(); }); nm.title = "Открыть день"; nm.setAttribute("aria-label", dm(d));
      c.append(nm, ...l.slice(0, l.length > 3 ? 2 : 3).map((x) => chip(x, x.all_day || x.bd ? "" : hm(new Date(x.start * 1000)))));
      if (l.length > 3) c.append(btn("ещё " + (l.length - 2), "ps-ln", (e) => { e.stopPropagation(); nm.click(); }));
      c.addEventListener("click", (e) => { if (e.target === c) edit(null, { date: d }); });
      w.append(c);
    }
    return w;
  }
  let sig = "";
  function draw() {
    if (!root.isConnected) return;
    const [a, b] = range(), t = new Date(), s = JSON.stringify([S, +V.at, V.ev, V.info.at, V.info.error, V.err, V.off, V.busy, V.me, ymd(t), t.getHours(), Math.floor(t.getMinutes() / 5)]);
    if (s === sig) return;
    sig = s;
    views.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.v === S.view)));
    title.textContent = S.view === "day" ? cap(a.toLocaleDateString("ru-RU", { weekday: "long", day: "numeric", month: "long" }))
      : S.view === "month" ? cap(V.at.toLocaleDateString("ru-RU", { month: "long", year: "numeric" }).replace(" г.", ""))
        : a.getMonth() === b.getMonth() ? a.getDate() + "–" + dm(b) : dm(a) + " – " + dm(b);
    const bad = V.err || V.info.error, at = V.info.at ? new Date(V.info.at * 1000) : null, when = at ? (ymd(at) === ymd(t) ? "в " + hm(at) : near(at) + " в " + hm(at)) : "";
    stat.classList.toggle("bad", !!bad && !V.off);
    stat.textContent = V.off ? "Google Календарь не подключён. Запустите «Подключить Google Календарь.bat»." : bad ? (when ? "Нет связи с Google, показываю события, сохранённые " + when : V.err || bad)
      : when ? "Google Календарь, обновлено " + when : V.busy ? "Загружаю события…" : "Google Календарь";
    body.replaceChildren(S.view === "month" ? month() : hours(S.view === "day" ? [a] : [0, 1, 2, 3, 4, 5, 6].map((i) => plus(a, i))));
    const sc = body.querySelector(".sc");              // место прокрутки сохраняется при перерисовке; сначала — рабочее утро
    if (sc) { sc.scrollTop = V.scroll == null ? 7.5 * HOUR : V.scroll; sc.dataset.set = "1"; sc.previousSibling.style.paddingRight = sc.offsetWidth - sc.clientWidth + "px"; }
    if (!cards.contains(document.activeElement) || !/^(text|date)$/.test(document.activeElement.type) || !document.activeElement.value) drawCards();
  }

  // ------------------------------------------------------------ карточки под календарём
  function card(name, more, ...kids) { const c = mk("section", "ps-c"), h = mk("div", "h"); h.append(mk("h3", "", name)); if (more) h.append(typeof more === "string" ? mk("small", "", more) : more); c.append(h, ...kids); return c; }
  const kv = (a, b, c) => { const r = mk("div", "kv" + (c ? " " + c : "")); r.append(mk("span", "", a), mk("b", "", b)); return r; };
  const note = (t) => mk("p", "nt", t);
  async function op(name, p, back) {                  // back — сообщение с «Вернуть» после удаления и отметки
    try { const r = await call("/api/personal/" + name, p); await loadMe(); if (back) undo(back(r.result)); return true; }
    catch (e) { toast(e.message); return false; }
  }
  const un = mk("div", "ps-un"); un.hidden = true; un.setAttribute("role", "status"); let unT = 0;
  function undo([t, fn]) {
    clearTimeout(unT); un.replaceChildren(mk("span", "", t), btn("Вернуть", "ps-ln", () => { un.hidden = true; fn(); })); un.hidden = false;
    if (!un.isConnected) document.body.append(un);
    unT = setTimeout(() => { un.hidden = true; }, 9000);
  }
  function tasks(m) {
    const l = m.tasks || [], box = mk("div", "ls"), t0 = ymd(new Date());
    l.slice(0, S.allTasks ? 200 : 6).forEach((t) => {
      const r = mk("div", "tk"), c = mk("input"), n = btn(t.text, "n", () => task(t));
      c.type = "checkbox"; c.setAttribute("aria-label", "Сделано: " + t.text);
      c.addEventListener("change", () => op("done", { id: t.id }, (x) => [t.repeat ? "Готово. Следующий раз " + near(day(x.task.date)) : "Готово: " + t.text, () => op("done", { id: t.id, undo: true, date: x.was.date })]));
      n.title = "Изменить";
      r.append(c, n); if (t.date) r.append(mk("small", t.date < t0 ? "late" : "", near(day(t.date)))); box.append(r);
    });
    ((m.reminders || []).slice(0, 4)).forEach((x) => { const d = new Date(x.due * 1000), r = mk("div", "tk rm"); r.append(mk("span", "n", x.text), mk("small", "", near(d) + " " + hm(d))); r.title = "Напоминание Джарвиса"; box.append(r); });
    if (!box.children.length) box.append(note("Дел нет. Запишите здесь или скажите: «Джарвис, запиши в дела оплатить секцию первого числа»."));
    if (l.length > 6) box.append(btn(S.allTasks ? "Свернуть" : "Показать все: " + l.length, "ps-ln", () => { S.allTasks = !S.allTasks; save(); draw(); }));
    const f = mk("form", "ad"), i = mk("input"); i.type = "text"; i.placeholder = "Новое дело"; i.setAttribute("aria-label", "Новое дело"); i.maxLength = 300;
    f.append(i, btn("С датой", "ps-ln", () => task(null, i.value)));
    f.addEventListener("submit", async (e) => { e.preventDefault(); const v = i.value.trim(); if (!v) return; i.value = ""; if (!await op("add", { text: v })) i.value = v; });
    return card("Дела", l.length ? l.length + " " + plural(l.length, "дело", "дела", "дел") : "", box, f);
  }
  function health(m) {
    const h = m.health;
    if (!h) return card("Здоровье", "", note("Данных с часов пока нет. В приложении Джарвиса на телефоне: «Сегодня», «Сон и здоровье», «Подключить сон и шаги»."));
    const out = [], dur = (x) => Math.floor(x / 60) + " ч " + pad(Math.round(x % 60)) + " мин", n = h.night, d = h.today || {};
    if (n) { const b = mk("div", "big"); b.append(mk("b", "", dur(n.minutes)), mk("span", "", "сон ночью")); out.push(b); } else out.push(note("Сна за прошлую ночь нет в данных."));
    if (d.steps != null) out.push(kv("Шаги сегодня", d.steps.toLocaleString("ru-RU")));
    const hr = d.hr_rest || d.hr_avg || (n && n.hr_avg); if (hr) out.push(kv("Пульс", Math.round(hr) + " уд/мин"));
    if (h.nights.length > 1) { const s = h.nights.reduce((a, x) => a + x.minutes, 0) / h.nights.length; out.push(kv("Сон в среднем", dur(s))); }
    if (h.note) out.push(mk("p", "nt w", cap(h.note)));
    return card("Здоровье", "с часов", ...out);
  }
  function money(m) {
    const s = m.spending, mon = new Date().toLocaleDateString("ru-RU", { month: "long" });
    if (!s) return card("Мои траты", mon, note("В этом месяце покупок пока нет."));
    const b = mk("div", "big"); b.append(mk("b", "", rub(s.total)), mk("span", "", "в прошлом месяце " + rub(s.prev)));
    return card("Мои траты", btn("По категориям", "ps-ln", spend), b, ...s.groups.map((g) => kv(g.name, rub(g.total))));
  }
  function family(m) {
    const now = Date.now() / 1000, out = [], bd = (m.birthdays || []).slice(0, 3);
    V.soon.filter((x) => x.fam && x.end > now).slice(0, 3).forEach((x) => { const d = new Date(x.start * 1000); out.push(kv(x.title, near(d) + (x.all_day ? "" : " " + hm(d)))); });
    bd.forEach((b) => out.push(kv(b.name + (b.age ? ", " + b.age + " " + plural(b.age, "год", "года", "лет") : ""), near(day(b.next)), "bd")));
    if (!out.length) out.push(note("Здесь будут семейные события и дни рождения. Отметьте событие как «Семья» или добавьте день рождения."));
    return card("Семья", btn("Дни рождения", "ps-ln", bdays), ...out);
  }
  V.soon = [];
  function drawCards() {
    const m = V.me; if (!m) return cards.replaceChildren(note("Загружаю…"));
    if (m.fail) return cards.replaceChildren(note(m.fail));
    const bad = (k, t, f) => ((m.errors || []).includes(k) ? card(t, "", note("Не получилось прочитать данные. Попробуйте «Обновить».")) : f(m));
    cards.replaceChildren(bad("tasks", "Дела", tasks), bad("health", "Здоровье", health), bad("spending", "Мои траты", money), bad("birthdays", "Семья", family));
  }

  // ------------------------------------------------------------ окна
  function dialog(name) {
    const d = mk("dialog", "ps-d"), f = mk("form"), er = mk("p", "er"), bs = mk("div", "bs"); er.setAttribute("role", "alert");
    f.noValidate = true; f.append(mk("h3", "", name)); d.append(f); d.setAttribute("aria-label", name);
    f.addEventListener("submit", (e) => e.preventDefault());
    d.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter" && e.target.matches("input:not([type=checkbox])")) { e.preventDefault(); const b = bs.querySelector(".p"); if (b) b.click(); } }); d.addEventListener("close", () => d.remove());
    let down = false; d.addEventListener("mousedown", (e) => { down = e.target === d; }); d.addEventListener("click", (e) => { if (down && e.target === d) d.close(); });
    const field = (t, i, half) => { const l = mk("label", half ? "h" : ""); l.append(mk("span", "", t), i); f.append(l); return i; };
    const input = (type, v) => { const i = mk("input"); i.type = type; i.value = v || ""; return i; };
    const select = (l, v) => { const s = mk("select"); l.forEach(([k, t]) => { const o = mk("option", "", t); o.value = k; s.append(o); }); s.value = String(v); return s; };
    const run = async (b, fn) => {                    // повторный щелчок не отправит дважды
      if (d.dataset.busy) return; d.dataset.busy = "1"; const t = b.textContent; b.textContent = "Сохраняю…"; er.textContent = "";
      try { await fn(); d.close(); } catch (e) { er.textContent = e.message; } finally { delete d.dataset.busy; b.textContent = t; }
    };
    const open = () => { f.append(er, bs); document.body.append(d); d.showModal(); };
    return { d: d, f: f, er: er, bs: bs, field: field, input: input, select: select, run: run, open: open };
  }
  const LEAD = [["", "Как обычно"], ["0", "Не напоминать"], ["5", "За 5 минут"], ["15", "За 15 минут"], ["30", "За 30 минут"], ["60", "За час"], ["120", "За 2 часа"], ["1440", "За день"]];
  function edit(x, p) {
    p = p || {};
    if (V.off) return toast("Google Календарь не подключён. Запустите «Подключить Google Календарь.bat».");
    const D = dialog(x ? "Событие" : "Новое событие"), a = x ? new Date(x.start * 1000) : null, b = x ? new Date(x.end * 1000) : null, rec = !!(x && x.recurring);
    const next = Math.min(22, new Date().getHours() + 1), from0 = x ? (x.all_day ? "10:00" : hm(a)) : p.from || (ymd(p.date) === ymd(new Date()) ? pad(next) + ":00" : "10:00");
    const later = (t, m) => { const q = t.split(":").map(Number), v = Math.min(1439, q[0] * 60 + q[1] + m); return pad(Math.floor(v / 60)) + ":" + pad(v % 60); };
    const t = D.field("Название", D.input("text", x ? x.title : "")); t.placeholder = "Например, тренировка";
    const dt = D.field("День", D.input("date", ymd(x ? a : p.date)), true), all = D.input("checkbox"); all.checked = !!(x && x.all_day);
    const al = mk("label", "ck h"); al.append(all, "Весь день"); D.f.append(al);
    const s = D.field("Начало", D.input("time", from0), true), e = D.field("Конец", D.input("time", x && !x.all_day ? hm(b) : later(from0, 60)), true);
    const w = D.field("Где", D.input("text", x ? x.where : ""));
    const k = D.field("Чьё", D.select([["", "Моё"], ["1", "Семья"]], x && x.fam ? "1" : ""), true), lead = LEAD.slice(); lead[0] = ["", "Как обычно, за " + (V.info.remind || 15) + " мин"];
    if (x && x.remind != null && !lead.some((o) => o[0] === String(x.remind))) lead.push([String(x.remind), "За " + x.remind + " мин"]);
    const r = D.field("Напомнить", D.select(lead, x && x.remind != null ? x.remind : ""), true);
    if (x && x.remind != null) r.options[0].disabled = true;
    let rep = null;
    if (!x) {
      rep = D.field("Повтор", D.select(REP, ""));
      if ((V.info.bridge || 0) < 4) { rep.disabled = true; D.f.append(mk("p", "nt", "Чтобы создавать повторы, один раз запустите «Подключить Google Календарь.bat» и нажмите Enter.")); }
    }
    const times = () => { s.disabled = e.disabled = all.checked || rec; r.disabled = all.checked; };
    let len = x && !x.all_day ? Math.round((b - a) / 6e4) : 60;
    const mins = (v) => { const q = v.split(":").map(Number); return q[0] * 60 + q[1]; };
    s.addEventListener("change", () => { if (s.value) e.value = later(s.value, len); });
    e.addEventListener("change", () => { if (e.value && s.value && mins(e.value) > mins(s.value)) len = mins(e.value) - mins(s.value); });
    all.addEventListener("change", times);
    if (rec) { [t, dt, all, w].forEach((i) => { i.disabled = true; }); D.f.append(mk("p", "nt", "Это повторяющееся событие. Название и время меняются в самом Google Календаре, а здесь можно отметить, чьё оно, и выбрать напоминание.")); }
    times();
    const go = btn("Сохранить", "lkB p", () => D.run(go, async () => {
      const q = {};
      if (!rec) {
        if (!t.value.trim()) throw new Error("Напишите название.");
        if (!dt.value) throw new Error("Выберите день.");
        if (!all.checked && (!s.value || !e.value)) throw new Error("Укажите начало и конец.");
        const over = x && !x.all_day && ymd(a) !== ymd(b);
        if (!all.checked && !over && mins(e.value) <= mins(s.value)) throw new Error("Конец должен быть позже начала.");
        const moved = !x || all.checked !== !!x.all_day || dt.value !== ymd(a) || (!all.checked && (s.value !== hm(a) || e.value !== hm(b)));
        if (moved) Object.assign(q, { date: dt.value, all_day: all.checked }, all.checked ? {} : { start: s.value, end: e.value });
        if (!x || t.value.trim() !== x.title) q.title = t.value.trim();
        if (!x || w.value.trim() !== (x.where || "")) q.where = w.value.trim();
      }
      if (!!k.value !== !!(x && x.fam)) q.fam = !!k.value;
      if (r.value !== "" && (!x || Number(r.value) !== x.remind)) q.remind = Number(r.value);
      if (rep && rep.value) q.repeat = rep.value;
      if (x) { if (!Object.keys(q).length) return; await call("/api/calendar/update", Object.assign({ id: x.id, cal_id: x.cal_id, orig: x.orig, recurring: x.recurring }, q)); }
      else { await call("/api/calendar/add", q); V.at = day(dt.value); }
      after();
    }));
    if (x) {
      const del = (label, scope, ask) => { const z = btn(label, "lkB dl", () => { if (z.dataset.sure !== "1") { z.dataset.sure = "1"; z.textContent = ask; return; } D.run(z, async () => { await call("/api/calendar/delete", { id: x.id, cal_id: x.cal_id, orig: x.orig, recurring: x.recurring, scope: scope }); after(); }); }); return z; };
      if (!rec) D.bs.append(del("Удалить", "", "Точно удалить?"));
      else if ((V.info.bridge || 0) >= 4) D.bs.append(del("Удалить этот день", "one", "Точно удалить?"), del("Удалить все повторы", "series", "Удалить все повторы?"));
    }
    D.bs.append(mk("span", "sp"), btn("Отмена", "lkB", () => D.d.close()), go);
    D.open(); if (!x) t.focus();
  }
  function after() { load(); soon(); }

  function task(t, text) {
    const D = dialog(t ? "Дело" : "Новое дело"), n = D.field("Что сделать", D.input("text", t ? t.text : text)), d = D.field("Когда", D.input("date", t ? t.date : ymd(new Date())), true), r = D.field("Повтор", D.select(REP, t ? t.repeat : ""), true);
    const go = btn("Сохранить", "lkB p", () => D.run(go, async () => {
      if (!n.value.trim()) throw new Error("Напишите, что сделать.");
      await call("/api/personal/" + (t ? "edit" : "add"), { id: t && t.id, text: n.value, date: d.value, repeat: r.value });
      if (!t) cards.querySelectorAll(".ad input").forEach((i) => { i.value = ""; });
      loadMe();
    }));
    if (t) D.bs.append(btn("Удалить", "lkB dl", () => { D.d.close(); op("del", { id: t.id }, (x) => ["Дело удалено", () => op("restore", { item: x })]); }));
    D.bs.append(mk("span", "sp"), btn("Отмена", "lkB", () => D.d.close()), go); D.open(); n.focus();
  }
  function bdays() {
    const D = dialog("Дни рождения"), l = mk("div", "ls"), fill = () => l.replaceChildren(...((V.me && V.me.birthdays) || []).map((b) => {
      const r = kv(b.name, b.day + ", " + near(day(b.next))), z = btn("Убрать", "ps-ln", async () => { if (await op("birthday_del", { id: b.id }, (x) => ["Убрано: " + b.name, () => op("restore", { kind: "birthday", item: x })])) fill(); }); r.append(z); return r;
    }));
    fill(); D.f.append(l);
    const n = D.field("Имя", D.input("text"), true), d = D.field("День", D.input("text"), true); d.placeholder = "03.01 или 03.01.1960";
    const go = btn("Добавить", "lkB p", async () => {
      D.er.textContent = ""; go.disabled = true;
      try { await call("/api/personal/birthday", { name: n.value, day: d.value }); n.value = d.value = ""; await loadMe(); fill(); n.focus(); } catch (e) { D.er.textContent = e.message; }
      go.disabled = false;
    });
    D.bs.append(mk("span", "sp"), btn("Закрыть", "lkB", () => D.d.close()), go); D.open(); n.focus();
  }
  function spend() {
    const D = dialog("Мои траты"), t = mk("div", "lkS"), l = mk("div", "ls sp-l");
    const show = async (p) => {
      t.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.p === p))); l.replaceChildren(note("Загружаю…"));
      try {
        const s = await call("/api/spending/summary", { preset: p }), top = Math.max(1, ...s.groups.map((g) => g.total)); if (D.p !== p) return;
        l.replaceChildren(kv("Всего", rub(s.total), "t"), ...s.groups.map((g) => { const r = kv(g.name, rub(g.total), "br"), i = mk("i"); i.style.setProperty("--w", Math.round(g.total / top * 100) + "%"); r.append(i); return r; }));
        if (!s.groups.length) l.append(note("Покупок нет."));
      } catch (e) { l.replaceChildren(note(e.message)); }
    };
    [["month", "Этот месяц"], ["last_month", "Прошлый"]].forEach(([k, n]) => { const b = btn(n, "", () => { D.p = k; show(k); }); b.dataset.p = k; t.append(b); });
    D.f.append(t, l); D.bs.append(mk("span", "sp"), btn("Закрыть", "lkB", () => D.d.close())); D.open(); D.p = "month"; show("month");
  }

  // ------------------------------------------------------------ «Ближайшее» на главном экране
  let box = null;
  async function soon() {
    try { const t = new Date(), j = await call("/api/calendar/range?start=" + ymd(t) + "&end=" + ymd(plus(t, 14))); V.soon = j.items || []; } catch (_) { }   // без связи остаётся прошлый список
    drawNext(); if (root.isConnected) { sig = ""; draw(); }
  }
  function drawNext() {
    if (!box) return;
    const now = Date.now() / 1000, lim = +plus(new Date(), 8) / 1000, l = V.soon.filter((x) => x.end > now && x.start < lim).sort((a, b) => a.start - b.start).slice(0, 2);
    box.classList.toggle("no", !l.length);
    box.replaceChildren(mk("h3", "", "Ближайшее"), ...l.map((x) => {
      const d = new Date(x.start * 1000), r = mk("div", "nx" + (x.fam ? " f" : "")), t = mk("div");
      t.append(mk("b", "", x.title), mk("small", "", (x.start <= now ? (x.all_day ? "сегодня" : "идёт до " + hm(new Date(x.end * 1000))) : cap(near(d)) + (x.all_day ? "" : " в " + hm(d))) + (x.where ? ", " + x.where : "")));
      r.append(mk("i"), t); return r;
    }), btn("Открыть календарь", "lkB", () => window.JLOOK.go("personal")));
  }

  window.JPERS = {
    show(el) {
      if (root.parentNode !== el || el.children.length !== 1) { el.replaceChildren(root); sig = ""; }
      if (!V.busy && Date.now() - V.got > 55e3) load(); else draw();
      if (Date.now() - V.meAt > 55e3) loadMe();
    },
    at(d) { V.at = day(d); S.view = "week"; save(); V.scroll = null; load(); },      // из «Планов»: показать неделю поездки
    next(el) { box = el; soon(); setInterval(soon, 120e3); },
    edit: edit,
  };
})();
