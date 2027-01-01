// Окно Джарвиса, обновление вида 22.11.2026: шапка в одну строку, честный «Мозг», кошелёк балансов,
// понятные ошибки, название чата в шапке разговора, свёртка пустых панелей, музыка — только когда играет.
// Подключается из index.html. Если что-то пошло не так — удалите строку <script src="/static/ui_v2.js">.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const css = `
  header{display:flex;flex-direction:column;align-items:flex-start;z-index:60}
  header #balBox{margin-top:6px}
  #hbar{display:flex;align-items:center;flex-wrap:nowrap;gap:8px;margin-top:12px;pointer-events:auto;font-size:11.5px;color:var(--muted)}
  #hbar #aiSel,#hbar #agSel{margin:0;font-size:11.5px;letter-spacing:0;text-transform:none}
  #hbar #aiSel>span:first-child,#hbar #agSel>span:first-child{display:none}
  .hdd{position:relative;display:inline-flex;align-items:center}
  #hbar .hdd .ddBtn{display:inline-flex;align-items:center;gap:6px;background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.25);
    border-radius:16px;color:#cfefff;font:inherit;font-size:11.5px;padding:4px 10px;cursor:pointer;white-space:nowrap}
  #hbar .hdd .ddBtn:hover,#hbar .hdd.open .ddBtn{border-color:var(--accent);background:rgba(70,200,255,.12)}
  #hbar .hdd .ddBtn .k{color:var(--muted)}
  #hbar .hdd .ddBtn .v{color:#e6f8ff;font-weight:500}
  #hbar .hdd .ddBtn .car{opacity:.6;font-size:10px}
  #hbar .hdd .ddBtn.warn{border-color:rgba(255,184,107,.6)}
  #hbar .hdd .ddBtn.warn .v{color:#ffcf9b}
  #hbar .hdd .ddMenu{display:none;position:absolute;top:calc(100% + 6px);left:0;z-index:80;min-width:240px;padding:8px;
    background:#071624;border:1px solid rgba(70,200,255,.35);border-radius:8px;box-shadow:0 14px 40px rgba(0,0,0,.6)}
  #hbar .hdd.open .ddMenu{display:block}
  #hbar .hdd .ddMenu .sec{font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:6px 6px 4px}
  #hbar .hdd .ddMenu .seg{display:flex!important;flex-direction:column;border:none!important;gap:2px;overflow:visible}
  #hbar .hdd .ddMenu .seg[hidden]{display:none!important}
  #hbar .hdd .ddMenu .seg button{display:block;width:100%;text-align:left;border:none!important;border-radius:5px;
    font-size:12px!important;letter-spacing:0!important;text-transform:none!important;padding:8px 10px!important;color:#cfefff}
  #hbar .hdd .ddMenu .seg button:hover:not(:disabled){background:rgba(70,200,255,.1)}
  #hbar .hdd .ddMenu .seg button.on{background:var(--accent);color:#04121c}
  #hbar .hdd .ddMenu .seg button.ddHide{display:none}
  #hbar .hdd .ddMenu .seg button .d{display:block;font-size:10.5px;opacity:.75;margin-top:2px}
  #hbar .hdd .now{font-size:10.5px;letter-spacing:0;text-transform:none;margin-left:2px}
  #hbar .hdd .now:empty{display:none}
  #hbar #phoneBtn{margin:0;border-radius:16px;font-size:11.5px;letter-spacing:0;text-transform:none;padding:4px 10px;color:#cfefff}
  /* шапка разговора: название чата вместо «Разговор», лишние кнопки убраны (они есть в чатах и справа) */
  #chatHead #resetBtn,#chatHead #histBtn,#chatHead #setBtn{display:none!important}
  #chatHead #chatTitle{font-size:12px;letter-spacing:0;text-transform:none;color:#e6f8ff;font-weight:500;
    overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;max-width:60%}
  #chatHead #chatTitle .pj{color:var(--muted);font-weight:400}
  #chatHead button{font-size:11px;letter-spacing:.04em}
  /* понятные ошибки: подробность — по наведению */
  .humErr{cursor:help;border-bottom:1px dotted rgba(255,184,107,.5)}
  /* правая колонка: вкладки помещаются, надпись под шаром читается */
  #rightp .tabs button{padding-left:4px!important;padding-right:4px!important;font-size:11px!important;letter-spacing:.04em!important;white-space:nowrap}
  #status{text-shadow:0 0 4px #01060c,0 0 10px #01060c,0 0 18px #01060c!important;letter-spacing:.12em!important;font-size:10px!important}
  /* пустые панели свёрнуты в строку (высоту задаёт раскладка) */
  .jw.jEmpty .scroll,.jw.jEmpty #calList{display:none}
  .jw.jEmpty>h3{margin-bottom:0}
  .jw.jNotesEmpty .scroll{display:none}
  .jDrawer{background:#071521 !important;backdrop-filter:none !important;z-index:55 !important;box-shadow:8px 0 24px rgba(0,0,0,.6)}
  #hbar #aiNow:not(.warn),#hbar #agNow:not(.warn){display:none}
  .jEmptyNote{display:none;font-size:11px;color:var(--muted);padding:2px 14px 10px}
  .jw.jEmpty .jEmptyNote{display:block}
  /* музыка: пока ничего не играет — одна строка «Музыка · Вкл» */
  #player.idle #ytwrap,#player.idle .ctl [data-media]{display:none!important}
  #player.idle{display:grid!important;grid-template-columns:1fr auto;align-items:center;column-gap:8px;row-gap:4px;padding-top:8px!important;padding-bottom:8px!important}
  #player.idle .np{margin:0;grid-column:1}
  #player.idle .ctl{margin:0;grid-column:2;grid-row:1 / span 2}
  #player.idle .ti{grid-column:1;margin:0;opacity:.75}
  #player.idle .vol{grid-column:1 / span 2;margin:0}
  /* чаты: подписи ярче, значок источника */
  #jSide .crow .m{color:#86aec2!important}
  #jSide .crow .src{flex:none;font-size:11px;line-height:18px;min-width:18px;height:18px;text-align:center;border-radius:4px;
    margin-top:1px;color:#04121c;background:rgba(255,179,107,.85);font-weight:600}
  #jSide .crow .src.ph{background:rgba(93,255,176,.8)}
  /* шторки на небольшом окне */
  body.j-drawer .jw.jDrawer{z-index:30!important;box-shadow:0 0 0 1px rgba(70,200,255,.35),18px 0 60px rgba(0,0,0,.7)!important}
  #jDrawerBtn{display:none}
  body.j-mid #jDrawerBtn,body.j-narrow #jDrawerBtn{display:inline-block}
  `;
  const st = document.createElement("style");
  st.id = "uiV2css";
  st.textContent = css;
  document.head.appendChild(st);

  const dash = () => (typeof DASH !== "undefined" ? DASH : null);

  // ------------------------------------------------------------ выпадающие списки в шапке
  function dropdown(box, label, segs, describe) {
    box.classList.add("hdd");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ddBtn";
    const menu = document.createElement("div");
    menu.className = "ddMenu";
    segs.forEach(([title, seg]) => {
      if (!seg) return;
      if (title) {
        const s = document.createElement("div");
        s.className = "sec";
        s.textContent = title;
        s.dataset.for = seg.id || "";
        menu.appendChild(s);
      }
      menu.appendChild(seg);
      seg.addEventListener("click", (e) => { if (e.target.closest("button")) setTimeout(() => box.classList.remove("open"), 60); });
    });
    box.insertBefore(btn, box.firstChild.nextSibling);
    box.insertBefore(menu, btn.nextSibling);
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const was = box.classList.contains("open");
      document.querySelectorAll(".hdd.open").forEach((x) => x.classList.remove("open"));
      if (!was) box.classList.add("open");
    });
    let mo = null, busy = false;
    const upd = () => {
      if (busy) return;
      busy = true;
      if (mo) mo.disconnect();
      try { updInner(); } finally {
        if (mo) mo.takeRecords();
        if (mo) mo.observe(menu, OBS);
        busy = false;
      }
    };
    const updInner = () => {
      const d = describe();
      btn.innerHTML = "";
      const k = document.createElement("span"); k.className = "k"; k.textContent = label;
      const v = document.createElement("span"); v.className = "v"; v.textContent = d.text;
      const c = document.createElement("span"); c.className = "car"; c.textContent = "▾";
      btn.append(k, v, c);
      btn.classList.toggle("warn", !!d.warn);
      btn.title = d.title || "";
      menu.querySelectorAll(".sec").forEach((s) => {
        const seg = s.nextElementSibling;
        const want = !!(seg && seg.hidden);
        if (s.hidden !== want) s.hidden = want;
      });
    };
    // следим только за меню (не за кнопкой, которую сами перерисовываем)
    const OBS = { subtree: true, attributes: true, attributeFilter: ["class", "hidden", "disabled"], childList: true, characterData: true };
    mo = new MutationObserver(() => upd());
    mo.observe(menu, OBS);
    upd();
    return { box, btn, menu, upd };
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".hdd")) document.querySelectorAll(".hdd.open").forEach((x) => x.classList.remove("open"));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") document.querySelectorAll(".hdd.open").forEach((x) => x.classList.remove("open"));
  });

  const onText = (seg) => { const b = seg && seg.querySelector("button.on"); return b ? b.textContent.trim() : ""; };
  const BRAIN_MAIN = { deepseek: "DeepSeek", claude: "Claude", none: "не подключён" };

  const setCls = (e, c, on) => { if (e && e.classList.contains(c) !== !!on) e.classList.toggle(c, !!on); };
  const setProp = (e, k, v) => { if (e && e[k] !== v) e[k] = v; };
  function brainFix() {
    const b = dash() && dash().brain;
    const seg = document.querySelector("#aiSel .seg");
    if (!b || !seg) return;
    const main = b.main || "";                          // новый Джарвис сообщает, кто основной мозг
    const claudeBtn = seg.querySelector('[data-ai="claude"]');
    const autoBtn = seg.querySelector('[data-ai="auto"]');
    const subBtn = seg.querySelector('[data-ai="claude_sub"]');
    if (subBtn) {
      setProp(subBtn, "disabled", !b.sub_ready);
      setCls(subBtn, "ddHide", b.sub_ready === undefined);   // старый Джарвис не знает этот режим
      setProp(subBtn, "title", b.sub_ready ? "Claude по подписке: без доплаты, с поиском в интернете. При сбое ответит DeepSeek"
                                 : "Сначала подключите подписку: «Подключить Claude по подписке.bat»");
    }
    seg.querySelectorAll("[data-backup]").forEach((x) => {
      if (/claude/i.test(x.dataset.ai + " " + (x.dataset.short || x.textContent))) setProp(x, "title", "Claude по API (ProxyAPI) — платно за каждый ответ");
    });
    if (main && main !== "claude") {
      setCls(claudeBtn, "ddHide", true);   // Claude сейчас не мозг — не показываем выбор, которого нет
      if (autoBtn) {
        const names = (b.backups || []).filter((x) => x.ready && x.id !== main).map((x) => x.short || x.title);
        const t = "Авто: " + (BRAIN_MAIN[main] || main) + (names.length ? ", при сбое — " + names.join(", ") : "");
        if (autoBtn.textContent !== t) autoBtn.textContent = t;
      }
      // основной мозг уже есть в «Авто» — отдельную кнопку того же ИИ оставляем как «Только …»
    } else setCls(claudeBtn, "ddHide", false);
    seg.querySelectorAll("[data-backup]").forEach((x) => {
      const t = "Только " + (x.dataset.short || x.textContent.replace(/^Только /, ""));
      if (!x.dataset.short) x.dataset.short = x.textContent;
      if (x.textContent !== t) x.textContent = t;
    });
  }

  function buildHeader() {
    const head = document.querySelector("header");
    const ai = $("aiSel"), ag = $("agSel");
    if (!head || !ai || !ag || $("hbar")) return !!$("hbar");
    const bar = document.createElement("div");
    bar.id = "hbar";
    const sub = head.querySelector(".subtitle");
    (sub || head.firstChild).after(bar);
    const phone = $("phoneBtn");
    bar.append(ai, ag);
    // «Мозг»
    dropdown(ai, "Мозг:", [["Кто отвечает в разговоре", ai.querySelector(".seg")]], () => {
      brainFix();
      const b = dash() && dash().brain;
      const seg = ai.querySelector(".seg");
      let text = onText(seg).replace(/^Только /, "").replace(/^Авто: ([^,]+).*/, "$1") || "…";
      let warn = false, title = "Какой ИИ отвечает в разговоре";
      if (b && b.pref === "auto" && b.active === "backup" && b.backup) { text = b.backup + " (резерв)"; warn = true; title = "Основной ИИ не отвечает — сейчас отвечает резервный"; }
      return { text, warn, title };
    });
    // «Агент»
    dropdown(ag, "Агент:", [["Кто выполняет задачи на компьютере", $("agEng")], ["Модель Claude", $("agMod")]], () => {
      const eng = onText($("agEng")) || "…";
      const mod = $("agMod");
      const m = mod && !mod.hidden ? onText(mod) : "";
      const a = dash() && dash().agent;
      return { text: eng + (m && m !== "Авто" ? " · " + m : ""), warn: !!(a && a.engine === "claude"),
               title: a && a.engine === "claude" ? "Claude по API — платно за каждую задачу" : "Кто выполняет задачи на компьютере" };
    });
    if (phone) bar.append(phone);
    // балансы — как раньше: строкой под переключателями
    const moveBal = () => {
      const bal = $("balBox");
      if (!bal) return false;
      if (window.JBAL) { window.JBAL.place(); return true; }
      if (bal.previousElementSibling !== bar) bar.after(bal);
      return true;
    };
    let tries = 0;
    const t = setInterval(() => { if (moveBal() || ++tries > 40) clearInterval(t); }, 250);
    setTimeout(() => window.dispatchEvent(new Event("resize")), 50);
    return true;
  }

  // ------------------------------------------------------------ понятные ошибки
  const RULES = [
    [/WinError 10013|WinError 10061|WinError 10060|WinError 10054|ConnectionError|Max retries|Failed to establish|RemoteDisconnected|Connection aborted|Connection refused|Connection reset|connect timeout|timed out|Timeout|getaddrinfo|Name or service|EOF occurred|UNEXPECTED_EOF|SSLError|ssl\b/i, "нет связи — проверю ещё раз"],
    [/\b401\b|\b403\b|Unauthorized|Forbidden|invalid.*(key|token)|неверн\S* (логин|пароль|ключ)/i, "не пускает — проверьте логин или ключ"],
    [/\b5\d\d\b.*(Server|error)|Internal Server Error|Bad Gateway|Service Unavailable/i, "сервер ответил ошибкой — повторю позже"],
    [/Traceback|Exception|Error\b|\[Errno|\bNone\b|object has no attribute|KeyError|ValueError|TypeError/, "ошибка — подробности при наведении"]
  ];
  function human(t) {
    for (const [re, msg] of RULES) if (re.test(t)) return msg;
    return "";
  }
  function humanize(root) {
    if (!root) return;
    root.querySelectorAll(".s, .sumNote, .tx, .err").forEach((e) => {
      if (e.children.length) return;
      const raw = e.textContent || "";
      if (!raw || e.dataset.hum === raw) return;
      const pre = (raw.match(/^(1С|VPN|Synology|NAS):\s*/) || [""])[0];
      const h = human(raw.slice(pre.length));
      if (!h) return;
      const nice = pre + h;
      e.dataset.hum = nice;
      e.title = raw;
      e.classList.add("humErr");
      e.textContent = nice;
    });
  }
  function watchErrors() {
    ["rightp", "vpnBox", "nasBox", "today"].forEach((id) => {
      const r = $(id);
      if (!r) return;
      humanize(r);
      new MutationObserver(() => humanize(r)).observe(r, { childList: true, subtree: true, characterData: true });
    });
  }

  // ------------------------------------------------------------ название чата в шапке разговора
  let projNames = {}, projAt = 0, lastTitle = "";
  async function chatTitle() {
    const head = $("chatHead");
    if (!head || document.hidden) return;
    let t = $("chatTitle");
    if (!t) {
      const lbl = head.querySelector("span");
      t = document.createElement("span");
      t.id = "chatTitle";
      if (lbl && !lbl.id) lbl.replaceWith(t); else head.insertBefore(t, head.firstChild);
    }
    try {
      if (Date.now() - projAt > 30000) {
        projAt = Date.now();
        const p = await (await fetch("/api/projects")).json();
        projNames = {};
        (p.items || []).forEach((x) => { projNames[x.id] = x.name; });
        projNames.__cur = p.current || "";
      }
      const c = await (await fetch("/api/conversation/current?id=" + encodeURIComponent(window.jarvisViewId ? window.jarvisViewId() : ""))).json();
      const title = c.previous ? "Новый разговор" : (c.title || "Новый разговор");
      const pj = projNames["project" in c ? c.project : projNames.__cur] || "";
      const sig = title + "|" + pj;
      if (sig === lastTitle) return;
      lastTitle = sig;
      t.textContent = title;
      if (pj) { const s = document.createElement("span"); s.className = "pj"; s.textContent = " · " + pj; t.append(s); }
      t.title = title + (pj ? " — проект «" + pj + "»" : "");
    } catch (_) { }
  }

  // ------------------------------------------------------------ пустые панели и музыка
  // пусто — когда внутри нет ничего, кроме подсказки «Нет…» (класс empty2)
  function isEmptyEl(id) {
    const e = $(id);
    if (!e) return true;
    return !Array.prototype.some.call(e.children, (c) => !/empty/.test(c.className || "")) && !(e.children.length === 0 && e.textContent.trim());
  }
  function emptiness() {
    const yg = $("ygSect"), tg = $("tgSect");
    // 20.12.2026: на месте «Сегодня» — «Работа агента» (agentwork_v1.js); пустая, только если агент ни разу не работал
    const agentHas = !!(window.JAGENT && window.JAGENT.has());
    const today = !agentHas && isEmptyEl("remList");
    const notes = isEmptyEl("noteList");
    const cal = !($("calList") && $("calList").querySelector(".calrow"));
    const playing = (typeof MQ !== "undefined" && MQ.on) || ((($("plTitle") || {}).textContent || "Не играет") !== "Не играет");
    return { today, notes, cal, music: !playing };
  }
  const NOTE = { today: "Агент свободен · здесь будут этапы его работы", notes: "", cal: "Событий нет" };
  let lastEmpty = "";
  function applyEmpty() {
    if (document.body.classList.contains("jl-edit")) return;
    const e = emptiness();
    const ids = { today: "today", notes: "notesBox", cal: "calBox" };
    Object.keys(ids).forEach((k) => {
      const p = $(ids[k]);
      if (!p) return;
      p.classList.toggle("jEmpty", !!e[k] && k !== "notes");
      if (k === "notes") p.classList.toggle("jNotesEmpty", !!e[k]);
      if (NOTE[k] && !p.querySelector(".jEmptyNote")) {
        const n = document.createElement("div"); n.className = "jEmptyNote"; n.textContent = NOTE[k];
        const anchor = p.querySelector(k === "cal" ? "#calTabs" : "h3"); (anchor || p.firstChild).after(n);
      }
      if (k === "cal") {
        const n = p.querySelector(".jEmptyNote"), em = p.querySelector("#calList .empty2");
        const t = em ? em.textContent : NOTE.cal;
        if (n && n.textContent !== t) n.textContent = t;
      }
    });
    const pl = $("player");
    if (pl) pl.classList.toggle("idle", !!e.music);
    window.JLAY_EMPTY = e;
    const sig = JSON.stringify(e);
    if (sig !== lastEmpty) {
      lastEmpty = sig;
      if (window.JLAY && typeof window.JLAY.apply === "function") { try { window.JLAY.apply(); } catch (_) { } }
    }
  }

  // ------------------------------------------------------------ кнопка шторок на небольшом окне
  function drawerBtn() {
    const head = $("chatHead");
    if (!head || $("jDrawerBtn")) return;
    const b = document.createElement("button");
    b.type = "button"; b.id = "jDrawerBtn"; b.textContent = "☰ Чаты и панели";
    b.title = "Показать чаты, «Сегодня», заметки и музыку поверх разговора";
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (window.JLAY && window.JLAY.drawer) window.JLAY.drawer();
    });
    head.insertBefore(b, head.firstChild);
  }

  function boot() {
    let n = 0;
    const t = setInterval(() => { if (buildHeader() || ++n > 40) clearInterval(t); }, 250);
    watchErrors();
    drawerBtn();
    chatTitle();
    setInterval(chatTitle, 5000);
    window.addEventListener("focus", () => { lastTitle = ""; chatTitle(); });
    setInterval(applyEmpty, 1500);
    setTimeout(applyEmpty, 300);
    setInterval(brainFix, 3000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
