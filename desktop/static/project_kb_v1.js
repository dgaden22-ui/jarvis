/* Окно «База проекта»: инструкции, память и файлы проекта (как в проектах Claude).
   Открывается кнопкой ☰ в строке проекта (window.JKB.open(id, name)).
   API: GET /api/projects/kb?id=, POST /api/projects/kb/text, /api/projects/kb/upload?id=, /api/projects/kb/delete.
   Всё это Джарвис подмешивает в разговор только в чатах этого проекта. */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  #kbWrap[hidden]{display:none!important}
  #kbWrap{position:fixed;inset:0;z-index:90;background:rgba(0,4,8,.62);display:flex;align-items:center;justify-content:center}
  #kbBox{width:min(760px,94vw);height:min(640px,90vh);display:flex;flex-direction:column;background:rgba(5,12,18,.97);
    border:1px solid rgba(70,200,255,.3);box-shadow:0 0 40px rgba(0,140,220,.16);color:var(--text,#cfe)}
  #kbBox .kh{display:flex;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid rgba(70,200,255,.15)}
  #kbBox .kh .tt{flex:1;font-size:10px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted,#7fa3b6)}
  #kbBox .kh .tt b{color:var(--accent,#46c8ff);font-weight:normal;letter-spacing:.08em;text-transform:none;font-size:14px;margin-left:6px}
  #kbBox .kx{background:none;border:none;color:var(--muted,#7fa3b6);font-size:20px;cursor:pointer;line-height:1}
  #kbBox .kx:hover{color:var(--accent,#46c8ff)}
  #kbBox .tabs{display:flex;gap:4px;padding:10px 16px 0}
  #kbBox .tab{background:none;border:1px solid rgba(70,200,255,.18);border-bottom:none;color:var(--muted,#7fa3b6);
    padding:7px 14px;cursor:pointer;font-size:12px}
  #kbBox .tab.on{color:var(--accent,#46c8ff);background:rgba(70,200,255,.08);border-color:rgba(70,200,255,.4)}
  #kbBox .pane{flex:1;min-height:0;display:flex;flex-direction:column;padding:12px 16px 14px;border-top:1px solid rgba(70,200,255,.2)}
  #kbBox .pane[hidden]{display:none}
  #kbBox .hint{font-size:11.5px;color:var(--muted,#7fa3b6);line-height:1.45;margin-bottom:8px}
  #kbBox textarea{flex:1;min-height:0;resize:none;background:rgba(8,22,34,.7);border:1px solid rgba(70,200,255,.22);
    color:var(--text,#dff);font-family:inherit;font-size:13px;line-height:1.5;padding:10px;outline:none}
  #kbBox textarea:focus{border-color:rgba(70,200,255,.5)}
  #kbBox .row{display:flex;align-items:center;gap:10px;margin-top:10px}
  #kbBox .row .st{flex:1;font-size:11.5px;color:var(--muted,#7fa3b6)}
  #kbBox .row .st.ok{color:#8fe39a}
  #kbBox .row .st.err{color:#ff9b7a}
  #kbBox .kb{background:rgba(70,200,255,.1);border:1px solid rgba(70,200,255,.4);color:var(--accent,#46c8ff);
    padding:7px 16px;cursor:pointer;font-size:12.5px}
  #kbBox .kb:hover{background:rgba(70,200,255,.2)}
  #kbBox .kb[disabled]{opacity:.45;cursor:default}
  #kbBox .files{flex:1;min-height:0;overflow-y:auto;border:1px dashed rgba(70,200,255,.25);padding:6px}
  #kbBox .files.drag{border-color:var(--accent,#46c8ff);background:rgba(70,200,255,.06)}
  #kbBox .fr{display:flex;align-items:center;gap:10px;padding:7px 8px;border-bottom:1px solid rgba(70,200,255,.07)}
  #kbBox .fr .fn{flex:1;min-width:0;font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #kbBox .fr .fs{font-size:11px;color:var(--muted,#7fa3b6);flex:none}
  #kbBox .fr .fd{background:none;border:none;color:var(--muted,#7fa3b6);cursor:pointer;font-size:15px}
  #kbBox .fr .fd:hover{color:#ff9b7a}
  #kbBox .empty{font-size:12px;color:var(--muted,#7fa3b6);padding:24px 10px;text-align:center;line-height:1.6}
  `;
  document.head.appendChild(css);

  const wrap = document.createElement("div");
  wrap.id = "kbWrap"; wrap.hidden = true;
  wrap.innerHTML = `
  <div id="kbBox" role="dialog" aria-label="База проекта">
    <div class="kh"><span class="tt">Проект<b></b></span><button class="kx" type="button" title="Закрыть (Esc)">×</button></div>
    <div class="tabs">
      <button class="tab on" type="button" data-t="instructions">Инструкции</button>
      <button class="tab" type="button" data-t="memory">Память</button>
      <button class="tab" type="button" data-t="files">Файлы</button>
    </div>
    <div class="pane" data-p="instructions">
      <div class="hint">Как Джарвису вести себя в этом проекте: роль, стиль, правила, что учитывать. Действует в каждом чате проекта.</div>
      <textarea data-k="instructions" placeholder="Например: Ты помогаешь с проектом капы от храпа. Отвечай коротко, с цифрами. Материалы печатаем на…"></textarea>
      <div class="row"><span class="st"></span><button class="kb" type="button" data-save="instructions">Сохранить</button></div>
    </div>
    <div class="pane" data-p="memory" hidden>
      <div class="hint">Факты, которые Джарвис должен помнить в этом проекте: решения, размеры, имена, договорённости. По одному на строку.</div>
      <textarea data-k="memory" placeholder="- Коннекторы печатаем из эластичной смолы&#10;- Шаг регулировки — 1 мм"></textarea>
      <div class="row"><span class="st"></span><button class="kb" type="button" data-save="memory">Сохранить</button></div>
    </div>
    <div class="pane" data-p="files" hidden>
      <div class="hint lim"></div>
      <div class="files"></div>
      <div class="row"><span class="st"></span><input type="file" multiple hidden
        accept=".pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.json,.yaml,.yml,.htm,.html">
        <button class="kb" type="button" data-up>Загрузить файлы</button></div>
    </div>
  </div>`;
  document.body.appendChild(wrap);
  const box = wrap.querySelector("#kbBox"), Q = (s) => box.querySelector(s);
  let PID = "", dirty = {};

  const esc = (t) => String(t || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const kb = (n) => n < 1024 ? n + " Б" : n < 1048576 ? Math.round(n / 1024) + " КБ" : (n / 1048576).toFixed(1) + " МБ";
  function status(pane, text, cls) {
    const s = Q('.pane[data-p="' + pane + '"] .st');
    s.textContent = text || ""; s.className = "st" + (cls ? " " + cls : "");
  }
  async function j(url, body) {
    const r = await fetch(url, body === undefined ? { cache: "no-store" } :
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || ("ошибка " + r.status));
    return d;
  }

  function tab(t) {
    box.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.t === t));
    box.querySelectorAll(".pane").forEach((p) => { p.hidden = p.dataset.p !== t; });
  }
  box.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => tab(b.dataset.t)));

  function renderFiles(files, lim) {
    Q(".lim").textContent = "PDF, Word, Excel, PowerPoint, TXT, MD, CSV — до 30 МБ. Джарвис берёт в разговор до " +
      (lim ? lim.files : 12) + " файлов, из каждого до " + (lim ? lim.per_file : 6000).toLocaleString("ru") +
      " символов, всего до " + (lim ? lim.total : 22000).toLocaleString("ru") + ". Можно перетащить файлы сюда.";
    const list = Q(".files");
    if (!files.length) { list.innerHTML = '<div class="empty">Файлов пока нет.<br>Перетащите сюда ТЗ, инструкции, прайсы, статьи…</div>'; return; }
    list.innerHTML = files.map((f) => '<div class="fr"><span class="fn" title="' + esc(f.name) + '">' + esc(f.name) +
      '</span><span class="fs">' + kb(f.size) + '</span><button class="fd" type="button" data-del="' + esc(f.name) +
      '" title="Удалить из проекта">×</button></div>').join("");
  }

  async function load() {
    const d = await j("/api/projects/kb?id=" + encodeURIComponent(PID));
    Q('textarea[data-k="instructions"]').value = d.instructions || "";
    Q('textarea[data-k="memory"]').value = d.memory || "";
    dirty = {};
    renderFiles(d.files || [], d.limits);
  }

  box.querySelectorAll("textarea").forEach((t) => t.addEventListener("input", () => {
    dirty[t.dataset.k] = true; status(t.dataset.k, "Не сохранено");
  }));
  box.querySelectorAll("[data-save]").forEach((b) => b.addEventListener("click", async () => {
    const k = b.dataset.save;
    b.disabled = true;
    try {
      await j("/api/projects/kb/text", { id: PID, kind: k, text: Q('textarea[data-k="' + k + '"]').value });
      dirty[k] = false; status(k, "Сохранено — действует в новых сообщениях этого проекта", "ok");
    } catch (e) { status(k, "Не сохранилось: " + e.message, "err"); }
    b.disabled = false;
  }));

  async function upload(list) {
    const files = Array.from(list || []);
    if (!files.length) return;
    const btn = Q("[data-up]"); btn.disabled = true;
    const done = [], bad = [];
    for (const f of files) {
      status("files", "Загружаю «" + f.name + "»…");
      try {
        const r = await fetch("/api/projects/kb/upload?id=" + encodeURIComponent(PID), {
          method: "POST", headers: { "X-Filename": encodeURIComponent(f.name) }, body: f });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || ("ошибка " + r.status));
        done.push(f.name + (d.note || ""));
      } catch (e) { bad.push(f.name + ": " + e.message); }
    }
    btn.disabled = false;
    await load().catch(() => { });
    if (bad.length) status("files", "Не загрузились: " + bad.join("; "), "err");
    else status("files", "Загружено: " + done.join(", "), "ok");
  }
  const inp = Q('input[type="file"]');
  Q("[data-up]").addEventListener("click", () => inp.click());
  inp.addEventListener("change", () => { upload(inp.files); inp.value = ""; });
  const drop = Q(".files");
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("drag"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("drag")));
  drop.addEventListener("drop", (e) => { e.preventDefault(); upload(e.dataTransfer.files); });
  drop.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-del]");
    if (!b) return;
    if (!window.confirm("Удалить «" + b.dataset.del + "» из проекта? Файл уйдёт в Корзину.")) return;
    try { await j("/api/projects/kb/delete", { id: PID, name: b.dataset.del }); await load(); status("files", "Удалено", "ok"); }
    catch (err) { status("files", "Не удалилось: " + err.message, "err"); }
  });

  function close() {
    if ((dirty.instructions || dirty.memory) && !window.confirm("Есть несохранённые изменения. Закрыть без сохранения?")) return;
    wrap.hidden = true;
  }
  Q(".kx").addEventListener("click", close);
  wrap.addEventListener("mousedown", (e) => { if (e.target === wrap) close(); });
  box.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape") close(); });
  ["keyup", "keypress"].forEach((n) => box.addEventListener(n, (e) => e.stopPropagation()));

  window.JKB = {
    open: async function (id, name, which) {
      PID = id;
      Q(".kh b").textContent = name || "";
      ["instructions", "memory", "files"].forEach((p) => status(p, ""));
      tab(which || "instructions");
      wrap.hidden = false;
      try { await load(); } catch (e) { status("instructions", "Не открылось: " + e.message, "err"); }
    },
  };
})();
