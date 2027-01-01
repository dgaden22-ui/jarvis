// Живой разговор (Gemini Live), 05.12.2026.
// Кнопка 🎙 в строке ввода: разговор голосом «как в ChatGPT» — Gemini слышит интонацию, отвечает живым голосом,
// его можно перебить. Звук идёт: окно → Джарвис (/ws/live) → сервер-посредник → Gemini; ключ Gemini — на сервере.
// Когда нужно что-то сделать (1С, календарь, музыка…), Gemini передаёт поручение Джарвису и пересказывает ответ.
// Обычное распознавание («Джарвис, …») на время разговора выключается. Выход — та же кнопка, Esc или «пока».
// 27.12.2026: включается и нажатием на шар (orbTap в index.html); о начале и конце сообщает событием «jlive».
// 18.12.2026: включается и голосом — «Джарвис, давай поговорим»; после минуты тишины выключается сам.
(function () {
  "use strict";
  if (window.__jvLive) return;
  window.__jvLive = true;

  const L = { on: false, ws: null, mic: null, inCtx: null, outCtx: null, proc: null, src: null,
    nextAt: 0, sources: [], him: "", you: "", timer: null, wasMicOff: false, lastAct: 0, busy: false, ready: false, err: "", run: 0 };
  const IDLE_MS = 60000;                                          // минута тишины — разговор выключается сам

  const css = document.createElement("style");
  css.textContent = `
    #liveBtn.on{color:#22d3ee;text-shadow:0 0 8px #22d3ee}
    #liveBadge{position:fixed;left:50%;top:14px;transform:translateX(-50%);z-index:50;background:rgba(10,30,45,.85);
      border:1px solid rgba(34,211,238,.45);color:#cfefff;border-radius:16px;padding:6px 14px;font-size:13px;display:none}
    #liveBadge.on{display:block}
    #liveBadge b{color:#22d3ee}`;
  document.head.append(css);
  const badge = document.createElement("div");
  badge.id = "liveBadge";
  badge.innerHTML = "<b>●</b> Живой разговор · Gemini — говорите. Выход: та же кнопка, Esc или минута тишины";
  document.body.append(badge);

  const mic = document.getElementById("micBtn");
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "ic2"; btn.id = "liveBtn"; btn.textContent = "🗣";
  if (window.JIC) JIC.set(btn, "live", 18);
  btn.title = "Живой разговор (Gemini Live): говорите свободно, можно перебивать";
  btn.addEventListener("click", () => (L.on ? stop("") : start()));
  const att = document.getElementById("attBtn");          // рядом со скрепкой, в том же ряду кнопок
  if (att && att.parentNode) att.parentNode.insertBefore(btn, att.nextSibling);
  else if (mic && mic.parentNode) mic.parentNode.insertBefore(btn, mic.nextSibling);
  document.addEventListener("keydown", (e) => { if (e.code === "Escape" && L.on) stop(""); });

  function say(text) { if (typeof notice === "function") notice(text); }
  function mode(m) { if (typeof setMode === "function") setMode(m); }

  function tell() { document.dispatchEvent(new CustomEvent("jlive", { detail: { on: L.on } })); }

  async function start() {
    if (L.on) return;
    const run = ++L.run;
    if (typeof S !== "undefined" && S.stopSpeaking) { try { S.stopSpeaking(); } catch (_) {} }
    L.on = true; L.busy = false; L.ready = false; L.err = ""; say(""); L.lastAct = Date.now(); btn.classList.add("on"); badge.classList.add("on");
    if (typeof pauseRec === "function") pauseRec();
    if (typeof S !== "undefined") { S.liveOn = true; S.awaiting = false; }
    mode("thinking");
    if (typeof showYou === "function") showYou("");
    if (typeof showHim === "function") showHim("Подключаюсь к живому разговору…");
    tell();
    let mic;
    try {
      mic = await navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    } catch (e) { if (L.on && run === L.run) stop("Нет доступа к микрофону."); return; }
    if (!L.on || run !== L.run) { mic.getTracks().forEach((t) => t.stop()); return; }   // пока ждали микрофон, разговор выключили
    L.mic = mic;
    L.outCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 });
    L.inCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
    try { L.outCtx.resume(); L.inCtx.resume(); } catch (_) {}   // включение голосом — без щелчка мышью
    L.ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/live");
    L.ws.binaryType = "arraybuffer";
    L.ws.onmessage = onMsg;
    L.ws.onclose = () => { if (L.on && run === L.run) stop(L.err || "Живой разговор завершён."); };
    L.ws.onerror = () => {};
  }

  function startMic() {
    L.src = L.inCtx.createMediaStreamSource(L.mic);
    L.proc = L.inCtx.createScriptProcessor(2048, 1, 1);           // ~128 мс при 16 кГц
    L.proc.onaudioprocess = (e) => {
      if (!L.ws || L.ws.readyState !== 1) return;
      const f = e.inputBuffer.getChannelData(0), out = new Int16Array(f.length);
      for (let i = 0; i < f.length; i++) { const v = Math.max(-1, Math.min(1, f[i])); out[i] = v < 0 ? v * 0x8000 : v * 0x7fff; }
      L.ws.send(out.buffer);
    };
    L.src.connect(L.proc);
    const mute = L.inCtx.createGain(); mute.gain.value = 0;      // ScriptProcessor работает, только если подключён к выходу
    L.proc.connect(mute); mute.connect(L.inCtx.destination);
  }

  function play(buf) {
    const pcm = new Int16Array(buf), f = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 0x8000;
    const b = L.outCtx.createBuffer(1, f.length, 24000);
    b.copyToChannel(f, 0);
    const s = L.outCtx.createBufferSource();
    s.buffer = b; s.connect(L.outCtx.destination);
    const now = L.outCtx.currentTime;
    if (L.nextAt < now + 0.03) L.nextAt = now + 0.06;              // небольшой запас — без щелчков
    s.start(L.nextAt);
    L.nextAt += b.duration;
    L.sources.push(s);
    s.onended = () => { L.sources = L.sources.filter((x) => x !== s); };
  }

  function hush() {                                               // вас перебили — замолчать сразу
    for (const s of L.sources) { try { s.stop(); } catch (_) {} }
    L.sources = []; L.nextAt = 0;
  }

  function onMsg(ev) {
    if (typeof ev.data !== "string") { play(ev.data); return; }
    let m; try { m = JSON.parse(ev.data); } catch (_) { return; }
    if (m.type !== "error") L.lastAct = Date.now();
    if (m.type === "ready") {
      L.ready = true;
      startMic();
      mode("listening");
      if (typeof showHim === "function") showHim("Слушаю, сэр.");
      L.timer = setInterval(tick, 150);
    } else if (m.type === "you") {
      if (L.him) { flush(); }
      L.you += m.text;
      if (typeof showYou === "function") showYou(L.you.trim(), true);
    } else if (m.type === "him") {
      L.him += m.text;
      if (typeof showHim === "function") showHim(L.him.trim());
    } else if (m.type === "interrupted") {
      hush();
    } else if (m.type === "turn") {
      flush();
    } else if (m.type === "tool") {
      L.busy = true;
      if (typeof setPending === "function") setPending("Джарвис: " + (m.command || "работаю…"));
    } else if (m.type === "tool_done") {
      L.busy = false;
      if (typeof setPending === "function") setPending("");
      if (m.screen && typeof addFeed === "function") addFeed("assistant", m.screen);
      if (typeof pollEventsNow === "function") pollEventsNow();     // музыка, вкладки — сразу
      if (/^\s*(пока|до свидания|отбой|заверши разговор)/i.test(L.you)) setTimeout(() => stop(""), 2500);
    } else if (m.type === "error") {
      L.err = /timed out/.test(m.text || "") ? "Живой разговор не начался: сервер в Германии не ответил. Попробуйте ещё раз через минуту." : m.text || "Ошибка живого разговора";             // причину покажет и stop(), когда связь закроется
      say(L.err);
      setTimeout(() => say(""), 8000);
    } else if (m.type === "bye") {
      if (L.on) stop(L.err);
    }
  }

  function flush() {                                              // реплики — в ленту чата
    const you = L.you.trim(), him = L.him.trim();
    L.you = ""; L.him = "";
    // в ленту чата реплики попадут с компьютера (Джарвис сохраняет их в чат и просит окно обновить ленту)
    if (/^(пока|до свидания|отбой|спасибо,? (это )?вс[её])\b/i.test(you)) setTimeout(() => stop(""), 3000);
  }

  function tick() {                                               // шар: говорит / слушает
    if (!L.on || !L.outCtx) return;
    const speaking = L.outCtx.currentTime < L.nextAt - 0.02;
    mode(speaking ? "speaking" : "listening");
    if (speaking || L.busy) { L.lastAct = Date.now(); return; }
    if (L.lastAct && Date.now() - L.lastAct > IDLE_MS) stop("Живой разговор выключен: минуту было тихо.");
  }

  function stop(why) {
    if (!L.on) return;
    L.on = false; L.ready = false; btn.classList.remove("on"); badge.classList.remove("on");
    clearInterval(L.timer);
    try { if (L.ws && L.ws.readyState <= 1) { L.ws.send(JSON.stringify({ type: "stop" })); L.ws.close(); } } catch (_) {}
    hush();
    try { L.proc && L.proc.disconnect(); L.src && L.src.disconnect(); } catch (_) {}
    try { L.mic && L.mic.getTracks().forEach((t) => t.stop()); } catch (_) {}
    try { L.inCtx && L.inCtx.close(); L.outCtx && L.outCtx.close(); } catch (_) {}
    Object.assign(L, { ws: null, mic: null, inCtx: null, outCtx: null, proc: null, src: null });
    flush();
    if (typeof S !== "undefined") S.liveOn = false;
    if (typeof setPending === "function") setPending("");
    mode("idle");
    if (why) { say(why); setTimeout(() => { if (!L.on) say(""); }, L.err ? 12000 : 6000); }
    if (typeof resumeRec === "function") resumeRec();
    if (typeof loadFeed === "function") setTimeout(loadFeed, 1500);  // реплики разговора сохранены в чате
    tell();
  }
  // «Джарвис, давай поговорим» — фраза-команда для включения живого разговора (проверяется в send() окна)
  const ASK_RE = /^[\s,.!]*(?:джарвис[\s,.!]*)?(?:ну\s+)?(?:давай(?:те)?\s+(?:просто\s+)?(?:поговорим|поболтаем|побеседуем)|включи\s+живой\s+разговор|живой\s+разговор)[\s,.!?]*(?:с\s+тобой|немного)?[\s,.!?]*$/i;
  function wants(text) { return ASK_RE.test(String(text || "").replace(/ё/gi, "е")); }
  window.jarvisLive = { start, stop, wants, get on() { return L.on; }, get ready() { return L.ready; }, get busy() { return L.busy; } };
})();
