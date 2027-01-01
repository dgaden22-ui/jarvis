// Окно Джарвиса на нескольких компьютерах (11.12.2026, см. remote_access.py):
// • /api/events опрашивается с id этого окна — фразы, которые Джарвис говорит сам, звучат только в одном окне,
//   там, откуда вы последний раз спрашивали;
// • окно, открытое со второго компьютера через Tailscale: вход истёк → страница входа;
// • там же видео (YouTube, VK, Rutube…) открываются обычной вкладкой на ЭТОМ компьютере, а не во встроенном
//   браузере основного ПК (он передаёт картинку кадрами, а звук играл бы дома).
(function () {
  "use strict";
  const remote = !["localhost", "127.0.0.1", "[::1]", "::1"].includes(location.hostname);
  const VIDEO = /^https?:\/\/(?:[a-z0-9-]+\.)*(?:youtube\.com\/(?:watch|shorts\/|live\/|embed\/)|youtu\.be\/|vk\.com\/(?:video|clip)|vkvideo\.ru\/|rutube\.ru\/(?:video|shorts|live)|dzen\.ru\/(?:video|shorts)|twitch\.tv\/|kinopoisk\.ru\/|ok\.ru\/video)/i;
  const fix = (u) => { u = String(u || "").trim(); return /^https?:\/\//i.test(u) ? u : "https://" + u; };
  const isVideo = (u) => !!u && VIDEO.test(fix(u));

  // ---------- открыть у себя; если браузер не дал открыть сам — плашка с кнопкой
  let bar = null;
  function openHere(url) {
    url = fix(url);
    let w = null;
    try { w = window.open(url, "_blank"); } catch (_) { }
    if (w) return;
    if (!bar) {
      bar = document.createElement("div");
      bar.style.cssText = "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:99999;display:flex;gap:10px;" +
        "align-items:center;padding:10px 14px;border-radius:12px;background:rgba(8,24,38,.96);border:1px solid #2a7fc0;" +
        "box-shadow:0 0 24px rgba(40,160,255,.25);color:#cfe8ff;font:14px Segoe UI,system-ui,sans-serif;max-width:80vw";
      document.body.appendChild(bar);
    }
    bar.innerHTML = "";
    const t = document.createElement("span");
    t.textContent = "Открыть здесь: " + url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60);
    const b = document.createElement("button");
    b.textContent = "▶ Открыть";
    b.style.cssText = "border:0;border-radius:8px;padding:7px 14px;background:#1f8fe0;color:#fff;cursor:pointer;font:inherit";
    b.onclick = () => { window.open(url, "_blank"); bar.remove(); bar = null; };
    const x = document.createElement("button");
    x.textContent = "✕";
    x.style.cssText = "border:0;background:none;color:#7fa6c4;cursor:pointer;font:inherit";
    x.onclick = () => { bar.remove(); bar = null; };
    bar.append(t, b, x);
    clearTimeout(openHere.tm);
    openHere.tm = setTimeout(() => { if (bar) { bar.remove(); bar = null; } }, 60000);
  }

  // ---------- fetch: id окна для /api/events, события open_url, истёкший вход
  const orig = window.fetch.bind(window);
  window.fetch = function (input, init) {
    let ev = false;
    try {
      if (typeof input === "string" && (input === "/api/events" || input.startsWith("/api/events?"))) {
        ev = true;
        const id = window.JARVIS_CLIENT_ID || "";
        if (id && !/[?&]c=/.test(input)) input += (input.includes("?") ? "&" : "?") + "c=" + encodeURIComponent(id);
      }
    } catch (_) { /* как было */ }
    const p = orig(input, init);
    if (remote) p.then((r) => { if (r && r.status === 401) location.href = "/remote/login"; }).catch(() => {});
    if (ev) {
      p.then((r) => r.clone().json()).then((j) => {
        for (const e of (j && j.events) || []) if (e.type === "open_url" && e.url) openHere(e.url);
      }).catch(() => {});
    }
    return p;
  };

  if (!remote) return;

  // ---------- встроенный браузер: видео — у себя
  const OrigWS = window.WebSocket;
  let handed = "", handedAt = 0;
  function Wrapped(url, prot) {
    const ws = prot === undefined ? new OrigWS(url) : new OrigWS(url, prot);
    if (!/\/ws\/browser(\?|$)/.test(String(url))) return ws;
    const send = ws.send.bind(ws);
    ws.send = function (data) {
      try {
        const m = typeof data === "string" ? JSON.parse(data) : null;
        if (m && (m.t === "nav" || (m.t === "tab" && m.url)) && isVideo(m.url)) {   // адрес, закладка, история
          handed = fix(m.url); handedAt = Date.now();
          openHere(m.url);
          return;
        }
      } catch (_) { }
      return send(data);
    };
    ws.addEventListener("message", (e) => {             // щёлкнули по ролику на странице — уводим к себе
      if (typeof e.data !== "string") return;
      let d; try { d = JSON.parse(e.data); } catch (_) { return; }
      const m = d && d.meta;
      if (!m || m.running || !isVideo(m.url)) return;
      if (m.url === handed && Date.now() - handedAt < 15000) return;
      handed = m.url; handedAt = Date.now();
      openHere(m.url);
      send(JSON.stringify({ t: "back" }));              // на основном ПК ролик не играем
    });
    return ws;
  }
  Wrapped.prototype = OrigWS.prototype;
  ["CONNECTING", "OPEN", "CLOSING", "CLOSED"].forEach((k) => { Wrapped[k] = OrigWS[k]; });
  window.WebSocket = Wrapped;
})();
