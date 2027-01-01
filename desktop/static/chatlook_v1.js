// Вёрстка чата «как в Claude» (11.12.2026).
// Метрики по чату Claude: текст 16 px, межстрочный 1.45 (пользователь 11.12: 1.65 было слишком редко), абзацы через 8 px, сообщения через 12–16 px,
// колонка до 768 px. Время и кнопки (копировать, прослушать) — в строке под сообщением, видны при наведении;
// у последнего ответа строка видна всегда. Цвета — окна Джарвиса (переменные из :root в index.html).
// Работает и для текущего чата (.msg), и для открытого из списка (.bubbleHist .m).
(function () {
  "use strict";
  const COPY = '<svg class="jsvg" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/>' +
    '<path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg>';
  const DONE = '<svg class="jsvg" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6L9 17l-5-5"/></svg>';

  const css = `
  #feedScroll{padding:20px 0 8px}
  #feedList{max-width:940px;padding:0 24px;gap:0}   /* пользователь 11.12: шире, чем 768 у Claude */
  #feedList .bubbleHist{max-width:none;padding:0;gap:0}
  #feedList .histHead{max-width:none;padding:0}

  /* общее: шрифт и интервалы как в Claude */
  #feedList .msg, #feedList .bubbleHist .m{font-size:16px;line-height:1.45;letter-spacing:0;white-space:normal;
    position:relative;max-width:100%;padding:0;border:none;border-radius:0}
  #feedList .msg.user, #feedList .bubbleHist .m.u{align-self:flex-end;max-width:85%;margin-top:14px;background:none;display:flex;flex-direction:column;align-items:flex-end}
  #feedList .msg.user > .ut, #feedList .bubbleHist .m.u > .ut{white-space:pre-wrap;word-wrap:break-word;line-height:1.4;
    padding:10px 16px;border-radius:16px;background:rgba(70,200,255,.11);color:var(--text-hi)}
  #feedList .msg.assistant, #feedList .bubbleHist .m.a{align-self:stretch;margin-top:12px;padding:0 2px;color:var(--text-hi);border-left:none}
  #feedList .msg.user + .msg.assistant, #feedList .m.u + .m.a{margin-top:2px}
  /* 18.12: ссылки в ленте и в открытых чатах — яркие на тёмном фоне (раньше в истории были синими по умолчанию) */
  #feedList a, #feedList a:visited{color:#7fd8ff;text-decoration:underline;text-decoration-color:rgba(127,216,255,.45);text-underline-offset:3px;overflow-wrap:anywhere}
  #feedList a:hover{color:#fff;text-decoration-color:#fff}
  #feedList > :first-child, #feedList .bubbleHist > :first-child{margin-top:0}

  /* markdown внутри ответа */
  #feedList .md > :first-child{margin-top:0} #feedList .md > :last-child{margin-bottom:0}
  #feedList .md p{margin:0 0 8px}
  #feedList .md ul, #feedList .md ol{margin:0 0 8px;padding-left:26px}
  #feedList .md li{margin:0 0 3px} #feedList .md li > p{margin:0}
  #feedList .md li > ul, #feedList .md li > ol{margin:3px 0 0}
  #feedList .md h1, #feedList .md h2, #feedList .md h3, #feedList .md h4{margin:16px 0 6px;line-height:1.3;font-weight:600;color:var(--accent)}
  #feedList .md h1{font-size:1.3em} #feedList .md h2{font-size:1.18em} #feedList .md h3, #feedList .md h4{font-size:1.05em}
  #feedList .md table{margin:0 0 12px;font-size:.92em}
  #feedList .md blockquote{margin:0 0 12px}
  #feedList .md hr{margin:16px 0}
  #feedList .md .cc{margin:0 0 12px}
  #feedList .md code{font-size:.88em}

  /* строка под сообщением: время и кнопки, видна при наведении */
  #feedList .mbar{display:flex;align-items:center;gap:2px;height:30px;margin-top:2px;opacity:0;transition:opacity .15s;
    color:var(--dim);font-size:12px;line-height:1;white-space:nowrap}
  #feedList .msg.user .mbar, #feedList .m.u .mbar{flex-direction:row-reverse;height:24px}
  #feedList .msg:hover .mbar, #feedList .m:hover .mbar, #feedList .mbar:focus-within,
  #feedList .msg.assistant.last .mbar, #feedList .m.a.last .mbar{opacity:1}
  #feedList .msg.assistant.last .mbar .tm, #feedList .m.a.last .mbar .tm{opacity:0;transition:opacity .15s}
  #feedList .msg.assistant.last:hover .mbar .tm, #feedList .m.a.last:hover .mbar .tm{opacity:1}
  #feedList .mbar button{width:30px;height:30px;display:inline-flex;align-items:center;justify-content:center;padding:0;margin:0;
    background:none;border:none;border-radius:var(--r-s);color:var(--dim);cursor:pointer;float:none;position:static}
  #feedList .mbar button:hover{background:var(--fill-2);color:var(--text-hi)}
  #feedList .mbar button.ok{color:var(--ok)}
  #feedList .mbar .tm{padding:0 8px;color:var(--dim);letter-spacing:.02em}
  #feedList .msg > .tt, #feedList .m > .tt, #feedList .msg > .copy{display:none}
  #feedList .msg.pending{margin-top:12px;font-size:15px}
  /* список проектов и чатов слева — как боковая панель Claude: одна строка на чат, без рамок,
     подложка при наведении, кнопки (переименовать, удалить) только при наведении */
  body #jSide .sideTop{padding:10px 8px 6px;gap:6px}
  body #jSide .sideTop .btn{height:34px;font-size:13.5px;letter-spacing:0;text-transform:none;border-radius:8px;border-color:var(--line-2)}
  body #jSide .projHead, body #jSide .chatHead{font-size:12px;letter-spacing:.02em;text-transform:none;color:var(--dim);padding:12px 14px 4px}
  body #jSide .projHead .cnt{font-size:12px;letter-spacing:0}
  body #jSide .projList, body #jSide #jChatList{padding:0 8px 10px}
  body #jSide .grp{font-size:12px;letter-spacing:.02em;text-transform:none;color:var(--faint);padding:14px 10px 4px;font-weight:600}
  body #jSide .crow, body #jSide .pchats .crow, body #jSide .prow{align-items:center;gap:8px;min-height:34px;padding:6px 8px 6px 10px;
    border:none;border-radius:8px;margin:1px 0}
  body #jSide .crow:hover, body #jSide .prow:hover{background:var(--fill);border:none}
  body #jSide .crow.on, body #jSide .prow.on{background:var(--fill-2);border:none}
  body #jSide .crow.on .t{color:var(--text-hi)}
  body #jSide .crow.upd{border:none}
  body #jSide .crow .t, body #jSide .prow .nm{font-size:14px;line-height:1.4;color:var(--text-2)}
  body #jSide .prow{font-size:14px}
  body #jSide .crow .m, body #jSide .crow .src{display:none}
  body #jSide .crow .updDot{font-size:8px;line-height:1;margin:0}
  body #jSide .crow .del, body #jSide .prow .ic2{width:24px;height:24px;display:none;align-items:center;justify-content:center;
    border-radius:6px;padding:0;font-size:13px;opacity:1;flex:none}
  body #jSide .crow:hover .del, body #jSide .prow:hover .ic2{display:inline-flex}
  body #jSide .crow .del:hover, body #jSide .prow .ic2:hover{background:var(--fill-2)}
  body #jSide .pchats{margin:0 0 6px 16px;padding-left:4px}
  /* поле ввода (11.12): ширина как у колонки чата, одна строка с кнопками по бокам;
     при длинном тексте растёт вверх (высоту считает growCmd в index.html), кнопки остаются внизу */
  body #bar{max-width:940px;padding:0 24px}
  body #bar .box{grid-template-columns:auto auto 1fr auto auto auto auto auto;grid-template-areas:"att live ta mute meet mic listen send";
    align-items:end;gap:0 4px;padding:6px 6px 6px 12px;border-radius:22px}
  body #bar .box #attBtn{margin-left:0}
  body #bar .box textarea#cmd{padding:8px 4px!important;height:auto;align-self:end;font-size:16px!important;line-height:1.4!important}
  body #bar textarea#cmd::placeholder{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  /* длинный текст: поле на всю ширину сверху, кнопки рядом ниже (как в Claude) */
  body #bar .box.multi{grid-template-areas:"ta ta ta ta ta ta ta ta" "att live . mute meet mic listen send";padding:10px 6px 6px 14px;border-radius:18px}
  body #bar .box.multi textarea#cmd{padding:2px 6px 6px 0!important}
  `;
  const st = document.createElement("style");
  st.id = "chatLookCss";
  st.textContent = css;
  // в конец <body>, чтобы стоять после всех прочих стилей
  (document.body || document.documentElement).appendChild(st);

  function copyBtn(getText) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "cp"; b.title = "Копировать"; b.innerHTML = COPY;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      const t = getText();
      const done = () => { b.innerHTML = DONE; b.classList.add("ok"); setTimeout(() => { b.innerHTML = COPY; b.classList.remove("ok"); }, 1500); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done).catch(() => fallback(t) && done());
      else if (fallback(t)) done();
    });
    return b;
  }
  function fallback(t) {
    try {
      const ta = document.createElement("textarea"); ta.value = t; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select(); const ok = document.execCommand("copy"); ta.remove(); return ok;
    } catch (_) { return false; }
  }

  function decorate(m) {
    if (!m || m.nodeType !== 1 || m.id === "pendingMsg" || m.classList.contains("pending")) return;
    const isMsg = m.classList.contains("msg"), isHist = m.classList.contains("m") && m.parentNode && m.parentNode.classList && m.parentNode.classList.contains("bubbleHist");
    if (!isMsg && !isHist) return;
    const user = m.classList.contains("user") || m.classList.contains("u");
    let bar = m.querySelector(":scope > .mbar");
    if (!bar) {
      const tt = m.querySelector(":scope > .tt");
      const time = tt ? tt.textContent : "";
      if (tt) tt.remove();
      const old = m.querySelector(":scope > .copy"); if (old) old.remove();
      if (user) {
        // текст пользователя — в отдельный «пузырь», строка с временем и кнопками — под ним
        const ut = document.createElement("div"); ut.className = "ut";
        while (m.firstChild) ut.appendChild(m.firstChild);
        m.appendChild(ut);
      }
      bar = document.createElement("div"); bar.className = "mbar";
      const getText = () => {
        if (m.__raw) return m.__raw;
        const body = m.querySelector(user ? ":scope > .ut" : ":scope > .md");
        return body ? body.innerText.trim() : "";
      };
      bar.appendChild(copyBtn(getText));
      const tm = document.createElement("span"); tm.className = "tm"; tm.textContent = time; bar.appendChild(tm);
      m.appendChild(bar);
    }
    // кнопка «прослушать» (её ставит другой скрипт) — тоже в строку под ответом
    const say = m.querySelector(":scope > .say, :scope > .ut > .say");
    if (say) bar.insertBefore(say, bar.querySelector(".tm"));
  }

  function markLast(list) {
    if (!list) return;
    list.querySelectorAll(".last").forEach((e) => e.classList.remove("last"));
    const all = list.querySelectorAll(".msg.assistant:not(.pending), .bubbleHist .m.a");
    if (all.length) all[all.length - 1].classList.add("last");
  }

  let queued = false;
  function sweep() {
    queued = false;
    const list = document.getElementById("feedList");
    if (!list) return;
    list.querySelectorAll(".msg, .bubbleHist > .m").forEach(decorate);
    markLast(list);
  }
  function boot() {
    const list = document.getElementById("feedList");
    if (!list) return setTimeout(boot, 300);
    sweep();
    new MutationObserver(() => { if (!queued) { queued = true; setTimeout(sweep, 0); } })
      .observe(list, { childList: true, subtree: true });
  }
  // поле ввода: одна строка с кнопками; если текст не помещается в строку — переходит в режим «multi»
  function fitCmd() {
    const t = document.getElementById("cmd");
    const box = t && t.closest(".box");
    if (!t || !box) return;
    const grow = typeof window.growCmd === "function" ? window.growCmd : null;
    const cs = getComputedStyle(t);
    const line = parseFloat(cs.lineHeight) || 22;
    const single = () => {
      box.classList.remove("multi");
      t.style.height = "0px";
      const pad = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
      return t.scrollHeight - pad <= line * 1.4 && t.value.indexOf("\n") < 0;
    };
    if (!t.value || single()) box.classList.remove("multi"); else box.classList.add("multi");
    if (grow) grow(); else t.style.height = "";
  }
  function bindCmd() {
    const t = document.getElementById("cmd");
    if (!t) return setTimeout(bindCmd, 300);
    t.addEventListener("input", fitCmd);
    // после отправки поле очищают программно — следим за этим
    const form = document.getElementById("bar");
    if (form) form.addEventListener("submit", () => setTimeout(fitCmd, 0));
    setInterval(() => { const b = t.closest(".box"); if (b && b.classList.contains("multi") && !t.value) fitCmd(); }, 700);
    fitCmd();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bindCmd); else bindCmd();
  window.JChatLook = { sweep: sweep, fitCmd: fitCmd };
  // 18.12: ссылки в ленте чата (23.12 — и во всём окне: балансы, треды, Телеграм) открываем во встроенном браузере Джарвиса, а не во внешнем окне.
  // Ctrl/Shift+клик и клик колёсиком — как раньше, во внешнем браузере.
  document.addEventListener("click", (e) => {
    if (e.button !== 0 || e.ctrlKey || e.shiftKey || e.metaKey || e.altKey) return;
    const a = e.target && e.target.closest ? e.target.closest('#feedList a[href], a[href][target="_blank"]') : null;
    if (!a || !/^https?:/i.test(a.href) || a.closest("#brBox")) return;
    if (!a.closest("#feedList") && a.host === location.host) return;      // свои файлы (Телеграм и др.) — как раньше
    if (!window.JBR || typeof window.JBR.open !== "function") return;
    e.preventDefault();
    window.JBR.open(a.href);
  }, true);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
