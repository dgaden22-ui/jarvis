/* Окошко «Камера» внизу справа в окне Джарвиса: видео со скриптов камеры (camera/*.py --embed → 127.0.0.1:8766,
   через сервер: /api/camera/stream, /api/camera/state). Появляется само, когда камера работает.
   Перетаскивается за заголовок, размер — за правый нижний угол; положение запоминается. */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  #camBox[hidden]{display:none!important}
  #camBox{position:fixed;right:16px;bottom:16px;width:330px;z-index:60;display:flex;flex-direction:column;
    background:rgba(5,12,18,.94);border:1px solid rgba(70,200,255,.28);box-shadow:0 0 24px rgba(0,140,220,.12);
    resize:both;overflow:hidden;min-width:200px;min-height:150px}
  #camBox .ch{display:flex;align-items:center;gap:6px;padding:6px 8px;cursor:move;user-select:none;flex:none;
    border-bottom:1px solid rgba(70,200,255,.14)}
  #camBox .ct{min-width:92px;font-size:9.5px;letter-spacing:.2em;color:var(--muted,#7fa3b6);text-transform:uppercase;flex:1;
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #camBox .ct b{color:var(--accent,#46c8ff);font-weight:normal}
  #camBox .cb{background:none;border:1px solid rgba(70,200,255,.22);color:var(--text,#cfe);font-size:10.5px;
    padding:2px 6px;cursor:pointer;line-height:1.3}
  #camBox .cb:hover{background:rgba(70,200,255,.12)}
  #camBox .cb.on{color:var(--accent,#46c8ff);border-color:rgba(70,200,255,.5)}
  #camBox .cv{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:#02060a}
  #camBox img{max-width:100%;max-height:100%;object-fit:contain;display:block}
  #camBox .cw{font-size:11px;color:var(--muted,#7fa3b6);padding:10px;text-align:center}
  `;
  document.head.appendChild(css);

  const box = document.createElement("div");
  box.id = "camBox"; box.hidden = true;
  box.innerHTML =
    '<div class="ch"><span class="ct">Камера · <b>—</b></span>' +
    '<button class="cb" data-m="control_window" title="Видео + управление жестами">Жесты</button>' +
    '<button class="cb" data-m="face" title="Рамка вокруг лица и имя">Лицо</button>' +
    '<button class="cb" data-m="mesh" title="478 точек, моргания, поворот головы">Точки</button>' +
    '<button class="cb" data-m="qr" title="Распознавать QR-коды и озвучивать содержимое">Сканировать QR</button>' +
    '<button class="cb" data-m="stop" title="Выключить камеру">✕</button></div>' +
    '<div class="cv"><span class="cw">Камера запускается…</span><img alt="" hidden></div>';
  document.body.appendChild(box);
  const img = box.querySelector("img"), wait = box.querySelector(".cw"), title = box.querySelector(".ct b");

  const MODES = [["gestures", "Жесты", "control_window"], ["mesh", "Точки лица", "mesh"], ["unlock", "Узнавание", ""],
                 ["enroll", "Запись лица", ""], ["hands", "Жесты рук", "hands"], ["face", "Лицо", "face"], ["qr", "QR-коды", "qr"]];
  const modeOf = (t) => MODES.find((m) => (t || "").includes(m[0])) || ["", "", ""];

  // положение и размер — запоминаем (у каждого зрителя своё)
  const KEY = "jarvis.camBox";
  try {
    const p = JSON.parse(localStorage.getItem(KEY) || "null");
    if (p && p.w) {
      box.style.width = Math.max(200, p.w) + "px"; box.style.height = Math.max(150, p.h) + "px";
      if (p.x != null) {
        box.style.left = Math.min(Math.max(0, p.x), innerWidth - 120) + "px";
        box.style.top = Math.min(Math.max(0, p.y), innerHeight - 60) + "px";
        box.style.right = "auto"; box.style.bottom = "auto";
      }
    }
  } catch (_) { }
  const save = () => {
    try {
      const r = box.getBoundingClientRect();
      const moved = box.style.left && box.style.left !== "auto";
      localStorage.setItem(KEY, JSON.stringify({ w: r.width, h: r.height, x: moved ? r.left : null, y: moved ? r.top : null }));
    } catch (_) { }
  };
  new ResizeObserver(() => { if (!box.hidden) save(); }).observe(box);

  const head = box.querySelector(".ch");
  head.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button")) return;
    const r = box.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
    head.setPointerCapture(e.pointerId);
    const move = (ev) => {
      box.style.left = Math.min(Math.max(0, ev.clientX - dx), innerWidth - 120) + "px";
      box.style.top = Math.min(Math.max(0, ev.clientY - dy), innerHeight - 40) + "px";
      box.style.right = "auto"; box.style.bottom = "auto";
    };
    const up = () => { head.removeEventListener("pointermove", move); head.removeEventListener("pointerup", up); save(); };
    head.addEventListener("pointermove", move); head.addEventListener("pointerup", up);
  });

  async function control(arg) {
    try {
      await fetch("/api/control", { method: "POST", headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify({ action: "camera", arg }) });
    } catch (_) { }
    if (arg === "stop") off(); else { wait.textContent = "Переключаю…"; setTimeout(poll, 1500); }
  }
  box.addEventListener("click", (e) => { const b = e.target.closest("[data-m]"); if (b) control(b.dataset.m); });

  let on = false, pid = null, lastQr = 0, qrPid = null;
  function off() {
    on = false; pid = null; box.hidden = true;
    img.removeAttribute("src"); img.hidden = true;            // закрыть поток — камера не держит соединение
  }
  function start(st) {
    on = true; pid = st.pid; box.hidden = false;
    img.hidden = true; wait.hidden = false; wait.textContent = "Камера запускается…";
    img.onload = () => { img.hidden = false; wait.hidden = true; };
    img.onerror = () => { img.hidden = true; wait.hidden = false; wait.textContent = "Нет видео"; setTimeout(poll, 1500); };
    img.src = "/api/camera/stream?t=" + Date.now();
  }
  async function poll() {
    let st = { on: false };
    try { st = await (await fetch("/api/camera/state", { cache: "no-store" })).json(); } catch (_) { }
    if (!st.on) { if (on) off(); return; }
    const m = modeOf(st.mode);
    title.textContent = m[1] || "работает";
    box.querySelectorAll("[data-m]").forEach((b) => b.classList.toggle("on", b.dataset.m === m[2]));
    if (st.pid !== qrPid) { qrPid = st.pid; lastQr = 0; }     // новый запуск камеры — счётчик кодов с нуля
    if (st.qr && st.qr.id && st.qr.id !== lastQr) {          // сканер QR нашёл код — озвучиваем один раз
      lastQr = st.qr.id;
      try { if (typeof window.speak === "function") window.speak(st.qr.say); } catch (_) { }
    }
    if (!on || st.pid !== pid || (img.hidden && wait.textContent === "Нет видео")) start(st);
  }
  poll();
  setInterval(poll, 2000);
})();
