/* Меню правой кнопки и свои окна «переименовать / удалить» (23.12.2026, просьба пользователь).
   JMENU.show(x, y, items): item = { t: "Текст", fn, bad: true — красный, off: true — недоступен, sub: [items] } или "-".
   JMENU.ask(заголовок, текст, кнопка) → true/false; JMENU.text(заголовок, значение) → строка или null.
   Подключено: чаты и проекты (index.html), задачи агента (threads_v1.js). */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  #jMenu{position:fixed;z-index:400;min-width:210px;max-width:320px;max-height:min(70vh,520px);overflow:auto;padding:5px;background:var(--bg-pop,#0c1a24);border:1px solid var(--line-2);border-radius:10px;box-shadow:0 14px 40px rgba(0,0,0,.4);font-size:calc(13.5px + var(--fs,0px))}
  #jMenu button{display:flex;align-items:center;gap:10px;width:100%;min-height:32px;padding:5px 10px;font:inherit;text-align:left;color:var(--text);background:none;border:0;border-radius:7px;cursor:pointer}
  #jMenu button span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap} #jMenu button.sub::after{content:"›";color:var(--muted)}
  #jMenu button:hover:not(:disabled),#jMenu button:focus-visible{background:var(--fill-2);color:var(--text-hi);outline:none} #jMenu button:disabled{opacity:.45;cursor:default}
  #jMenu button.bad,#jAsk button.bad{color:var(--danger-text,#ff8f78)} #jMenu hr{border:0;border-top:1px solid var(--line);margin:5px 8px}
  #jAsk{position:fixed;inset:0;z-index:401;display:flex;align-items:center;justify-content:center;background:rgba(0,6,12,.5)}
  #jAsk form{width:min(420px,calc(100vw - 32px));box-sizing:border-box;padding:20px;background:var(--bg-pop,#0c1a24);border:1px solid var(--line-2);border-radius:14px;box-shadow:0 18px 50px rgba(0,0,0,.45);color:var(--text);font-size:calc(14px + var(--fs,0px));line-height:1.45}
  #jAsk h3{margin:0 0 8px;font-size:calc(16px + var(--fs,0px));font-weight:600;color:var(--text-hi)} #jAsk p{margin:0;overflow-wrap:anywhere}
  #jAsk input{width:100%;box-sizing:border-box;font:inherit;padding:9px 11px;color:var(--text-hi);background:var(--fill);border:1px solid var(--line-2);border-radius:9px} #jAsk input:focus{outline:none;border-color:var(--accent)}
  #jAsk .b{display:flex;justify-content:flex-end;gap:8px;margin-top:18px} #jAsk .b button{font:inherit;min-height:36px;padding:0 15px;color:var(--text);background:var(--fill);border:1px solid var(--line-2);border-radius:9px;cursor:pointer} #jAsk .b button:hover,#jAsk .b button:focus-visible{border-color:var(--accent);outline:none} #jAsk .b button.bad{border-color:currentColor}
  #jToast{position:fixed;left:50%;bottom:104px;transform:translateX(-50%);z-index:402;display:flex;align-items:center;gap:14px;padding:10px 12px 10px 16px;color:var(--text-hi);background:var(--bg-pop,#0c1a24);border:1px solid var(--line-2);border-radius:11px;box-shadow:0 14px 40px rgba(0,0,0,.4);font-size:calc(14px + var(--fs,0px))}
  #jToast button{font:inherit;color:var(--accent);background:none;border:0;padding:4px 6px;cursor:pointer;font-weight:600} #jToast button:focus-visible{outline:1px solid var(--accent);border-radius:6px}
  #jTrash{position:fixed;inset:0;z-index:399;display:flex;align-items:center;justify-content:center;background:rgba(0,6,12,.5)}
  #jTrash section{display:flex;flex-direction:column;width:min(620px,calc(100vw - 32px));max-height:min(76vh,760px);background:var(--bg-pop,#0c1a24);border:1px solid var(--line-2);border-radius:14px;box-shadow:0 18px 50px rgba(0,0,0,.45);color:var(--text);font-size:calc(14px + var(--fs,0px))}
  #jTrash .hd{display:flex;align-items:center;gap:10px;padding:16px 20px 10px} #jTrash h3{flex:1;margin:0;font-size:calc(16px + var(--fs,0px));font-weight:600;color:var(--text-hi)}
  #jTrash .l{overflow:auto;padding:0 20px 18px} #jTrash h4{margin:14px 0 4px;font-size:calc(13px + var(--fs,0px));font-weight:400;color:var(--muted)} #jTrash p{color:var(--muted);margin:8px 0}
  #jTrash .r{display:flex;align-items:center;gap:8px;padding:8px 0;border-top:1px solid var(--line)} #jTrash .r div{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text-hi)} #jTrash .r small{display:block;font-size:calc(13px + var(--fs,0px));color:var(--muted)}
  #jTrash button{font:inherit;font-size:calc(13px + var(--fs,0px));min-height:32px;padding:0 12px;color:var(--text);background:var(--fill);border:1px solid var(--line-2);border-radius:8px;cursor:pointer;white-space:nowrap} #jTrash button:hover,#jTrash button:focus-visible{border-color:var(--accent);outline:none} #jTrash button.bad{color:var(--danger-text,#ff8f78)}
  `;
  document.head.appendChild(css);
  let menu = null, back = null;
  function hide(focus) { if (!menu) return; menu.remove(); menu = null; if (focus && back && back.isConnected) back.focus(); }
  function show(x, y, items) {
    if (!menu) back = document.activeElement;
    hide();
    const m = document.createElement("div"); m.id = "jMenu"; m.setAttribute("role", "menu");
    items.filter(Boolean).forEach((it) => {
      if (it === "-") return m.append(document.createElement("hr"));
      const b = document.createElement("button"), s = document.createElement("span");
      b.type = "button"; b.setAttribute("role", "menuitem"); s.textContent = it.t; b.append(s); b.disabled = !!it.off; if (it.tip) b.title = it.tip;
      if (it.bad) b.className = "bad"; if (it.sub) b.className = "sub";
      b.addEventListener("click", (e) => { e.stopPropagation(); if (it.sub) return show(x, y, it.sub); hide(); it.fn(); });
      m.append(b);
    });
    document.body.append(m); menu = m;
    m.style.left = Math.max(6, Math.min(x, innerWidth - m.offsetWidth - 6)) + "px"; m.style.top = Math.max(6, Math.min(y, innerHeight - m.offsetHeight - 6)) + "px";
    const f = m.querySelector("button:not(:disabled)"); if (f) f.focus({ preventScroll: true, focusVisible: false });
  }
  addEventListener("pointerdown", (e) => { if (menu && !menu.contains(e.target)) hide(); }, true);
  addEventListener("blur", () => hide()); addEventListener("resize", () => hide());
  addEventListener("wheel", (e) => { if (menu && !menu.contains(e.target)) hide(); }, { capture: true, passive: true });
  addEventListener("keydown", (e) => {                // раньше остальных: Esc закрывает меню, а не окно под ним
    if (!menu) return;
    const l = [...menu.querySelectorAll("button:not(:disabled)")], i = l.indexOf(document.activeElement);
    if (e.key === "Escape" || e.key === "Tab") hide(true);
    else if (e.key === "ArrowDown") l[(i + 1) % l.length].focus();
    else if (e.key === "ArrowUp") l[(i - 1 + l.length) % l.length].focus();
    else if (e.key === "Enter" || e.key === " ") { if (i >= 0) l[i].click(); }
    else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }, true);

  function box(title, fill, ok, bad) {
    return new Promise((res) => {
      const was = document.activeElement, d = document.createElement("div"), f = document.createElement("form"), h = document.createElement("h3"), b = document.createElement("div");
      d.id = "jAsk"; d.setAttribute("role", "dialog"); d.setAttribute("aria-modal", "true"); d.setAttribute("aria-label", title); h.textContent = title; b.className = "b";
      const mk = (t, type, cls) => { const x = document.createElement("button"); x.type = type; x.textContent = t; x.className = cls || ""; b.append(x); return x; };
      const no = mk("Отмена", "button"), yes = mk(ok, "submit", bad ? "bad" : ""), get = fill(f), done = (v) => { d.remove(); if (was && was.isConnected) was.focus(); res(v); };
      f.prepend(h); f.append(b); d.append(f); document.body.append(d);
      no.addEventListener("click", () => done(null)); d.addEventListener("pointerdown", (e) => { if (e.target === d) done(null); });
      f.addEventListener("submit", (e) => { e.preventDefault(); done(get()); });
      d.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Escape") { e.preventDefault(); done(null); }
        if (e.key === "Tab") { const l = [...f.querySelectorAll("input,button")], i = l.indexOf(document.activeElement); e.preventDefault(); l[(i + (e.shiftKey ? l.length - 1 : 1)) % l.length].focus(); }
      });
      const inp = f.querySelector("input"); if (inp) { inp.focus(); inp.select(); } else (bad ? no : yes).focus();                       // случайный Enter ничего не удалит
    });
  }
  let tst = null, tt = 0;
  function toast(text, label, fn) {                    // «В корзине · Вернуть» — 8 секунд, под мышью не гаснет
    if (tst) tst.remove();
    const d = document.createElement("div"), s = document.createElement("span"); d.id = "jToast"; d.setAttribute("role", "status"); s.textContent = text; d.append(s); tst = d;
    const off = () => { clearTimeout(tt); d.remove(); if (tst === d) tst = null; }, arm = () => { clearTimeout(tt); tt = setTimeout(off, 8000); };
    if (label) { const b = document.createElement("button"); b.type = "button"; b.textContent = label; b.addEventListener("click", async () => { off(); try { await fn(); } catch (e) { toast("Не получилось: " + e.message); } }); d.append(b); }
    d.addEventListener("pointerenter", () => clearTimeout(tt)); d.addEventListener("pointerleave", arm); document.body.append(d); arm();
  }
  window.JMENU = {
    toast,
    show, hide,
    at: (el, make) => el.addEventListener("contextmenu", (e) => {
      e.preventDefault(); e.stopPropagation();
      const r = el.getBoundingClientRect(), key = !e.clientX && !e.clientY;      // клавиша «Меню» — рядом со строкой
      show(key ? r.left + 20 : e.clientX, key ? r.bottom : e.clientY, make());
    }),
    ask: (title, text, ok) => box(title, (f) => { const p = document.createElement("p"); p.textContent = text; f.append(p); return () => true; }, ok || "Удалить", true).then((v) => !!v),
    text: (title, value) => box(title, (f) => { const i = document.createElement("input"); i.type = "text"; i.maxLength = 80; i.value = value || ""; i.setAttribute("aria-label", title); f.append(i); return () => i.value.trim() || null; }, "Сохранить"),
  };

  // ------------------------------------------------------------ корзина чатов и задач
  const el = (t, text, cls) => { const x = document.createElement(t); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
  async function call(body) {
    const r = await fetch("/api/trash", body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { cache: "no-store" }), d = await r.json().catch(() => ({}));
    if (!r.ok || d.error) throw new Error(d.error || "Джарвис не ответил"); return d;
  }
  const sync = (kind) => { if (kind === "chat" && window.jarvisSidebar) window.jarvisSidebar.refresh(); if (kind === "thread" && window.JAGENT) window.JAGENT.poll(true); };
  async function restore(kind, id) { await call({ kind, id: String(id), do: "restore" }); sync(kind); }
  let win = null, was = null;
  function closeT() { if (win) { win.remove(); win = null; if (was && was.isConnected) was.focus(); } }
  async function openT() {
    if (win) return; was = document.activeElement;
    win = el("div"); win.id = "jTrash"; win.setAttribute("role", "dialog"); win.setAttribute("aria-label", "Корзина");
    const s = el("section"), h = el("div", null, "hd"), l = el("div", null, "l"), x = el("button", "Закрыть"); x.type = "button"; x.addEventListener("click", closeT);
    h.append(el("h3", "Корзина"), x); s.append(h, l); win.append(s); document.body.append(win); x.focus();
    win.addEventListener("pointerdown", (e) => { if (e.target === win) closeT(); });
    const fillT = async () => {
      let d; try { d = await call(); } catch (e) { l.replaceChildren(el("p", e.message)); return; }
      l.replaceChildren(el("p", "Удалённое хранится 30 дней, потом исчезает само."));
      const part = (kind, name, items) => {
        if (!items.length) return; l.append(el("h4", name + " · " + items.length));
        items.forEach((t) => {
          const r = el("div", null, "r"), n = el("div", t.title), left = t.deleted ? Math.max(1, 30 - Math.floor((Date.now() / 1000 - t.deleted) / 86400)) : 0, dd = left % 10, dh = left % 100;
          n.title = t.title; n.append(el("small", t.deleted ? "удалится через " + left + (dd === 1 && dh !== 11 ? " день" : dd >= 2 && dd <= 4 && (dh < 12 || dh > 14) ? " дня" : " дней") : "убрана из списка раньше"));
          const a = el("button", "Вернуть"), b = el("button", "Удалить навсегда", "bad"); a.type = b.type = "button";
          const go = async (what) => { a.disabled = b.disabled = true; try { await call({ kind, id: String(t.id), do: what }); sync(kind); } catch (e) { toast("Не получилось: " + e.message); } fillT(); };
          a.addEventListener("click", () => go("restore"));
          b.addEventListener("click", async () => { if (await JMENU.ask("Удалить навсегда?", "«" + t.title + "» исчезнет вместе с перепиской. Вернуть будет нельзя.", "Удалить навсегда")) go("erase"); });
          r.append(n, a, b); l.append(r);
        });
      };
      part("chat", "Чаты", d.chats); part("thread", "Задачи агента", d.threads);
      if (!d.chats.length && !d.threads.length) l.append(el("p", "Сейчас здесь пусто."));
    };
    fillT();
  }
  addEventListener("keydown", (e) => { if (win && e.key === "Escape" && !document.getElementById("jAsk") && !menu) { e.preventDefault(); e.stopImmediatePropagation(); closeT(); } }, true);
  window.JTRASH = { open: openT, restore };

  // ------------------------------------------------------------ уведомления Windows: задача готова / агент ждёт ответа
  const N = "Notification" in window, away = () => document.hidden || !document.hasFocus();
  const state = () => N ? Notification.permission : "denied";
  function note(title, body, tag, thread) {
    if (state() !== "granted") return;
    try {
      const n = new Notification(title, { body: String(body || "").slice(0, 180), tag });      // tag: из нескольких окон придёт одно
      n.onclick = () => { window.focus(); n.close(); if (thread && window.JTHREADS) { if (window.JLOOK && JLOOK.on) JLOOK.go("chat"); JTHREADS.open(thread); } };
    } catch (e) { console.warn("[уведомления]", e); }
  }
  async function ask(test) {
    if (state() === "default") await Notification.requestPermission();
    if (!test) return;
    if (state() === "granted") note("Джарвис", "Уведомления работают", "jv-test");
    else toast("Браузер запретил уведомления. Их включают в настройках сайта localhost.");
  }
  let seen = null;
  document.addEventListener("jagent", (e) => {
    const d = e.detail || {}, now = {};
    (d.threads || []).forEach((t) => { now["t" + t.id] = t.state; });
    (d.questions || []).forEach((q) => { now["q" + q.thread + ":" + q.t] = "ask"; });
    if (seen && away()) {
      (d.threads || []).forEach((t) => {
        const old = seen["t" + t.id]; if (old !== "running" && old !== "queued") return;
        if (t.state === "done") note("Задача готова", t.title, "jv-" + t.id + "-" + Math.round(t.updated), t.id);
        else if (t.state === "error" || t.state === "interrupted") note(t.state === "error" ? "Задача не вышла" : "Задача прервалась", t.title, "jv-" + t.id + "-" + Math.round(t.updated), t.id);
      });
      (d.questions || []).forEach((q) => { const k = "q" + q.thread + ":" + q.t; if (!seen[k]) note("Агент ждёт ответа", q.question, "jv-" + k, q.thread); });
    }
    if (d.threads) seen = now;
  });
  // разрешение браузер спрашивает один раз, после первого щелчка в окне
  if (N && state() === "default") addEventListener("click", function first() { removeEventListener("click", first); try { if (localStorage.getItem("jarvis.noteAsked")) return; localStorage.setItem("jarvis.noteAsked", "1"); } catch (_) { } setTimeout(() => ask(false), 400); });
  window.JNOTE = { state, ask, note };
})();
