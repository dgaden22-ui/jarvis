/* Треды агента (23.12.2026, просьба пользователь): список задач в панели «Работа агента», окно треда справа
   (этапы, переписка, файлы, ответ) и просмотр файла в центре — правки к нему пишутся в тред рядом.
   Данные: GET /api/agent/live (threads, jobs, questions), /api/agent/threads/… (server_parts/team_settings.py).
   Откат: убрать подключение этого файла в index.html. */
(function () {
  "use strict";
  const panel = document.getElementById("today");
  if (!panel || !window.JAGENT || !window.JAGENT.ui) return;
  const U = window.JAGENT.ui, mk = U.mk;

  const css = document.createElement("style");
  css.textContent = `
  #thBox{padding:2px 6px 8px;font-size:13px}
  #thBox .thNew{display:flex;gap:6px;margin:2px 0 8px}
  #thBox .thNew input{flex:1;min-width:0;font:inherit;font-size:13px;padding:7px 10px;color:var(--text);background:var(--fill);border:1px solid var(--line);border-radius:var(--r-m)}
  #thBox .thNew input:focus{outline:none;border-color:var(--accent)}
  .thRow{display:flex;gap:9px;align-items:flex-start;width:100%;text-align:left;font:inherit;color:var(--text-2);background:none;border:0;border-radius:var(--r-m);padding:7px 8px;cursor:pointer}
  .thRow:hover,.thRow:focus-visible{background:var(--fill);outline:none}
  .thRow.on{background:var(--fill-2)}
  .thRow .d{width:9px;height:9px;border-radius:50%;margin-top:5px;flex:none;background:var(--faint)}
  .d.running{background:var(--hot)!important;animation:thP 1.6s infinite} .d.ask{background:var(--warn)!important} .d.done{background:var(--ok)!important}
  .d.error,.d.interrupted{background:var(--danger)!important} .d.queued{background:none!important;border:2px solid var(--dim)}
  @keyframes thP{0%{box-shadow:0 0 0 0 rgba(255,184,107,.5)}70%{box-shadow:0 0 0 7px rgba(255,184,107,0)}100%{box-shadow:0 0 0 0 rgba(255,184,107,0)}}
  @media (prefers-reduced-motion:reduce){.d.running{animation:none!important}}
  .thRow .m{flex:1;min-width:0}
  .thRow .n{color:var(--text-hi);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .thRow.unread .n{font-weight:600}
  .thRow .s{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .thRow .s.ask{color:var(--warn)}
  .thH{display:flex;align-items:center;gap:6px;padding:4px 8px;font-size:12px;color:var(--muted)} .thH.w{color:var(--warn)} .thH.w b{min-width:18px;text-align:center;font-weight:600;border-radius:9px;padding:0 5px;background:var(--warn);color:#1b1405}
  #thDraw .uw{align-self:flex-end;display:flex;flex-direction:column;align-items:flex-end;gap:2px} #thDraw .uw .thL{font-size:12px;opacity:0;border:0;color:var(--muted)} #thDraw .uw:hover .thL,#thDraw .uw:focus-within .thL{opacity:1} #thDraw .uw .thL:hover{color:var(--accent)}
  #thDraw .ed{display:flex;flex-direction:column;gap:8px;border:1px solid var(--accent);border-radius:var(--r-m);padding:10px 12px} #thDraw .ed .r{display:flex;flex-wrap:wrap;gap:8px;align-items:center} #thDraw .ed textarea{flex:none!important;width:100%;height:96px;box-sizing:border-box;min-height:84px!important;max-height:none!important;resize:vertical!important;border:0!important;padding:2px!important;background:none!important}
  #thDraw .ed select{font:inherit;font-size:13px;color:var(--text);background:var(--bg-pop);border:1px solid var(--line-2);border-radius:var(--r-m);padding:6px 8px;max-width:100%}
  #thDraw .oldT summary{cursor:pointer;font-size:12.5px;color:var(--muted)} #thDraw .oldT>div{display:flex;flex-direction:column;gap:10px;margin-top:10px;padding-left:12px;border-left:2px solid var(--line-2);opacity:.75}
  #thDraw .q .qt{white-space:pre-line} #thDraw .a .ft.warn{color:var(--warn)}
  #thDraw .mr{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border:1px solid var(--line);border-radius:var(--r-m)} #thDraw .mr>div{flex:1;min-width:0;overflow-wrap:anywhere} #thDraw .mr small{display:block;color:var(--muted);font-size:12.5px;white-space:pre-wrap;margin-top:3px} #thDraw .mh{font-size:13px;color:var(--muted);margin-top:8px}
  .thMore{font:inherit;font-size:12px;color:var(--muted);background:none;border:0;padding:4px 8px;cursor:pointer}
  .thMore:hover{color:var(--accent)}
  .thL{font:inherit;color:var(--accent);background:none;border:0;border-bottom:1px solid var(--accent-dim);padding:0;cursor:pointer;text-align:left}
  .thL:hover,.thL:focus-visible{color:var(--accent-hi);border-color:var(--accent);outline:none}
  #thDraw{position:fixed;right:0;top:0;bottom:0;width:var(--thw,clamp(440px,42vw,1000px));max-width:100vw;z-index:71;display:none;flex-direction:column;background:var(--bg-pop);border-left:1px solid var(--line-2);color:var(--text);font-size:14px;line-height:1.5}
  #thDraw.on{display:flex}
  #thDraw .hd,#thView .hd{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid var(--line);flex:none;min-height:56px}
  #thDraw .hd .t,#thView .hd .t{flex:1;min-width:0;font-size:15px;font-weight:600;color:var(--text-hi);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .thB{font:inherit;font-size:13px;padding:6px 11px;color:var(--text);background:var(--fill);border:1px solid var(--line);border-radius:var(--r-m);cursor:pointer;white-space:nowrap}
  .thB:hover,.thB:focus-visible{background:var(--fill-2);border-color:var(--accent);outline:none}
  .thB.stop{color:var(--danger-text);border-color:rgba(255,143,120,.45)}
  #thDraw .ms>*{width:100%;max-width:860px;margin-left:auto;margin-right:auto;flex:none;box-sizing:border-box} #thDraw .ms>.u{width:fit-content;max-width:min(88%,700px);margin-right:max(0px,calc((100% - 860px)/2))}
  #thDraw form>*{max-width:860px;margin-left:auto;margin-right:auto}
  #thDraw.home .thRow{padding:8px 12px;font-size:calc(13.5px + var(--fs,0px))} #thDraw.home .ms{gap:1px} #thDraw.home .thRow .s{font-size:calc(12.5px + var(--fs,0px))}
  .thG{display:flex;align-items:center;gap:8px;font:inherit;font-size:calc(13px + var(--fs,0px));color:var(--muted);background:none;border:0;padding:8px 12px;margin-top:12px;cursor:pointer;text-align:left} .thG:first-child{margin-top:0}
  .thG:hover,.thG:focus-visible{color:var(--text-hi);outline:none} .thG::before{content:"";width:6px;height:6px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:rotate(45deg) translate(-2px,-1px);flex:none} .thG[aria-expanded=false]::before{transform:rotate(-45deg)} .thG.w{color:var(--warn)}
  #thDraw .grip{position:absolute;left:-4px;top:0;bottom:0;width:9px;cursor:col-resize;z-index:2;touch-action:none} #thDraw .grip:hover,#thDraw .grip.on{background:linear-gradient(90deg,transparent 4px,var(--accent) 4px,var(--accent) 6px,transparent 6px)}
  .thB.back{padding:6px 10px} .thB.x{padding:4px 11px;font-size:17px;line-height:1.2}
  .thB.rec{border-color:var(--warn)}
  .thB:disabled{opacity:.5;cursor:default}
  #thDraw .ms{flex:1;overflow:auto;padding:14px;display:flex;flex-direction:column;gap:12px}
  #thDraw .u{align-self:flex-end;max-width:88%;background:var(--fill-2);border-radius:12px 12px 3px 12px;padding:8px 12px;white-space:pre-wrap;overflow-wrap:anywhere}
  #thDraw .a{overflow-wrap:anywhere;color:var(--text)} #thDraw .a p{margin:0 0 8px} #thDraw .a pre{overflow:auto;font-size:12.5px;background:rgba(0,0,0,.2);padding:8px;border-radius:var(--r-s)}
  #thDraw .a a{color:var(--accent)}
  #thDraw .a .ft{font-size:12px;color:var(--muted);margin-top:4px}
  #thDraw .a.bad{border-left:2px solid var(--danger);padding-left:10px}
  #thDraw .nt{font-size:12.5px;color:var(--muted);text-align:center}
  .thF{display:flex;align-items:center;gap:10px;width:100%;text-align:left;font:inherit;font-size:13px;color:var(--text);background:var(--fill);border:1px solid var(--line-2);border-radius:var(--r-m);padding:9px 11px;margin-top:6px;cursor:pointer}
  .thF:hover,.thF.on,.thF:focus-visible{border-color:var(--accent);background:var(--fill-2);outline:none}
  .thF b{font-size:11px;font-weight:600;color:var(--accent);flex:none;min-width:34px}
  .thF span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #thDraw .wk{border:1px solid rgba(255,184,107,.4);background:rgba(255,184,107,.05);border-radius:var(--r-m);padding:10px 12px;font-size:13px}
  #thDraw .wk .h{display:flex;align-items:center;gap:8px;color:var(--text-hi);margin-bottom:6px}
  #thDraw .wk .h .c{margin-left:auto;color:var(--muted);font-variant-numeric:tabular-nums}
  #thDraw .wk ul{list-style:none;margin:0;padding:0} #thDraw .wk li{display:flex;gap:8px;padding:2px 0}
  #thDraw .wk li .ic{width:8px;height:8px;border-radius:50%;margin-top:6px;flex:none;background:var(--faint)}
  #thDraw .wk li.completed .ic{background:var(--ok)} #thDraw .wk li.in_progress .ic{background:var(--hot)}
  #thDraw .wk li .tx{flex:1;min-width:0;overflow-wrap:anywhere} #thDraw .wk li.completed .tx{color:var(--dim);text-decoration:line-through} #thDraw .wk li.in_progress .tx{color:var(--text-hi)}
  #thDraw .wk li .act{display:block;font-size:12px;color:var(--hot)} #thDraw .wk li .du{font-size:12px;color:var(--dim)}
  #thDraw .q{border:1px solid var(--warn);border-radius:var(--r-m);padding:11px 12px;display:flex;flex-direction:column;gap:6px}
  #thDraw .q .thB{white-space:normal;text-align:left}
  #thDraw form{flex:none;border-top:1px solid var(--line);padding:10px 12px}
  #thDraw .ctx{font-size:12.5px;color:var(--accent);margin-bottom:6px;display:none;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #thDraw .att{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:6px} #thDraw .att:empty{display:none}
  #thDraw .err{font-size:12.5px;color:var(--danger);margin-bottom:6px}
  #thDraw form .r{display:flex;gap:8px;align-items:flex-end}
  #thDraw textarea{flex:1;min-width:0;resize:none;font:inherit;color:var(--text);background:var(--fill);border:1px solid var(--line-2);border-radius:var(--r-m);padding:9px 11px;max-height:180px}
  #thDraw textarea:focus{outline:none;border-color:var(--accent)}
  #thView{position:fixed;left:0;top:0;bottom:0;right:var(--thw,clamp(440px,42vw,1000px));z-index:70;display:none;flex-direction:column;background:var(--bg-pop);color:var(--text)}
  #thView.on{display:flex}
  #thView .bd{flex:1;min-height:0;overflow:auto;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.22)}
  #thView iframe{width:100%;height:100%;border:0;background:#fff}
  #thView img,#thView video{max-width:100%;max-height:100%;object-fit:contain}
  #thView img.full{max-width:none;max-height:none;margin:auto}
  #thView pre,#thView .doc{align-self:flex-start;width:min(860px,100%);margin:0 auto;padding:24px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px;line-height:1.55;color:var(--text)}
  #thView pre{font-family:Consolas,monospace;font-size:13px}
  #thView .no{color:var(--muted);text-align:center;padding:30px;font-size:14px}
  .thVers{position:relative} .thVers .mn{position:absolute;right:0;top:calc(100% + 6px);z-index:3;width:300px;max-height:60vh;overflow:auto;background:var(--bg-pop);border:1px solid var(--line-2);border-radius:var(--r-m);box-shadow:0 14px 40px rgba(0,0,0,.45);padding:6px}
  .thVers .mn button{display:block;width:100%;text-align:left;font:inherit;font-size:13px;color:var(--text);background:none;border:0;border-radius:var(--r-s);padding:8px 10px;cursor:pointer}
  .thVers .mn button:hover,.thVers .mn button:focus-visible,.thVers .mn button.on{background:var(--fill-2);outline:none}
  .thVers .mn small{display:block;font-size:12px;color:var(--muted)}
  #thView .old{display:flex;align-items:center;gap:12px;flex:none;padding:9px 14px;font-size:13.5px;color:var(--text-hi);background:rgba(255,184,107,.12);border-bottom:1px solid var(--warn)} #thView .old span{flex:1}
  #thView .old[hidden]{display:none}
  #thView .up{font-size:12.5px;color:var(--ok)}
  @media (max-width:900px){#thView{right:0;bottom:45vh}#thDraw{width:100vw;top:auto;height:45vh;border-left:0;border-top:1px solid var(--line-2)}#thDraw.solo{top:0;height:auto}}
  `;
  document.head.appendChild(css);

  const post = async (url, data) => {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || d.error) throw new Error(d.error || "Джарвис не ответил, попробуйте ещё раз");
    return d;
  };
  const btn = (text, cls, fn, title) => { const b = mk("button", "thB " + (cls || ""), text); b.type = "button"; if (title) b.title = title; if (fn) b.addEventListener("click", fn); return b; };
  const STATE = { running: "работает", queued: "в очереди", done: "готово", error: "не вышло", stopped: "остановлен", interrupted: "прервался" };

  // ------------------------------------------------------------ список в панели
  const box = mk("div"); box.id = "thBox";
  (panel.querySelector(".scroll") || panel).prepend(box);
  const nf = mk("form", "thNew"), ni = mk("input"), listEl = mk("div");
  ni.placeholder = "Новая задача агенту…"; ni.setAttribute("aria-label", "Новая задача агенту");
  nf.append(ni, Object.assign(btn("Начать"), { type: "submit" }));
  nf.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = ni.value.trim();
    if (!text) return;
    ni.disabled = true;
    try { const d = await post("/api/agent/threads", { text }); ni.value = ""; ni.placeholder = "Новая задача агенту…"; open(d.thread); }
    catch (err) { ni.value = text; ni.title = err.message; listErr(err.message); }
    ni.disabled = false;
    window.JAGENT.poll(true);
  });
  box.append(nf, listEl);
  let live = null, all = false, sigL = "", errT = "";
  function listErr(t) { errT = t; sigL = ""; drawList(); setTimeout(() => { errT = ""; sigL = ""; drawList(); }, 8000); }
  function ago(t) {
    const s = U.nowS() - (t || 0);
    if (s < 60) return "только что";
    if (s < 3600) return Math.round(s / 60) + " мин назад";
    if (s < 86400) return U.hhmm(t);
    return new Date(t * 1000).toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
  }
  function rowBtn(r) {
    const b = mk("button", "thRow" + (r.t.unread && r.t.id !== cur ? " unread" : "") + (r.t.id === cur ? " on" : ""));
    b.type = "button"; b.title = r.t.title;
    const m = mk("span", "m");
    m.append(mk("div", "n", r.t.title), mk("div", "s" + (r.ask ? " ask" : ""), r.sub));
    b.append(mk("span", "d " + (r.ask ? "ask" : r.t.state)), m);
    if (r.t.pinned) { const p = mk("span", "pinI"); p.title = "Закреплена"; b.append(p); }
    b.addEventListener("click", () => open(r.t.id));
    if (window.JMENU) JMENU.at(b, () => rowMenu(r));
    return b;
  }
  async function toTrash(t) {
    try { await post(`/api/agent/threads/${t.id}/delete`); } catch (e) { if (cur || home) fail(e.message); else listErr(e.message); return; }
    if (cur === t.id) list(true);
    window.JAGENT.poll(true);
    JMENU.toast("Задача в корзине", "Вернуть", async () => { await JTRASH.restore("thread", t.id); });
  }
  function rowMenu(r) {                                // меню правой кнопки (просьба пользователь 23.12)
    const t = r.t, busy = t.state === "running" || t.state === "queued", j = ((live && live.jobs) || []).find((x) => x.thread === t.id);
    const go = async (what, data) => { try { await post(`/api/agent/threads/${t.id}/${what}`, data); } catch (e) { if (cur || home) fail(e.message); else listErr(e.message); } window.JAGENT.poll(true); if (cur === t.id) load(); };
    return [
      { t: "Открыть", fn: () => open(t.id) },
      { t: t.pinned ? "Открепить" : "Закрепить", fn: () => go("set", { pinned: !t.pinned }) },
      { t: "Переименовать", fn: async () => { const n = await JMENU.text("Название задачи", t.title); if (n && n !== t.title) go("set", { title: n }); } },
      "-",
      j ? { t: "Остановить", fn: async () => { try { await post("/api/agent/stop", { id: j.id }); } catch (_) { } window.JAGENT.poll(true); } } : null,
      { t: "Удалить", bad: true, off: busy, tip: busy ? "Сначала остановите задачу" : "", fn: async () => {
        toTrash(t);
      } },
    ];
  }
  function drawList() {
    if (!live) return;
    const ts = live.threads || [], asks = {}, jobs = {}, why = {};
    (live.questions || []).forEach((q) => { asks[q.thread] = q; });
    (live.jobs || []).forEach((j) => { jobs[j.thread] = j; });
    (live.queue || []).forEach((q) => { if (q.thread && !why[q.thread]) why[q.thread] = q.why; });
    const active = ts.filter((t) => t.state === "running" || t.state === "queued").length;
    const n = all ? ts.length : Math.max(innerHeight > 1100 ? 9 : 5, active);
    const every = ts.map((t) => {
      const j = jobs[t.id], c = j ? U.counts(j.plan) : null;
      let sub = t.last || STATE[t.state] || "";
      if (asks[t.id]) sub = "Ждёт ответа: " + asks[t.id].question;
      else if (j) sub = c.n ? `Этап ${c.idx} из ${c.n}` + (c.cur ? ": " + c.cur.text : "") : ((j.steps || []).length ? U.human(j.steps[j.steps.length - 1]) : "Разбирается в задаче");
      else if (t.state === "queued") sub = "В очереди" + (why[t.id] ? ": " + why[t.id] : "");
      else sub = (STATE[t.state] || "") + ", " + ago(t.updated) + (t.files ? ", файлов: " + t.files : "");
      const ask = !!asks[t.id], busy = !!j || t.state === "running" || t.state === "queued";
      if (!ask && !busy && t.unread && t.id !== cur) sub += ", ещё не открыто";
      if (!ask && !busy && t.unread && t.state === "done") sub = "Готово, посмотрите результат, " + ago(t.updated);
      return { t, sub, ask, wait: ask || (!busy && (t.state === "interrupted" || (t.unread && t.id !== cur))), g: t.pinned ? 3 : ask || (!busy && (t.state === "interrupted" || (t.unread && t.id !== cur))) ? 0 : busy ? 1 : 2 };
    });
    const waits = every.filter((r) => r.wait), rows = [...waits, ...every.filter((r) => !r.wait)].slice(0, Math.max(n, waits.length));
    window.JAGENT.waiting = waits.length;              // счётчик на кнопке в шапке (look_v3.js)
    if (home) drawHome(every);
    const sig = JSON.stringify([rows.map((r) => [r.t.id, r.t.title, r.t.state, r.t.unread, r.sub, r.t.pinned, r.wait]), cur, all, ts.length, errT]);
    if (sig === sigL) return;
    sigL = sig;
    listEl.replaceChildren();
    if (errT) { const e = mk("div", "", errT); e.style.cssText = "color:var(--danger);padding:2px 8px 6px"; listEl.append(e); }
    if (waits.length) { const h = mk("div", "thH w", "Ждут вас"); h.append(mk("b", "", String(waits.length))); listEl.append(h); }
    rows.forEach((r, i) => { if (waits.length && i === waits.length) listEl.append(mk("div", "thH", "Остальные")); listEl.append(rowBtn(r)); });
    if (ts.length > n || all) { const m = mk("button", "thMore", all ? "Свернуть список" : "Все задачи: " + ts.length); m.type = "button"; m.addEventListener("click", () => { all = !all; drawList(); }); listEl.append(m); }
  }

  // ------------------------------------------------------------ окно треда
  const dr = mk("section"); dr.id = "thDraw"; dr.setAttribute("aria-label", "Тред агента");
  const hd = mk("div", "hd"), hdT = mk("div", "t"), ms = mk("div", "ms"), form = mk("form"), ctx = mk("div", "ctx"), err = mk("div", "err"), ta = mk("textarea");
  const stopB = btn("Остановить", "stop", async () => { stopB.disabled = true; try { await post("/api/agent/stop", { id: T && T.job ? T.job.id : "-" }); } catch (_) { } load(); });
  const arcB = btn("Удалить", "", () => { if (T) toTrash(T); }, "В корзину на 30 дней. Готовые файлы останутся на месте");
  const backB = btn("‹ Назад", "back", () => list(), "Ко всем задачам");
  const hideB = btn("×", "x", () => close(), "Закрыть окно (Esc)"); hideB.setAttribute("aria-label", "Закрыть окно");
  hd.append(backB, hdT, stopB, arcB, hideB);
  const tell = () => document.dispatchEvent(new CustomEvent("jthread", { detail: { id: cur, on: !!(cur || home) } }));
  ta.rows = 2; ta.setAttribute("aria-label", "Сообщение агенту");
  const row = mk("div", "r"), send = Object.assign(btn("Отправить"), { type: "submit" });
  const attIn = mk("input"), attL = mk("div", "att"); attIn.type = "file"; attIn.multiple = true; attIn.hidden = true;
  const attB = btn("Файл", "", () => attIn.click(), "Приложить файл или фото (можно перетащить сюда или вставить Ctrl+V)");
  let atts = [];
  function drawAtts() {
    attL.replaceChildren(...atts.map((a) => { const b = btn(a.name + (a.id ? "" : a.err ? ": " + a.err : ", загружаю…") + "  ×", "", () => { atts = atts.filter((x) => x !== a); drawAtts(); }, "Убрать"); return b; }));
  }
  function attach(files) {
    [...files].slice(0, 10 - atts.length).forEach((f) => {
      const a = { name: f.name || "снимок.png", id: "" }; atts.push(a);
      a.p = fetch("/api/upload", { method: "POST", headers: { "X-Filename": encodeURIComponent(a.name) }, body: f })
        .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.error || "не загрузился"); a.id = j.id; })
        .catch((e) => { a.err = e.message; }).finally(drawAtts);
    });
    drawAtts();
  }
  attIn.addEventListener("change", () => { attach(attIn.files); attIn.value = ""; });
  dr.addEventListener("dragover", (e) => e.preventDefault());
  dr.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); attach(e.dataTransfer.files); });
  ta.addEventListener("paste", (e) => { const f = e.clipboardData && e.clipboardData.files; if (f && f.length) { e.preventDefault(); e.stopPropagation(); attach(f); } });
  row.append(attB, ta, send); err.hidden = true;
  form.append(ctx, err, attL, row);
  dr.append(hd, ms, form);
  const grip = mk("div", "grip"); grip.title = "Потяните, чтобы изменить ширину. Двойной щелчок: как было"; dr.append(grip);
  const setW = (v, end) => { if (window.JLOOK && JLOOK.threadWidth) return JLOOK.threadWidth(v, end); if (v) document.documentElement.style.setProperty("--thw", Math.max(440, Math.min(innerWidth - 420, v)) + "px"); else document.documentElement.style.removeProperty("--thw"); };
  grip.addEventListener("pointerdown", (e) => {
    e.preventDefault(); grip.setPointerCapture(e.pointerId); grip.classList.add("on");
    const mv = (x) => setW(innerWidth - x.clientX), up = (x) => { grip.classList.remove("on"); grip.removeEventListener("pointermove", mv); if (Math.abs(x.clientX - e.clientX) > 3) setW(innerWidth - x.clientX, true); };
    grip.addEventListener("pointermove", mv); grip.addEventListener("pointerup", up, { once: true });
  });
  grip.addEventListener("dblclick", () => setW(0, true));
  const vw = mk("section"); vw.id = "thView"; vw.setAttribute("aria-label", "Просмотр файла");
  const vh = mk("div", "hd"), vT = mk("div", "t"), vU = mk("span", "up"), vb = mk("div", "bd");
  const openB = btn("Открыть в программе", "", async () => { try { await post(`/api/agent/threads/${T.id}/files/${file}/open`); } catch (e) { fail(e.message); } });
  const dl = mk("a", "thB", "Скачать"); dl.style.textDecoration = "none";
  const undoB = btn("Вернуть как было", "", () => restore(0), "Вернуть предыдущую версию файла. Нынешняя тоже сохранится");
  const verBox = mk("div", "thVers"), verM = mk("div", "mn"), verB = btn("Версии", "", (e) => { e.stopPropagation(); verM.hidden = !verM.hidden; });
  verM.hidden = true; verBox.append(verB, verM);
  const oldBar = mk("div", "old"), oldT = mk("span"); oldBar.hidden = true;
  oldBar.append(oldT, btn("Вернуть эту версию", "rec", () => restore(ver)), btn("К нынешней", "", () => pickVer(0)));
  document.addEventListener("click", (e) => { if (!verBox.contains(e.target)) verM.hidden = true; });
  vh.append(vT, vU, undoB, verBox, openB, dl, btn("Закрыть файл", "", () => showFile(0)));
  vw.append(vh, oldBar, vb);
  document.body.append(vw, dr);

  let mem = false, edit = null;                          // mem — открыта память агента; edit — правим своё сообщение
  let home = false, sigH = "";                          // home — в окне список всех задач
  let cur = 0, T = null, file = 0, fileV = -1, ver = 0, sigT = "", tm = null, loading = false;
  const drafts = {};                                  // недописанное в каждом треде не теряется
  function fail(t) { err.textContent = t; err.hidden = !t; }
  const last = () => { let k = 0; try { k = +localStorage.getItem("jarvis.lastThread") || 0; } catch (_) { } const ts = (live && live.threads) || []; return ts.some((t) => t.id === k) ? k : ts.length ? ts[0].id : 0; };
  function reset() { if (mem) ta.value = drafts[0] || ""; mem = false; edit = null; attB.hidden = false; drafts[cur] = ta.value; T = null; file = 0; fileV = -1; sigT = sigH = ""; clearTimeout(tm); vw.classList.remove("on"); vb.replaceChildren(); atts = []; drawAtts(); fail(""); }
  function list(quiet) {                              // «Назад»: все задачи, внизу — новая
    reset(); cur = 0; home = true;
    dr.classList.add("on", "solo", "home"); hdT.textContent = "Задачи агента"; hdT.title = "";
    backB.hidden = stopB.hidden = arcB.hidden = true; ctx.style.display = "none"; ms.replaceChildren(); ms.scrollTop = 0;
    ta.value = drafts[0] || ""; ta.placeholder = "Новая задача агенту…"; sigL = ""; drawList(); tell(); if (!quiet) ta.focus();
  }
  // группы списка (просьба пользователь 23.12, как в Claude): ждут его, работают, остальные; щелчок по заголовку сворачивает
  const GR = ["Ждут вас", "В работе", "Не активно", "Закреплённые"];      // закреплённые — сверху и только если есть
  let shut = []; try { shut = JSON.parse(localStorage.getItem("jarvis.thShut")) || []; } catch (_) { }
  function group(name, i, rows) {
    const l = rows.filter((r) => r.g === i), b = mk("button", "thG" + (!i && l.length ? " w" : ""), name + " · " + l.length), off = shut.includes(i);
    if (i === 3 && !l.length) return [];
    b.type = "button"; b.dataset.g = i; b.setAttribute("aria-expanded", String(!off));
    b.addEventListener("click", () => { shut = off ? shut.filter((x) => x !== i) : [...shut, i]; try { localStorage.setItem("jarvis.thShut", JSON.stringify(shut)); } catch (_) { } sigH = ""; drawHome(rows); ms.querySelector(`.thG[data-g="${i}"]`).focus(); });
    return [b, ...(off ? [] : l.map(rowBtn))];
  }
  const trashB = mk("button", "thMore", "Корзина"); trashB.type = "button"; trashB.style.cssText = "align-self:flex-start;margin-top:12px;padding:6px 12px"; trashB.addEventListener("click", () => JTRASH.open());
  // память агента: правила, которые вы утвердили, и рецепты удачных задач (29.12)
  const memB = mk("button", "thMore", "Память агента и вкусы"); memB.type = "button"; memB.style.cssText = trashB.style.cssText + ";margin-top:0"; memB.addEventListener("click", () => memory());
  async function memory() {
    if (!mem) { drafts[0] = ta.value; ta.value = ""; }
    mem = true; fail(""); hdT.textContent = "Память агента"; backB.hidden = false; ta.placeholder = "Новое правило: как агенту делать всегда…"; attB.hidden = true;
    let d; try { const r = await fetch("/api/agent/memory", { cache: "no-store" }); d = await r.json(); if (!r.ok) throw new Error(d.error); } catch (e) { fail(e.message || "Память не открылась"); return; }
    if (!mem) return;
    const act = async (b, op, id, text) => { b.disabled = true; try { await post("/api/agent/memory", { op, id, text: text || "" }); } catch (e) { fail(e.message); } memory(); };
    const line = (text, small, ...bs) => { const r = mk("div", "mr"), t = mk("div", "", text); if (small) t.append(mk("small", "", small)); r.append(t, ...bs); return r; };
    const out = [mk("div", "mh", "Правила. Агент соблюдает их в каждой задаче")];
    d.rules.forEach((x) => out.push(x.state === "ask"
      ? line(x.text, "Агент предлагает запомнить", btn("Запомнить", "rec", (e) => act(e.currentTarget, "rule_yes", x.id)), btn("Не надо", "", (e) => act(e.currentTarget, "rule_no", x.id)))
      : line(x.text, "", btn("Удалить", "", (e) => act(e.currentTarget, "rule_del", x.id)))));
    if (!d.rules.length) out.push(mk("div", "nt", "Правил пока нет. Поправьте агента в задаче, и он предложит запомнить."));
    out.push(mk("div", "mh", "Вкусы и поправки. Джарвис соблюдает их в обычных командах"));
    (d.tastes || []).forEach((x) => out.push(line(x.text, x.from ? "Вы сказали: «" + x.from + "»" : "", btn("Удалить", "", (e) => act(e.currentTarget, "taste_del", x.id)))));
    if (!(d.tastes || []).length) out.push(mk("div", "nt", "Пока пусто. Скажите Джарвису, например: «никогда не включай ремиксы»."));
    out.push(mk("div", "mh", "Рецепты. Проверенные способы, агент берёт их в похожих задачах"));
    [...d.recipes].reverse().forEach((x) => out.push(line(x.title, (x.when ? "Когда: " + x.when + "\n" : "") + x.how + (x.uses ? "\nПригодился раз: " + x.uses : ""), btn("Удалить", "", (e) => act(e.currentTarget, "recipe_del", x.id)))));
    if (!d.recipes.length) out.push(mk("div", "nt", "Рецептов пока нет. Они появятся после удачных задач."));
    ms.replaceChildren(...out);
  }
  function drawHome(rows) {
    if (mem) return;
    const sig = JSON.stringify(rows.map((r) => [r.t.id, r.t.title, r.t.state, r.t.unread, r.sub, r.g, r.t.pinned])); if (sig === sigH) return; sigH = sig;
    ms.replaceChildren(...(rows.length ? [...[3, 0, 1, 2].flatMap((i) => group(GR[i], i, rows)), trashB, memB] : [mk("div", "nt", "Задач пока нет. Напишите первую внизу.")]));
  }
  function toggle(quiet) { if (cur || home) return close(); const k = last(); if (k) open(k, 0, quiet); else list(quiet); }
  function open(id, n, quiet) {
    if (mem) ta.value = drafts[0] || "";
    mem = false; attB.hidden = false; if (id !== cur) edit = null;
    if (cur || home) drafts[cur] = ta.value;
    home = false; dr.classList.remove("home"); backB.hidden = false; try { localStorage.setItem("jarvis.lastThread", id); } catch (_) { }
    if (id !== cur) { stopB.hidden = arcB.hidden = true; atts = []; drawAtts(); cur = id; T = null; sigT = ""; file = 0; fileV = -1; ms.replaceChildren(mk("div", "nt", "Открываю…")); hdT.textContent = "Тред"; ta.value = drafts[id] || ""; vw.classList.remove("on"); dr.classList.add("solo"); }
    dr.classList.add("on"); fail(""); sigL = ""; drawList(); tell();
    load().then(() => { if (n) showFile(n); });
    if (!quiet) ta.focus();
  }
  function close() { reset(); cur = 0; home = false; dr.classList.remove("on", "home"); sigL = ""; drawList(); tell(); }
  async function load() {
    if (!cur || loading) return;
    loading = true; clearTimeout(tm);
    const id = cur;
    try {
      const r = await fetch(`/api/agent/threads/${id}`, { cache: "no-store" });
      const d = await r.json();
      if (id === cur) {
        if (!r.ok) ms.replaceChildren(mk("div", "nt", d.error || "Тред не открылся"));
        else { T = d; draw(); }
      }
    } catch (_) { }
    loading = false;
    if (cur && id !== cur) return load();
    if (cur) tm = setTimeout(load, document.hidden ? 8000 : T && (T.job || T.state === "queued") ? 1500 : 5000);
  }
  function fileBtn(n) {
    const f = (T.files || []).find((x) => x.n === n);
    if (!f) return null;
    const b = mk("button", "thF" + (n === file ? " on" : ""));
    b.type = "button"; b.title = f.v ? "Открыть рядом с тредом" : "Файла уже нет на диске"; b.disabled = !f.v;
    b.append(mk("b", "", (f.name.split(".").pop() || "").toUpperCase()), mk("span", "", f.name));
    b.addEventListener("click", () => showFile(n));
    return b;
  }
  function draw() {
    const t = T;
    hdT.textContent = t.title; hdT.title = t.title;
    stopB.hidden = !t.job; if (t.job) stopB.disabled = false;
    arcB.hidden = !!t.job || t.state === "queued";
    const f = (t.files || []).find((x) => x.n === file);
    ctx.style.display = f ? "block" : "none"; ctx.textContent = f ? "Правки к файлу: " + f.name : "";
    ta.placeholder = t.question ? "Ответьте агенту своими словами…" : f ? "Что поправить в этом файле?" : t.job ? (t.job.hears ? "Дописать: агент учтёт сразу…" : "Дописать: агент возьмёт это следующим…") : "Продолжить: агент помнит, что делал…";
    const sig = JSON.stringify([t.msgs.length, t.seq, t.state, t.question, t.job && [t.job.plan, t.job.steps, (t.job.children || []).map((c) => [c.status, c.steps, c.plan])], (t.files || []).map((x) => x.v), file, t.msgs.map((m) => m.rule && m.rule.state)]);
    if (sig !== sigT && !(edit && !t.job && ms.contains(edit))) {
      edit = null;
      const first = !sigT, end = ms.scrollHeight - ms.scrollTop - ms.clientHeight < 80;
      sigT = sig;
      const top = [], asked = t.question && [...t.msgs].reverse().find((m) => m.who === "question"), tries = {};
      const idle = !t.job && t.state !== "queued";
      t.msgs.forEach((m) => {
        if (m === asked) return;                      // открытый вопрос — внизу, с кнопками
        let out = top;
        if (m.old) {                                   // прежняя попытка: свёрнута, но не потеряна
          if (!tries[m.old]) {
            const d = mk("details", "oldT"), n = t.msgs.filter((x) => x.old === m.old).length; tries[m.old] = mk("div"); d.append(mk("summary", "", "Прежняя попытка, сообщений: " + n), tries[m.old]); top.push(d);
          }
          out = { push: (x) => tries[m.old].append(x) };
        }
        if (m.who === "user") {
          const u = mk("div", "u", m.text); if (m.old || !idle) { out.push(u); return; }
          const w = mk("div", "uw"), e = mk("button", "thL", "Исправить и повторить"); e.type = "button"; e.addEventListener("click", () => editor(w, m)); u.style.maxWidth = "100%"; w.append(u, e); out.push(w); return;
        }
        if (m.who === "note") { out.push(mk("div", "nt", m.text)); return; }
        const a = mk("div", "a" + (m.final && !m.ok ? " bad" : ""));
        if (m.who !== "file" || !((m.files || []).length === 1 && t.files.some((x) => x.n === m.files[0] && x.name === m.text))) {
          const b = mk("div");
          if (typeof window.mdToHtml === "function") b.innerHTML = window.mdToHtml(m.text); else { b.textContent = m.text; b.style.whiteSpace = "pre-wrap"; }
          a.append(b);
        }
        [...new Set(m.files || [])].map(fileBtn).forEach((x) => x && a.append(x));
        if (m.final) a.append(mk("div", "ft" + (m.check === "none" ? " warn" : ""), (m.stopped ? "Остановлен" : m.ok ? "Готово" : "Не вышло") + " за " + U.dur(m.seconds) + ", " + U.hhmm(m.t)
          + (t.names && t.names[m.engine] ? ", " + t.names[m.engine] : "") + ({ ok: ", результат проверен", part: ", проверено частично", none: ", результат не проверен" }[m.check] || "")));
        if (m.rule && m.rule.state !== "off") {        // предложение запомнить замечание как правило
          const r = mk("div", "r"); r.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;margin-top:6px";
          const say = async (e, op, text) => { e.currentTarget.disabled = true; try { await post("/api/agent/memory", { op, id: m.rule.id, text: text || "" }); } catch (er) { fail(er.message); } load(); };
          if (m.rule.state === "ask") r.append(btn("Запомнить", "rec", (e) => say(e, "rule_yes")), btn("Не надо", "", (e) => say(e, "rule_no")));
          else r.append(mk("span", "ft", "Запомнено. Изменить можно в «Памяти агента»."));
          a.append(r);
        }
        out.push(a);
      });
      const out = top;
      if (t.job) out.push(work(t.job));
      else if (t.state === "queued") out.push(mk("div", "nt", "В очереди. Начнётся сама, как только освободится место."));
      if (t.state === "interrupted" && !t.job) out.push(btn("Продолжить с того же места", "rec", async (e) => {
        e.currentTarget.disabled = true;
        try { await post(`/api/agent/threads/${t.id}/reply`, { text: "Продолжай с того места, где остановился." }); } catch (er) { fail(er.message); }
        load();
      }));
      if (t.question) {
        const q = mk("div", "q"); q.append(mk("div", "qt", t.question.question));
        (t.question.options || []).forEach((o, i) => q.append(btn(o + (i + 1 === t.question.rec ? " (советует)" : ""), i + 1 === t.question.rec ? "rec" : "", async (e) => {
          e.currentTarget.disabled = true;
          try { await post("/api/agent/answer", { text: String(i + 1), job: t.question.job }); } catch (er) { fail(er.message); }
          load();
        })));
        out.push(q);
      }
      ms.replaceChildren(...out);
      if (first || end) ms.scrollTop = ms.scrollHeight;
    }
    const ck = ms.querySelector(".wk .c"); if (ck && t.job) ck.textContent = U.clock(U.nowS() - t.job.started);
    if (file) { if (!f) showFile(0); else if (f.v && f.v !== fileV) render(f); else drawVers(f); }
  }
  function editor(w, m) {                              // «Исправить и повторить»: новый текст, при желании другая нейросеть
    const e = mk("div", "ed"), x = mk("textarea"), s = mk("select"), r = mk("div", "r"), go = btn("Повторить", "rec", async () => {
      const text = x.value.trim(); if (!text) return;
      go.disabled = true; fail("");
      try { await post(`/api/agent/threads/${T.id}/retry`, { n: m.n, text, engine: s.value }); edit = null; sigT = ""; ta.value = ""; }
      catch (er) { fail(er.message); go.disabled = false; return; }
      load(); window.JAGENT.poll(true);
    });
    x.value = m.text; x.setAttribute("aria-label", "Исправленное сообщение"); s.setAttribute("aria-label", "На какой нейросети повторить");
    [{ id: "", title: "На той же нейросети" }, ...(T.engines || [])].forEach((o) => { const p = mk("option", "", o.title); p.value = o.id; s.append(p); });
    x.addEventListener("keydown", (k) => { if (k.key === "Enter" && (k.ctrlKey || k.metaKey)) { k.preventDefault(); go.click(); } if (k.key !== "Escape") k.stopPropagation(); });
    r.append(go, btn("Отмена", "", () => { edit = null; sigT = ""; draw(); }), s, mk("span", "ft", "Готовые файлы останутся, прежний ответ свернётся."));
    r.lastChild.style.cssText = "font-size:12px;color:var(--muted)";
    e.append(x, r); w.replaceWith(e); edit = e; x.focus();
  }
  function work(j) {
    const w = mk("div", "wk"), h = mk("div", "h"), c = U.counts(j.plan);
    h.append(mk("span", "", c.n ? `Этап ${c.idx} из ${c.n}` : "Работает"), mk("span", "c", U.clock(U.nowS() - j.started)));
    w.append(h);
    const kids = (j.children || []).filter((k) => k.status === "running");
    if ((j.plan || []).length) w.append(U.planList(j.plan, true));
    else if (kids.length) kids.forEach((k) => { w.append(mk("div", "", k.role || "Агент")); w.append((k.plan || []).length ? U.planList(k.plan, true) : U.timeline(k.steps, true, 4)); });
    else if ((j.steps || []).length) w.append(U.timeline(j.steps, true, 5));
    else w.append(mk("div", "", "Разбирается в задаче…"));
    if ((j.plan || []).length && (j.steps || []).length) { const s = mk("div", "", U.human(j.steps[j.steps.length - 1])); s.style.cssText = "color:var(--muted);font-size:12.5px;margin-top:6px"; w.append(s); }
    return w;
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = ta.value.trim(), id = cur;
    if (mem) {
      if (!text) return;
      try { await post("/api/agent/memory", { op: "rule_add", text }); ta.value = ""; memory(); } catch (er) { fail(er.message); }
      return;
    }
    if (!text || !(id || home) || send.disabled) return;
    send.disabled = true; fail("");
    try {
      await Promise.all(atts.map((a) => a.p));
      if (!id) {                                       // новая задача из списка — сразу её чат
        const d = await post("/api/agent/threads", { text, files: atts.filter((a) => a.id).map((a) => a.id) });
        atts = []; drawAtts(); ta.value = drafts[0] = ""; send.disabled = false; window.JAGENT.poll(true); if (home) open(d.thread); return;
      }
      await post(`/api/agent/threads/${id}/reply`, { text, file, files: atts.filter((a) => a.id).map((a) => a.id) });
      atts = []; drawAtts(); drafts[id] = ""; if (cur === id) ta.value = "";
    }
    catch (er) { fail(er.message); }
    send.disabled = false; load(); window.JAGENT.poll(true);
  });
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } e.stopPropagation(); });
  ni.addEventListener("keydown", (e) => e.stopPropagation());

  // ------------------------------------------------------------ просмотр файла и его версии
  const when = (t) => new Date(t * 1000).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  function pickVer(k) { ver = k; fileV = -1; verM.hidden = true; const f = T && T.files.find((x) => x.n === file); if (f) render(f); }
  async function restore(k) {
    undoB.disabled = true;
    try { const d = await post(`/api/agent/threads/${T.id}/files/${file}/restore?ver=${k}`); ver = 0; fileV = 0; fail(""); await load(); vU.textContent = "Возвращена версия от " + d.when; }
    catch (e) { fail(e.message); }
    undoB.disabled = false;
  }
  function drawVers(f) {
    const vs = f.vers || [];
    undoB.hidden = verBox.hidden = vs.length < 2;
    verB.textContent = "Версии: " + vs.length;
    const row = (k, a, b) => { const x = mk("button", k === ver ? "on" : "", a); x.type = "button"; x.append(mk("small", "", b)); x.addEventListener("click", () => pickVer(k)); return x; };
    verM.replaceChildren(...[...vs].reverse().map((v, i) => row(i ? v.k : 0, i ? when(v.t) : "Нынешняя", i ? v.label : when(v.t) + ", " + v.label)));
    const v = ver && vs.find((x) => x.k === ver);
    oldBar.hidden = !v; if (v) oldT.textContent = "Это прежняя версия от " + when(v.t) + ". Файл на диске не изменён.";
  }
  function showFile(n) {
    file = n; fileV = -1; ver = 0; sigT = "";
    vw.classList.toggle("on", !!n); dr.classList.toggle("solo", !n);
    if (!n) vb.replaceChildren();
    if (T) draw();
  }
  async function render(f) {
    const again = fileV > 0, id = cur, url = `/api/agent/threads/${id}/files/${f.n}`, src = url + "?v=" + f.v + (ver ? "&ver=" + ver : "");
    drawVers(f);
    fileV = f.v;
    vT.textContent = f.name; vT.title = f.name; dl.href = src; dl.download = f.name;
    vU.textContent = again ? "Обновлён" : ""; if (again) setTimeout(() => { vU.textContent = ""; }, 6000);
    const ext = (f.name.split(".").pop() || "").toLowerCase();
    let el;
    if (/^(png|jpe?g|webp|gif|bmp|svg)$/.test(ext)) { el = mk("img"); el.src = src; el.alt = f.name; el.title = "Щелчок: настоящий размер"; el.addEventListener("click", () => el.classList.toggle("full")); }
    else if (/^(mp4|webm|mov)$/.test(ext)) { el = mk("video"); el.src = src; el.controls = true; }
    else if (/^(mp3|wav|m4a|ogg)$/.test(ext)) { el = mk("audio"); el.src = src; el.controls = true; }
    else if (ext === "pdf") { el = mk("iframe"); el.src = src; el.title = f.name; }
    else if (/^html?$/.test(ext)) { el = mk("iframe"); el.setAttribute("sandbox", "allow-scripts"); el.src = src; el.title = f.name; }
    else if (/^(zip|apk|stl|doc|xls|ppt|rtf)$/.test(ext)) el = mk("div", "no", "Такой файл здесь не показать. Откройте его в программе.");
    else {
      el = mk("div", "no", "Открываю…"); vb.replaceChildren(el);
      let d = {};
      try { d = await (await fetch(url + "/text" + (ver ? "?ver=" + ver : ""), { cache: "no-store" })).json(); } catch (_) { }
      if (id !== cur || f.n !== file) return;
      if (!d.text) el = mk("div", "no", "В файле нет текста, который можно показать. Откройте его в программе.");
      else if (ext === "md" && typeof window.mdToHtml === "function") { el = mk("div", "doc"); el.innerHTML = window.mdToHtml(d.text); el.style.whiteSpace = "normal"; }
      else if (/^(docx|pptx)$/.test(ext)) el = mk("div", "doc", d.text);
      else el = mk("pre", "", d.text);
    }
    vb.replaceChildren(el);
  }

  // ссылка на файл агента в чате открывает его здесь, рядом с тредом
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest('a[href*="/api/agent/files/"]');
    if (!a || e.ctrlKey || e.metaKey || e.button) return;
    const p = new URL(a.href, location.href).searchParams;
    if (!p.get("t") || !p.get("n")) return;
    e.preventDefault(); e.stopPropagation();
    open(Number(p.get("t")), Number(p.get("n")));
  }, true);
  // «тред 12» в сообщениях чата — ссылка на этот тред (как в Claude)
  const feed = document.getElementById("feedList");
  function linkify(root) {
    if (!root || !root.ownerDocument) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), hits = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) if (/тред\s+№?\d+/i.test(n.data) && !n.parentElement.closest(".thL,a,pre,code,textarea")) hits.push(n);
    hits.forEach((n) => {
      const f = document.createDocumentFragment(); let at = 0;
      // «Название» (тред 12) — ссылкой становится название, иначе само «тред 12»
      n.data.replace(/«([^»]{2,80})» \(тред (\d+)\)|тред\s+№?(\d+)/gi, (m, name, a, b, i) => {
        f.append(n.data.slice(at, i));
        const l = mk("button", "thL", name || m); l.type = "button"; l.title = "Открыть тред";
        l.addEventListener("click", (e) => { e.stopPropagation(); open(Number(a || b)); });
        f.append(l); at = i + m.length; return m;
      });
      f.append(n.data.slice(at)); n.replaceWith(f);
    });
  }
  if (feed) {
    let q = 0;
    new MutationObserver(() => { cancelAnimationFrame(q); q = requestAnimationFrame(() => linkify(feed)); }).observe(feed, { childList: true, subtree: true });
    linkify(feed);
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !(cur || home)) return;
    e.preventDefault(); e.stopPropagation();
    if (file) showFile(0); else if (edit) { edit = null; sigT = ""; draw(); } else if (mem) list(); else close();
  }, true);
  document.addEventListener("jagent", (e) => { live = e.detail; drawList(); });
  window.JTHREADS = { open, close, list, toggle, get cur() { return cur; }, get on() { return !!(cur || home); } };
  live = window.JAGENT.data(); drawList(); window.JAGENT.poll(true);
})();
