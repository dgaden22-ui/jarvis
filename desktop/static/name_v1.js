// Имя по звуку (28.12.2026): Google иногда пишет вместо «Джарвис» «жерлицы» или «сервис». Свой распознаватель слушает звук
// начала каждой реплики и помнит, что прозвучало имя. Срабатывает, только если:
//   а) первое слово у Google похоже на «Джарвис» по согласным — wake(), или
//   б) сказано одно короткое слово и всё — тогда onAlone().
// Одного звука мало: на чужой слитной речи распознаватель ошибается примерно 18 раз в час, вместе с текстом — почти никогда.
(function () {
  "use strict";
  const NEED = 0.85, ALONE = 0.93, KEEP = 7000, LEN = 21600, HOP = 1280;
  const D = { ready: false, p: 0, at: 0, used: 0, floor: 0.002, seg: null, id: 0, ms: 0, on: null, alone: null, log: [] };
  let ring = new Float32Array(LEN), worker = null;

  function hear(chunk, now) {                   // 80 мс звука
    ring.copyWithin(0, HOP); ring.set(chunk, LEN - HOP);
    let s = 0;
    for (const v of chunk) s += v * v;
    const lev = Math.sqrt(s / chunk.length), loud = lev > Math.max(0.004, D.floor * 3);
    if (!loud) D.floor += (lev - D.floor) * 0.05; else D.floor += (Math.min(lev, 0.1) - D.floor) * 0.003;
    if (!D.on || !D.on()) { D.seg = null; return; }
    if (!D.seg) {
      if (!loud) return;
      D.seg = { id: ++D.id, at: now, last: now, best: 0, prev: 0, voiced: 0 };
    }
    const g = D.seg;
    if (loud) { g.last = now; g.voiced++; }
    if (now - g.at < 2100) worker.postMessage({ id: g.id, x: ring.slice() });   // имя — только в начале реплики
    if (now - g.last > 700) {                   // замолчали
      D.seg = null;
      if (g.best >= ALONE && g.last - g.at < 1150 && g.voiced >= 3 && D.alone && D.used < g.at) { const at = g.at; setTimeout(() => { if (D.used < at && D.alone()) D.head = D.lone = Date.now(); }, 250); }
    }
  }
  function got(m) {
    if (m.ready) { D.ready = true; return; }
    if (m.error) { console.warn("[имя]", m.error); return; }
    D.ms = m.ms;
    const g = D.seg && D.seg.id === m.id ? D.seg : null;
    if (!g) return;
    const p = (m.p + g.prev) / 2; g.prev = m.p;
    if (p > g.best) g.best = p;
    if (p >= NEED) { D.p = p; D.at = Date.now(); D.segAt = g.at; }
  }
  // похоже ли слово на «Джарвис»: из согласных дж-р-в-с на своих местах хотя бы три
  function loose(w) {
    let k = 0, i = 0;
    for (const re of [/[жчшзгсц]|дз/, /[рл]/, /[вбфм]/, /[сзц]/]) {
      const m = re.exec(w.slice(i));
      if (m) { k++; i += m.index + m[0].length; }
    }
    return k >= 3 && w.length >= 4 && w.length <= 10;
  }
  function wake(low, awaiting) {
    const ws = JBarge.split(low), now = Date.now();
    if (awaiting) {                             // уже откликнулись: то же слово в начале этой реплики — имя, а не команда
      if (D.lone && ws.length === 1 && now - D.lone < 1500) return { start: ws[0].at, end: ws[0].end, sound: true };
      if (!D.head || now - D.head > 10000) return null;
    } else if (!D.at || D.used >= D.segAt || now - D.at > KEEP) return null;
    for (const x of ws.slice(0, 2)) if (loose(x.w)) { if (!awaiting) D.head = now; return { start: x.at, end: x.end, sound: true }; }
    return null;
  }
  function done() { D.used = Date.now(); D.head = D.lone = 0; }        // команда ушла
  async function start(stream, on, alone) {
    D.on = on; D.alone = alone;
    try {
      const ctx = new AudioContext({ sampleRate: 16000 });
      await ctx.audioWorklet.addModule("/static/name/tap.js");
      const tap = new AudioWorkletNode(ctx, "jname-tap", { numberOfOutputs: 0 });
      worker = new Worker("/static/name/worker.js");
      worker.onmessage = (e) => got(e.data);
      worker.onerror = (e) => console.warn("[имя]", e.message);
      tap.port.onmessage = (e) => D.ready && hear(e.data, Date.now());
      ctx.createMediaStreamSource(stream).connect(tap);
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      D.ctx = ctx;
    } catch (e) { console.warn("[имя] не запустился:", e); }       // без него всё работает как раньше
  }
  window.JName = { start, wake, loose, done, used() { D.used = Date.now(); }, _d: D, _hear: hear };
})();
