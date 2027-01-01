// Кнопка «Перезапустить Джарвиса» во вкладке «Настройки» справа (11.12.2026)
// + окно само обновляется (как Ctrl+F5), когда Джарвис перезапустился: по кнопке, голосом, с телефона или после обновления.
(function () {
  "use strict";
  let boot = null, waiting = false, timer = null;

  async function getBoot() {
    try {
      const r = await fetch("/api/restart/boot", { cache: "no-store" });
      if (!r.ok) return null;
      return (await r.json()).boot || null;
    } catch (_) { return null; }        // сервер как раз перезапускается
  }

  // «Ctrl+F5»: заново скачиваем свои скрипты и стили мимо кэша, потом перезагружаем окно
  async function hardReload() {
    const urls = [...document.querySelectorAll("script[src],link[rel=stylesheet][href]")]
      .map((el) => el.src || el.href)
      .filter((u) => u && u.startsWith(location.origin));
    await Promise.all(urls.map((u) => fetch(u, { cache: "reload" }).catch(() => null)));
    location.reload();
  }

  function busyTyping() {
    const a = document.activeElement;
    return !!(a && (a.tagName === "TEXTAREA" || a.tagName === "INPUT") && a.value && a.value.trim());
  }

  let held = 0;
  function speakingNow() { return typeof S !== "undefined" && S.mode === "speaking"; }

  function setStatus(t) { const m = document.getElementById("jRestartMsg"); if (m) m.textContent = t || ""; }

  async function poll() {
    const b = await getBoot();
    if (b && boot && b !== boot) {
      if (speakingNow() && ++held < 40) { timer = setTimeout(poll, 1000); return; }   // договорит — потом обновим окно
      if (waiting || !busyTyping()) { setStatus("Готово, обновляю окно…"); hardReload(); return; }
      showBanner();                     // вы что-то печатаете — не стираем, предлагаем обновить
      boot = b;
    } else if (b && !boot) boot = b;
    timer = setTimeout(poll, waiting ? 800 : 3000);
  }

  function showBanner() {
    if (document.getElementById("jRestartBanner")) return;
    const d = document.createElement("div");
    d.id = "jRestartBanner";
    d.textContent = "Джарвис перезапущен — нажмите, чтобы обновить окно";
    d.style.cssText = "position:fixed;left:50%;top:10px;transform:translateX(-50%);z-index:99999;cursor:pointer;" +
      "padding:8px 16px;border-radius:8px;background:rgba(10,30,50,.95);border:1px solid rgba(70,200,255,.5);color:#cfefff;font-size:13px";
    d.onclick = hardReload;
    document.body.appendChild(d);
  }

  async function doRestart(btn) {
    btn.disabled = true;
    setStatus("Перезапускаю…");
    try {
      const r = await fetch("/api/restart", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const j = await r.json();
      if (!j.ok) { setStatus(j.msg || "Не получилось."); btn.disabled = false; return; }
      if (j.boot) boot = j.boot;
      waiting = true;
      setStatus("Перезапускаю… окно обновится само.");
      clearTimeout(timer); timer = setTimeout(poll, 1500);
      setTimeout(() => { if (waiting) { setStatus("Джарвис долго не отвечает. Подождите ещё или запустите его вручную."); btn.disabled = false; } }, 90000);
    } catch (_) {
      setStatus("Нет связи с Джарвисом — возможно, он уже перезапускается.");
      btn.disabled = false;
    }
  }

  function addButton() {
    const form = document.getElementById("setForm");
    if (!form || document.getElementById("jRestartBtn")) return;
    const box = document.createElement("div");
    box.style.cssText = "display:flex;flex-direction:column;gap:6px;margin-top:10px;padding-top:12px;border-top:1px solid rgba(70,200,255,.15)";
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "btn"; btn.id = "jRestartBtn";
    btn.textContent = "⟳ Перезапустить Джарвиса";
    btn.title = "Перезапустить сервер Джарвиса. Окно обновится само, ничего нажимать не нужно.";
    const msg = document.createElement("div");
    msg.id = "jRestartMsg"; msg.style.cssText = "font-size:12px;color:var(--muted)";
    btn.addEventListener("click", () => doRestart(btn));
    box.append(btn, msg);
    form.appendChild(box);
  }

  function init() { addButton(); poll(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
