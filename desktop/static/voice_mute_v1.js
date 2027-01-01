// Ответы без голоса (25.11.2026).
// • Кнопка 🔊/🔇 в строке ввода: 🔇 — ответы на НАПИСАННЫЕ сообщения Джарвис не озвучивает (только текст в чате).
//   На вопросы голосом («Джарвис, …») он отвечает голосом всегда. Выбор запоминается.
//   Пока Джарвис говорит, нажатие на кнопку сразу его останавливает.
// • У каждого ответа в чате — кнопка 🔊: прослушать именно этот ответ (или остановить, если он уже звучит).
// Сервер при 🔇 голос не готовит вовсе (поле mute в /api/chat) — не тратит время Silero.
(function () {
  "use strict";
  if (window.__jvMute) return;
  window.__jvMute = true;
  const KEY = "jarvis.muteTyped";
  let muted = false;
  try { muted = localStorage.getItem(KEY) === "1"; } catch (e) {}
  let lastTyped = false;

  // 1) запрос /api/chat: запоминаем, написано ли сообщение, и просим сервер не готовить голос
  const origFetch = window.fetch.bind(window);
  window.fetch = function (url, opts) {
    try {
      if (typeof url === "string" && url.startsWith("/api/chat") && opts && typeof opts.body === "string") {
        const b = JSON.parse(opts.body);
        lastTyped = !!b.typed;
        if (muted && b.typed) { b.mute = true; opts = Object.assign({}, opts, {body: JSON.stringify(b)}); }
      }
    } catch (e) {}
    return origFetch(url, opts);
  };

  // 2) озвучка: при 🔇 и написанном сообщении — молча (текст показываем сразу, дальше не слушаем)
  const origSpeak = window.speak;
  if (typeof origSpeak !== "function") return;
  let replaying = false;
  window.speak = async function (text, lang, last, fresh, ready) {
    if (muted && lastTyped && !replaying) {
      if (typeof S !== "undefined") {
        if (S.onVoiceStart) { const f = S.onVoiceStart; S.onVoiceStart = null; try { f(); } catch (e) {} }
        S.interrupted = true;            // send() не будет снова включать прослушивание
      }
      return;
    }
    return origSpeak.apply(this, arguments);
  };

  function speaking() { return typeof S !== "undefined" && S.mode === "speaking" && S.stopSpeaking; }
  function stopNow() { if (speaking()) { try { S.stopSpeaking(); } catch (e) {} } }

  // 3) кнопка в строке ввода
  const css = document.createElement("style");
  css.textContent = `
    #muteBtn.on{color:#f59e0b}
    .msg.assistant .say{float:right;background:none;border:none;color:#7fa3b6;cursor:pointer;font-size:12px;padding:0 0 0 8px;opacity:.55}
    .msg.assistant:hover .say,.msg.assistant .say.playing{opacity:1}
    .msg.assistant .say:hover,.msg.assistant .say.playing{color:var(--accent,#22d3ee)}
    .msg.assistant.pending .say{display:none}`;
  document.head.append(css);

  const mic = document.getElementById("micBtn");
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "ic2"; btn.id = "muteBtn";
  function paint() {
    if (window.JIC) JIC.set(btn, muted ? "vol-off" : "vol-high", 18); else btn.textContent = muted ? "🔇" : "🔊";
    btn.classList.toggle("on", muted);
    btn.title = muted ? "Ответы на написанное — без голоса. Нажмите, чтобы снова отвечать голосом"
                      : "Ответы голосом. Нажмите, чтобы на написанные сообщения Джарвис отвечал молча";
  }
  btn.addEventListener("click", () => {
    if (speaking()) { stopNow(); return; }       // говорит — сначала просто замолчать
    muted = !muted;
    try { localStorage.setItem(KEY, muted ? "1" : "0"); } catch (e) {}
    paint();
  });
  paint();
  if (mic && mic.parentNode) mic.parentNode.insertBefore(btn, mic);

  // 4) 🔊 у каждого ответа в чате
  const list = document.getElementById("feedList");
  function textOf(m) {
    const d = m.querySelector(".md");
    return d ? d.innerText.trim() : "";
  }
  function decorate(m) {
    if (!m.classList || !m.classList.contains("assistant") || m.classList.contains("pending") || m.querySelector(".say")) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "say"; b.textContent = "🔊"; if (window.JIC) JIC.set(b, "vol-low", 13); b.title = "Прослушать этот ответ";
    b.addEventListener("click", async () => {
      if (b.classList.contains("playing")) { stopNow(); return; }
      stopNow();
      let t = textOf(m);
      if (!t) return;
      if (t.length > 1500) t = t.slice(0, 1500);
      document.querySelectorAll(".msg .say.playing").forEach(x => x.classList.remove("playing"));
      b.classList.add("playing"); b.textContent = "⏹"; if (window.JIC) JIC.set(b, "stop", 12); b.title = "Остановить";
      replaying = true;
      try {
        await origSpeak(t, "ru", true, true);
      } catch (e) {} finally {
        replaying = false;
        b.classList.remove("playing"); b.textContent = "🔊"; if (window.JIC) JIC.set(b, "vol-low", 13); b.title = "Прослушать этот ответ";
      }
    });
    m.insertBefore(b, m.firstChild);
  }
  if (list) {
    list.querySelectorAll(".msg.assistant").forEach(decorate);
    new MutationObserver(ms => ms.forEach(r => r.addedNodes.forEach(n => { if (n.nodeType === 1) decorate(n); })))
      .observe(list, {childList: true});
  }
})();
