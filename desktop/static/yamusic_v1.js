/* Панель «Музыка» в окне: Яндекс Музыка — сейчас играет, «Моя волна», «Любимые вперемешку»
   и список любимых треков (клик — играть с этого трека). YouTube-плеер окна остаётся: пока играет он
   (видео в панели), список прячется. API: /api/yamusic/likes, /api/yamusic/state, /api/yamusic/play. */
(function () {
  "use strict";
  const P = document.getElementById("player");
  if (!P) return;

  const css = document.createElement("style");
  css.textContent = `
  #ymBar[hidden],#ymList[hidden],#ymNow[hidden]{display:none!important}
  #ymNow{display:flex;align-items:center;gap:9px;margin:5px 0 7px;min-width:0}
  #ymNow .t{min-width:0;flex:1}
  #ymNow .a{font-size:12.5px;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ymNow .b{font-size:10.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}
  #ymBar{display:flex;gap:5px;margin-top:8px;flex:0 0 auto}
  #ymBar button{flex:1;font-size:11px;padding:5px 4px;white-space:nowrap}
  #ymList{flex:1 1 auto;min-height:48px;overflow-y:auto;margin-top:7px;border-top:1px solid rgba(70,200,255,.12);padding-top:4px}
  #ymList .yr{display:flex;align-items:center;gap:8px;padding:4px 4px;cursor:pointer;border-radius:2px;min-width:0}
  #ymList .yr:hover{background:rgba(70,200,255,.08)}
  #ymList .yr.on{background:rgba(70,200,255,.14)}
  #ymList .yr.on .yt{color:var(--accent)}
  #ymList .yx{min-width:0;flex:1}
  #ymList .yt{font-size:11.5px;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ymList .ya{font-size:10px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ymList .yd{font-size:10px;color:var(--muted);flex:none;font-variant-numeric:tabular-nums}
  #ymList .msg{font-size:11px;color:var(--muted);padding:8px 4px;line-height:1.4}
  #player.ym #plTitle{display:none}
  /* «свёрнутая» панель (ничего не играет) в окне — сетка из ui_v2; для Яндекс Музыки — обычный столбик */
  #player.ym.idle{display:flex!important;flex-direction:column;padding-top:10px!important;padding-bottom:11px!important}
  #player.ym.idle>.np,#player.ym.idle>.ctl,#player.ym.idle>.vol{grid-area:auto;margin:0}
  #player.ym.idle>.vol{margin-top:9px}
  #player.ym{align-items:stretch!important;overflow:hidden}
  #player.ym>.np,#player.ym>#ymNow,#player.ym>.ctl,#player.ym>.vol,#player.ym>#ymBar{flex:0 0 auto}
  #player.ym>#ymList{flex:1 1 0;min-height:0}
  #player.ym .np b{color:var(--accent);font-weight:normal;letter-spacing:.12em}
  `;
  document.head.appendChild(css);

  const $ = (s) => P.querySelector(s);
  const title = document.getElementById("plTitle");
  const now = document.createElement("div");
  now.id = "ymNow"; now.hidden = true;
  now.innerHTML = '<div class="t"><div class="a"></div><div class="b"></div></div>';
  title.after(now);
  const bar = document.createElement("div");
  bar.id = "ymBar"; bar.hidden = true;
  bar.innerHTML = '<button class="ib" type="button" data-ym="wave" title="«Моя волна» Яндекса">Моя волна</button>' +
                  '<button class="ib" type="button" data-ym="shuffle" title="Любимые треки вперемешку">Любимые ⤮</button>' +
                  '<button class="ib" type="button" data-ym="refresh" title="Обновить список любимых" style="flex:0 0 30px">↻</button>';
  const list = document.createElement("div");
  list.id = "ymList"; list.hidden = true;
  const vol = document.getElementById("volBox");
  (vol || $(".ctl")).after(bar);
  bar.after(list);

  const S = { connected: false, tracks: [], cur: null, on: false, playing: false, loaded: 0, err: "" };
  const esc = (t) => String(t || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const dur = (ms) => ms ? Math.floor(ms / 60000) + ":" + String(Math.floor(ms / 1000) % 60).padStart(2, "0") : "";
  const ytOn = () => { try { return (typeof MQ !== "undefined" && MQ.on) || P.classList.contains("video"); } catch (_) { return false; } };
  const say = (t) => { try { if (t && typeof showHim === "function") showHim(t); } catch (_) { } };

  async function post(body) {
    try {
      const r = await fetch("/api/yamusic/play", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const j = await r.json();
      if (!j.ok) say(j.say);
      setTimeout(poll, 400); setTimeout(poll, 1800);
    } catch (_) { }
  }

  async function loadLikes(refresh) {
    try {
      const r = await fetch("/api/yamusic/likes" + (refresh ? "?refresh=true" : ""));
      const j = await r.json();
      S.connected = !!j.connected; S.tracks = j.tracks || []; S.err = j.error || ""; S.loaded = Date.now();
    } catch (_) { S.err = "Джарвис не ответил"; }
    renderList();
    render();
  }

  function renderList() {
    if (!S.connected) {
      list.innerHTML = '<div class="msg">Яндекс Музыка не подключена: запустите «Подключить Яндекс Музыку.bat».</div>';
      return;
    }
    if (S.err && !S.tracks.length) { list.innerHTML = '<div class="msg">Не загрузил любимые: ' + esc(S.err) + "</div>"; return; }
    if (!S.tracks.length) { list.innerHTML = '<div class="msg">В «Мне нравится» пока пусто. Скажите «лайкни этот трек», пока он играет.</div>'; return; }
    list.innerHTML = S.tracks.map((t) =>
      '<div class="yr" data-id="' + esc(t.id) + '" title="' + esc(t.title + (t.artist ? " — " + t.artist : "")) + '">' +
      '<div class="yx"><div class="yt">' + esc(t.title) + '</div><div class="ya">' + esc(t.artist) + "</div></div>" +
      '<span class="yd">' + dur(t.ms) + "</span></div>").join("");
    mark();
  }

  function mark() {
    const id = S.cur && S.cur.id;
    list.querySelectorAll(".yr.on").forEach((e) => e.classList.remove("on"));
    if (!id) return;
    const el = list.querySelector('.yr[data-id="' + CSS.escape(id) + '"]');
    if (el) el.classList.add("on");
  }

  function render() {
    const yt = ytOn();
    const ym = S.connected && !yt;
    P.classList.toggle("ym", ym);
    bar.hidden = !ym; list.hidden = !ym;
    now.hidden = !ym;
    const np = $(".np");
    if (np && np.firstChild && np.firstChild.nodeType === 3) np.firstChild.textContent = ym ? "Яндекс Музыка" : "Музыка";
    if (!ym) return;
    const c = S.on && S.cur;
    now.querySelector(".a").textContent = c ? c.title : "Не играет";
    now.querySelector(".b").textContent = c ? (c.artist || "") + (S.playing ? "" : " · пауза") : "Выберите трек или «Моя волна»";
    mark();
  }

  async function poll() {
    try {
      const j = await (await fetch("/api/yamusic/state")).json();
      const was = S.connected;
      S.connected = !!j.connected; S.on = !!j.on; S.playing = !!j.playing; S.cur = j.current || null;
      if (S.connected && (!was || Date.now() - S.loaded > 10 * 60 * 1000)) loadLikes(false);
    } catch (_) { }
    render();
  }

  list.addEventListener("click", (e) => {
    const r = e.target.closest(".yr");
    if (r) post({ what: "likes", id: r.dataset.id });
  });
  bar.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ym]");
    if (!b) return;
    if (b.dataset.ym === "wave") post({ what: "wave" });
    else if (b.dataset.ym === "shuffle") post({ what: "likes", shuffle: true });
    else loadLikes(true);
  });
  // «Вкл» в панели: при Яндекс Музыке — любимые вперемешку (выключение — как раньше)
  const ctl = $(".ctl");
  if (ctl) ctl.addEventListener("click", (e) => {
    if (!e.target.closest("#plPlay") || !P.classList.contains("ym") || S.on) return;
    e.stopImmediatePropagation(); e.preventDefault();
    post({ what: "likes", shuffle: true });
  }, true);

  poll();
  setInterval(poll, 2500);
})();
