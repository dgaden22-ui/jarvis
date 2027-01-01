// Перебивание голосом (28.12.2026): Джарвис говорит, вы начали говорить — он замолкает, как в живом разговоре Gemini.
// 1) heard(text): отделяет ваши слова от эха. Микрофон слышит и колонки, поэтому распознавание склеивает фразу Джарвиса
//    с вашей: «…что именно вы хотели узнать ну во-первых…». Узнаём подряд идущие слова Джарвиса и убираем их.
// 2) Голос поверх речи: микрофон громче, чем обычное эхо колонок, — Джарвис говорит тише. Распознались ваши слова —
//    замолкает совсем (bargeCheck в index.html); был кашель или стук — продолжает обычным голосом.
// 3) track(): дорожка микрофона без эха — её отдаём распознаванию на время речи (Chrome 135+).
(function () {
  "use strict";
  const MAX_SAID = 160;                       // сколько последних слов Джарвиса помним
  let said = [];

  // ---------- слова
  function split(text) {
    const out = [], re = /[a-zа-яё0-9]+/gi;
    let m;
    while ((m = re.exec(text || ""))) out.push({ w: m[0].toLowerCase().replace(/ё/g, "е"), at: m.index, end: m.index + m[0].length });
    return out;
  }
  const NUM = /^(\d+|ноль|один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|\S+надцать|двадцать|тридцать|сорок|\S+десят|девяносто|сто|двести|триста|\S+сот|тысяч\S*)$/;
  function dist(a, b, max) {                  // расстояние Левенштейна, но не дальше max
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++)
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = cur;
    }
    return prev[b.length];
  }
  function same(a, b) {                       // «проверенных» и «проверены» — одно слово, расслышанное по-разному
    if (a === b) return true;
    if (NUM.test(a) && NUM.test(b)) return true;
    const n = Math.min(a.length, b.length);
    if (n < 4) return false;
    if (n >= 5 && a.slice(0, 5) === b.slice(0, 5)) return true;
    return dist(a, b, n >= 7 ? 2 : 1) <= (n >= 7 ? 2 : 1);
  }

  function say(text) { said = said.concat(split(text).map((x) => x.w)).slice(-MAX_SAID); }
  function reset() { said = []; }
  function didSay(word) { return said.some((w) => same(w, word)); }

  // own — что сказали вы (без эха); fresh — сколько в этом слов, которых Джарвис не говорил; echo — было ли эхо
  function heard(text) {
    const ws = split(text), n = ws.length;
    if (!n || !said.length) return { own: (text || "").trim(), fresh: ws.length, echo: false };
    const solid = new Array(n).fill(false), weak = new Array(n).fill(false);
    let prev = new Array(said.length + 1).fill(0);
    for (let i = 0; i < n; i++) {
      const cur = new Array(said.length + 1).fill(0);
      for (let j = 0; j < said.length; j++) {
        if (!same(ws[i].w, said[j])) continue;
        weak[i] = true;
        cur[j + 1] = prev[j] + 1;
        if (cur[j + 1] >= 3) for (let k = 0; k < cur[j + 1]; k++) solid[i - k] = true;   // три слова подряд — точно эхо
      }
      prev = cur;
    }
    for (let i = 0; i < n; i++) {              // одно-два плохо расслышанных слова внутри эха — тоже эхо
      if (solid[i] || !i || !solid[i - 1]) continue;
      let j = i;
      while (j < n && !solid[j]) j++;
      if (j < n && j - i <= 2) for (let k = i; k < j; k++) solid[k] = true;
    }
    let echo = solid.some(Boolean);
    if (!echo && n <= 4 && weak.every(Boolean)) echo = true, solid.fill(true);            // короткий обрывок его фразы
    if (!echo) return { own: text.trim(), fresh: weak.filter((x) => !x).length, echo: false };
    const parts = [];
    let fresh = 0;
    for (let i = 0; i < n; i++) {
      if (solid[i]) continue;
      let j = i;
      while (j < n && !solid[j]) j++;
      const novel = weak.slice(i, j).filter((x) => !x).length;
      if (novel && (j === n || j - i >= 3)) {                                             // хвост или заметный кусок
        parts.push(text.slice(ws[i].at, j < n ? ws[j].at : text.length).trim());
        fresh += novel;
      }
      i = j;
    }
    return { own: parts.join(" ").trim(), fresh, echo: true };
  }

  // text без начала, которое уже отправлено (sent): «Джарвис, какая погода и ещё курс» после «какая погода» → «и ещё курс»
  function after(text, sent) {
    const a = split(text), b = split(sent);
    if (!a.length || !b.length) return (text || "").trim();
    for (let from = 0; from <= 2 && from < a.length; from++) {          // впереди может стоять «Джарвис»
      let k = 0;
      while (k < b.length && from + k < a.length && same(a[from + k].w, b[k].w)) k++;
      if (k === b.length || from + k === a.length) return k ? text.slice(a[from + k - 1].end).replace(/^[\s,.!?:;—-]+/, "") : text;
      if (k >= 4 && k >= b.length * 0.7) return text.slice(a[Math.min(a.length, from + b.length) - 1].end).trim();
    }
    const known = a.filter((x) => b.some((y) => same(x.w, y.w))).length;   // то же самое, расслышанное чуть иначе
    return a.length <= b.length + 2 && known >= a.length * 0.6 ? "" : text.trim();
  }
  // «чарвис», «джарис», «жарвес» — имя, расслышанное с ошибкой (но не «сервис» и не «Дарвин»)
  function nearName(low) {
    for (const x of split(low))
      if (/^(дж|ж|ч|дч|тч|г|дарв)/.test(x.w) && /[сз](а|у|ом|ь)?$/.test(x.w) && x.w.length >= 5 && x.w.length <= 9 &&
          dist(x.w, "джарвис", 2) <= 2) return { start: x.at, end: x.end };
    return null;
  }

  // ---------- ваш голос поверх речи Джарвиса
  // 28.12.2026, вечер: с колонками остаток эха принимался за голос, и Джарвис сам себя обрывал. Теперь громкость микрофона
  // сравнивается с тем, что он ждёт услышать от колонок (gain — какая доля звука возвращается, учится сама и запоминается),
  // а на подозрение речь не встаёт на паузу, а только становится тише. Замолкает — когда распознались ваши слова.
  const V = { an: null, buf: null, tr: null, out: null, obuf: null, outs: [], gain: 0.15, seen: 0, floor: 0.004, k: 2.5, since: 0,
    hits: [], soft: [], held: false, heldAt: 0, voiceAt: 0, nearAt: 0, el: null, on: null, loud: null, savedAt: 0 };
  const STEP = 30, NEED = 9, WINDOW = 420;    // голос держится ~0,27 с из 0,4 с — это речь, а не щелчок
  const QUIET = 900, NEAR = 2500, DUCK = 0.35;

  function attach(stream, ctx, el, on, outNode, loud) {
    V.tr = stream.getAudioTracks()[0] || null;
    V.el = el; V.on = on; V.loud = loud || (() => 1);
    try { const g = +localStorage.getItem("jarvis.echo"); if (g > 0 && g < 20) { V.gain = g; V.seen = 200; } } catch (_) {}
    const band = (src) => {
      const hp = ctx.createBiquadFilter(), lp = ctx.createBiquadFilter(), an = ctx.createAnalyser();
      hp.type = "highpass"; hp.frequency.value = 180; lp.type = "lowpass"; lp.frequency.value = 3800; an.fftSize = 1024;
      src.connect(hp); hp.connect(lp); lp.connect(an);
      return an;
    };
    V.an = band(ctx.createMediaStreamSource(stream)); V.buf = new Float32Array(1024);
    if (outNode) { V.out = band(outNode); V.obuf = new Float32Array(1024); }
    el.addEventListener("playing", duck);
    setInterval(tick, STEP);
  }
  function track() { return V.tr && V.tr.readyState === "live" && !V.tr.muted ? V.tr : null; }
  function rms(an, buf) {
    an.getFloatTimeDomainData(buf);
    let s = 0;
    for (const x of buf) s += x * x;
    return Math.sqrt(s / buf.length);
  }
  function tick() { step(rms(V.an, V.buf), Date.now(), !!(V.on && V.on()), V.out ? rms(V.out, V.obuf) : 0); }
  function step(level, now, active, out) {
    if (!active) { V.since = 0; V.hits = []; V.soft = []; if (V.held) release(); learn(level, 0.02); return; }
    if (!V.since) V.since = now;
    V.outs.push(out || 0); if (V.outs.length > 14) V.outs.shift();   // эхо приходит с опозданием до 0,4 с
    const loud = Math.max(...V.outs), echo = loud * V.gain, base = Math.max(0.01, V.floor * 3.5);
    const voice = level > Math.max(base, echo * V.k), soft = level > Math.max(base, echo * 1.5);
    if (loud > 0.01) {                        // учим долю эха: держимся у верхней границы обычного остатка
      const r = level / loud, up = V.seen < 100 ? 0.15 : V.held || voice ? 0.004 : 0.03;
      V.gain += r > V.gain ? (r - V.gain) * up : (r - V.gain) * 0.0008;
      V.gain = Math.min(10, Math.max(0.01, V.gain)); V.seen++;
      if (now - V.savedAt > 10000 && V.seen > 200) { V.savedAt = now; try { localStorage.setItem("jarvis.echo", V.gain.toFixed(4)); } catch (_) {} }
    } else learn(level, voice ? 0.004 : 0.04);
    if (now - V.since < 500 || V.seen < 100) return;   // подавлению эха и нам нужно время подстроиться
    V.hits = V.hits.filter((t) => now - t <= WINDOW); V.soft = V.soft.filter((t) => now - t <= WINDOW);
    if (voice) V.hits.push(now);
    if (soft) V.soft.push(now);
    if (V.soft.length >= 7) V.nearAt = now;
    if (V.hits.length >= NEED) {
      V.voiceAt = now;
      if (!V.held) { V.held = true; V.heldAt = now; duck(); }
    } else if (V.held && now - V.voiceAt > QUIET) {
      V.k = Math.min(8, V.k * 1.3);           // слов не было — ложная тревога, в следующий раз нужен голос погромче
      release();
    }
  }
  function learn(level, a) { V.floor += (Math.min(level, 0.2) - V.floor) * a; }
  function duck() { if (V.held && V.el) V.el.volume = Math.min(1, V.loud() * DUCK); }
  function release() {                        // возвращаем обычную громкость
    V.held = false; V.hits = []; V.soft = [];
    if (V.el) V.el.volume = V.loud();
  }
  // был ли недавно ваш голос; не можем проверить (микрофон не подключён, слежение выключено) — верим словам
  function near() { return !V.an || !V.since || Date.now() - V.nearAt < NEAR; }
  function confirmed() {                      // это правда были вы
    if (V.held) V.k = Math.max(2, V.k * 0.8);
    release(); V.since = 0;
  }

  window.JBarge = { split, say, reset, didSay, heard, after, nearName, attach, track, confirmed, goOn: release, near, get held() { return V.held; }, _v: V, _step: step };
})();
