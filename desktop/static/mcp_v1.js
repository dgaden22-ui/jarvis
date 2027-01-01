/* Кнопка «MCP» в шапке окна: подключённые MCP-серверы (готовые плагины по стандарту Model Context Protocol).
   Список серверов с состоянием и инструментами, вкл/выкл, правка data/mcp.json (формат как у Claude Desktop).
   API: GET /api/mcp, POST /api/mcp/config {text}, /api/mcp/reload, /api/mcp/toggle {name, enabled}. */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  #mcpBtn{margin:0 0 0 6px;border-radius:16px;font-size:11.5px;padding:4px 10px;cursor:pointer;background:rgba(70,200,255,.06);
    border:1px solid rgba(70,200,255,.25);color:#cfefff;font-family:inherit;pointer-events:auto}
  #mcpBtn:hover{border-color:var(--accent);background:rgba(70,200,255,.14)}
  #mcpWrap[hidden]{display:none!important}
  #mcpWrap{position:fixed;inset:0;z-index:90;background:rgba(0,4,8,.62);display:flex;align-items:center;justify-content:center}
  #mcpBox{width:min(860px,95vw);height:min(700px,92vh);display:flex;flex-direction:column;background:rgba(5,12,18,.97);
    border:1px solid rgba(70,200,255,.3);box-shadow:0 0 40px rgba(0,140,220,.16);color:var(--text,#cfe)}
  #mcpBox .mh{display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid rgba(70,200,255,.15)}
  #mcpBox .mh .tt{flex:1;font-size:10px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted,#7fa3b6)}
  #mcpBox .mx{background:none;border:none;color:var(--muted,#7fa3b6);font-size:20px;cursor:pointer}
  #mcpBox .mx:hover{color:var(--accent,#46c8ff)}
  #mcpBox .mb{flex:1;min-height:0;display:flex;gap:14px;padding:12px 16px}
  #mcpBox .col{flex:1;min-width:0;display:flex;flex-direction:column}
  #mcpBox .lbl{font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted,#7fa3b6);margin-bottom:6px}
  #mcpBox .list{flex:1;min-height:0;overflow-y:auto;border:1px solid rgba(70,200,255,.15)}
  #mcpBox .srv{border-bottom:1px solid rgba(70,200,255,.08);padding:8px 10px}
  #mcpBox .srv .top{display:flex;align-items:center;gap:8px;cursor:pointer}
  #mcpBox .dot{width:8px;height:8px;border-radius:50%;flex:none;background:#56656f}
  #mcpBox .dot.ok{background:#5dffb0}#mcpBox .dot.error{background:#ff8a6a}#mcpBox .dot.connecting{background:#ffd36a}
  #mcpBox .nm{flex:1;min-width:0;font-size:13px}
  #mcpBox .nm small{color:var(--muted,#7fa3b6);margin-left:6px}
  #mcpBox .err{font-size:11px;color:#ff9b7a;margin:4px 0 0 16px;line-height:1.4}
  #mcpBox .tools{margin:6px 0 0 16px;font-size:11.5px;color:#a9c7d6;line-height:1.5}
  #mcpBox .tools[hidden]{display:none}
  #mcpBox .tools b{color:var(--text,#dff);font-weight:normal}
  #mcpBox .tools i{color:#8fe39a;font-style:normal;font-size:10px;margin-left:4px}
  #mcpBox .sw{position:relative;width:30px;height:16px;flex:none;border-radius:8px;background:#22313b;cursor:pointer;border:none}
  #mcpBox .sw.on{background:rgba(70,200,255,.55)}
  #mcpBox .sw::after{content:"";position:absolute;top:2px;left:2px;width:12px;height:12px;border-radius:50%;background:#dff;transition:left .15s}
  #mcpBox .sw.on::after{left:16px}
  #mcpBox textarea{flex:1;min-height:0;resize:none;background:rgba(8,22,34,.7);border:1px solid rgba(70,200,255,.22);
    color:var(--text,#dff);font-family:Consolas,monospace;font-size:12px;line-height:1.45;padding:10px;outline:none;white-space:pre}
  #mcpBox .hint{font-size:11px;color:var(--muted,#7fa3b6);line-height:1.45;margin-top:6px}
  #mcpBox .hint code{color:#bfe;font-size:10.5px}
  #mcpBox .row{display:flex;align-items:center;gap:8px;margin-top:8px}
  #mcpBox .row .st{flex:1;font-size:11.5px;color:var(--muted,#7fa3b6)}
  #mcpBox .row .st.ok{color:#8fe39a}#mcpBox .row .st.err{color:#ff9b7a}
  #mcpBox .kb{background:rgba(70,200,255,.1);border:1px solid rgba(70,200,255,.4);color:var(--accent,#46c8ff);
    padding:6px 12px;cursor:pointer;font-size:12px;font-family:inherit}
  #mcpBox .kb:hover{background:rgba(70,200,255,.2)}
  #mcpBox .empty{padding:20px 12px;font-size:12px;color:var(--muted,#7fa3b6);line-height:1.6}
  `;
  document.head.appendChild(css);

  const btn = document.createElement("button");
  btn.id = "mcpBtn"; btn.type = "button"; btn.textContent = "MCP";
  btn.title = "MCP — готовые плагины: подключённые серверы и их инструменты";
  function place() {
    const after = document.getElementById("jfSkBtn") || document.getElementById("brBtn") || document.getElementById("phoneBtn");
    if (after && after.parentNode) { if (btn.previousSibling !== after) after.after(btn); }
    else if (!btn.parentNode) { const h = document.querySelector("header"); if (h) h.appendChild(btn); }
  }
  place(); setTimeout(place, 1800); setTimeout(place, 4500);

  const wrap = document.createElement("div");
  wrap.id = "mcpWrap"; wrap.hidden = true;
  wrap.innerHTML = `
  <div id="mcpBox" role="dialog" aria-label="MCP-серверы">
    <div class="mh"><span class="tt">MCP-серверы · готовые плагины</span><button class="mx" type="button" title="Закрыть (Esc)">×</button></div>
    <div class="mb">
      <div class="col">
        <div class="lbl">Подключено</div>
        <div class="list"></div>
        <div class="row"><span class="st s1"></span><button class="kb" type="button" data-reload>Переподключить</button></div>
      </div>
      <div class="col">
        <div class="lbl">Настройка — data/mcp.json</div>
        <textarea spellcheck="false"></textarea>
        <div class="hint">Формат как у Claude Desktop — можно вставить готовый блок из инструкции любого MCP-сервера.
          Программа: <code>{"command": "npx", "args": ["-y", "пакет"]}</code> (нужен Node.js) или <code>uvx</code>.
          Сервер по сети: <code>{"url": "https://…/mcp", "headers": {"Authorization": "Bearer …"}}</code>.
          <code>"enabled": false</code> — выключить, <code>"auto_approve": true</code> — не спрашивать «да» перед изменениями.</div>
        <div class="row"><span class="st s2"></span><button class="kb" type="button" data-save>Сохранить и подключить</button></div>
      </div>
    </div>
  </div>`;
  document.body.appendChild(wrap);
  const box = wrap.querySelector("#mcpBox"), Q = (s) => box.querySelector(s);
  const ta = Q("textarea"), list = Q(".list");
  const esc = (t) => String(t || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  let open = {}, timer = 0, dirty = false;

  function st(cls, text, kind) { const s = Q("." + cls); s.textContent = text || ""; s.className = "st " + cls + (kind ? " " + kind : ""); }
  async function j(url, body) {
    const r = await fetch(url, body === undefined ? { cache: "no-store" } :
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || ("ошибка " + r.status));
    return d;
  }
  const LABEL = { ok: "подключён", error: "ошибка", off: "выключен", connecting: "подключается…", wait: "ждёт запуска" };

  function render(d) {
    if (!d.installed) {
      list.innerHTML = '<div class="empty">Библиотека MCP ещё не установлена. Она ставится сама при запуске Джарвиса ' +
        '(start.bat, нужен интернет). Перезапустите Джарвиса.</div>';
      return;
    }
    if (!d.servers.length) {
      list.innerHTML = '<div class="empty">Серверов пока нет. Впишите их справа и нажмите «Сохранить и подключить».</div>';
      return;
    }
    list.innerHTML = d.servers.map((s) => {
      const tools = s.tools.map((t) => "<div><b>" + esc(t.name) + "</b>" + (t.readonly ? "<i>чтение</i>" : "") +
        (t.description ? " — " + esc(t.description.slice(0, 140)) : "") + "</div>").join("");
      return '<div class="srv" data-n="' + esc(s.name) + '"><div class="top"><span class="dot ' + esc(s.status) + '"></span>' +
        '<span class="nm">' + esc(s.name) + "<small>" + esc(s.kind) + " · " + esc(LABEL[s.status] || s.status) +
        (s.tools.length ? " · инструментов: " + s.tools.length : "") + (s.auto_approve ? " · без подтверждения" : "") +
        '</small></span><button class="sw' + (s.enabled ? " on" : "") + '" type="button" title="Включить / выключить"></button></div>' +
        (s.error ? '<div class="err">' + esc(s.error) + "</div>" : "") +
        '<div class="tools"' + (open[s.name] ? "" : " hidden") + ">" + (tools || "<div>инструментов нет</div>") + "</div></div>";
    }).join("");
  }

  async function load(withConfig) {
    try {
      const d = await j("/api/mcp");
      render(d);
      if (withConfig && !dirty) ta.value = d.config || "";
      const busy = d.servers.some((s) => s.status === "connecting" || s.status === "wait");
      clearTimeout(timer);
      if (busy && !wrap.hidden) timer = setTimeout(() => load(false), 1500);
    } catch (e) { list.innerHTML = '<div class="empty">Не загрузилось: ' + esc(e.message) + "</div>"; }
  }

  list.addEventListener("click", async (e) => {
    const srv = e.target.closest(".srv");
    if (!srv) return;
    const n = srv.dataset.n;
    if (e.target.closest(".sw")) {
      const on = !e.target.classList.contains("on");
      try { await j("/api/mcp/toggle", { name: n, enabled: on }); dirty = false; st("s1", on ? "Включаю «" + n + "»…" : "Выключил «" + n + "»"); }
      catch (err) { st("s1", err.message, "err"); }
      setTimeout(() => load(true), 600);
      return;
    }
    open[n] = !open[n];
    const t = srv.querySelector(".tools"); if (t) t.hidden = !open[n];
  });
  ta.addEventListener("input", () => { dirty = true; st("s2", "Не сохранено"); });
  Q("[data-save]").addEventListener("click", async () => {
    try { JSON.parse(ta.value); } catch (e) { st("s2", "Ошибка в JSON: " + e.message, "err"); return; }
    try { await j("/api/mcp/config", { text: ta.value }); dirty = false; st("s2", "Сохранено — подключаю…", "ok"); setTimeout(() => load(true), 800); }
    catch (e) { st("s2", e.message, "err"); }
  });
  Q("[data-reload]").addEventListener("click", async () => {
    try { await j("/api/mcp/reload", {}); st("s1", "Переподключаю…"); setTimeout(() => load(false), 800); }
    catch (e) { st("s1", e.message, "err"); }
  });

  function close() {
    if (dirty && !window.confirm("Настройка не сохранена. Закрыть?")) return;
    dirty = false; wrap.hidden = true; clearTimeout(timer);
  }
  Q(".mx").addEventListener("click", close);
  wrap.addEventListener("mousedown", (e) => { if (e.target === wrap) close(); });
  // горячие клавиши окна Джарвиса не должны срабатывать, пока печатаем здесь
  box.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape") close(); });
  ["keyup", "keypress"].forEach((n) => box.addEventListener(n, (e) => e.stopPropagation()));
  btn.addEventListener("click", () => { wrap.hidden = false; st("s1", ""); st("s2", ""); load(true); });
})();
