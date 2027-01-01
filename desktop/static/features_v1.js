// Окно Джарвиса, 23.11.2026: «Скиллы» (кнопка в шапке) и карточка «Черновик приёма» (диктовка после приёма).
// Сервер: /api/skills…, /api/dictation…, /api/features/engine (server.py). Удалить — строку <script src="/static/features_v1.js">.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
    .then(async (r) => { const j = await r.json().catch(() => ({})); if (!r.ok && !j.error) j.error = "ошибка " + r.status; return j; })
    .catch(() => ({ error: "нет связи с Джарвисом" }));
  const get = (url) => fetch(url).then((r) => r.json()).catch(() => null);

  const css = `
  .jfBack{position:fixed;inset:0;z-index:320;background:rgba(0,6,12,.55);display:flex;align-items:center;justify-content:center}
  .jfDlg{width:min(760px,calc(100vw - 40px));max-height:calc(100vh - 80px);display:flex;flex-direction:column;background:#071624;
    border:1px solid rgba(70,200,255,.4);border-radius:10px;box-shadow:0 20px 60px rgba(0,0,0,.7);color:#e6f8ff;font-size:12.5px}
  .jfDlg .hd{display:flex;align-items:center;gap:10px;padding:12px 16px 8px}
  .jfDlg .hd h4{margin:0;flex:1;font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:var(--accent);font-weight:500}
  .jfDlg .bd{overflow:auto;padding:0 16px 10px;flex:1}
  .jfDlg .ft{display:flex;gap:8px;align-items:center;padding:10px 16px 14px;border-top:1px solid rgba(70,200,255,.12)}
  .jfDlg .ft .sp{flex:1}
  .jfDlg button{font:inherit;font-size:12px;border-radius:6px;padding:6px 12px;cursor:pointer;border:1px solid rgba(70,200,255,.3);background:none;color:#cfefff}
  .jfDlg button:hover{border-color:var(--accent)}
  .jfDlg button.ok{background:var(--accent);color:#04121c;border-color:var(--accent);font-weight:500}
  .jfDlg button.del{color:#ff9d8a;border-color:rgba(255,120,100,.35)}
  .jfDlg button:disabled{opacity:.5;cursor:default}
  .jfDlg textarea{width:100%;box-sizing:border-box;min-height:300px;background:rgba(70,200,255,.05);border:1px solid rgba(70,200,255,.25);
    border-radius:6px;color:#e6f8ff;font:13px/1.45 inherit;font-family:inherit;padding:10px 12px;resize:vertical;outline:none}
  .jfDlg textarea:focus{border-color:var(--accent)}
  .jfDlg select{background:#071624;border:1px solid rgba(70,200,255,.3);border-radius:6px;color:#cfefff;font:inherit;padding:4px 6px}
  .jfDlg .note{color:#7fa3b6;font-size:11.5px;margin:6px 0}
  .jfDlg .warn{color:#ffcf9b;font-size:12px;margin:6px 0;white-space:pre-wrap}
  .jfDlg .msg{color:#5dffb0;font-size:12px;white-space:pre-wrap}
  .jfDlg .msg.err{color:#ffb38a}
  .jfSk{display:flex;align-items:flex-start;gap:10px;padding:9px 6px;border-bottom:1px solid rgba(70,200,255,.08);cursor:pointer;border-radius:5px}
  .jfSk:hover{background:rgba(70,200,255,.06)}
  .jfSk .t{flex:1}.jfSk .t b{display:block;font-weight:500;font-size:13px}.jfSk .t small{color:#7fa3b6;font-size:11.5px}
  .jfSk.off{opacity:.5}
  .jfSw{flex:none;width:34px;height:18px;border-radius:9px;background:rgba(70,200,255,.15);position:relative;margin-top:2px;border:1px solid rgba(70,200,255,.3)}
  .jfSw::after{content:"";position:absolute;top:2px;left:2px;width:12px;height:12px;border-radius:50%;background:#7fa3b6;transition:left .15s}
  .jfSw.on{background:rgba(70,200,255,.45)}.jfSw.on::after{left:18px;background:#e6f8ff}
  .jfMeta{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 8px}
  .jfMeta span{background:rgba(70,200,255,.08);border:1px solid rgba(70,200,255,.18);border-radius:12px;padding:3px 10px;font-size:11.5px;color:#cfefff}
  #jfSkBtn{margin:0 0 0 6px;border-radius:16px;font-size:11.5px;padding:4px 10px;cursor:pointer;background:rgba(70,200,255,.06);
    border:1px solid rgba(70,200,255,.25);color:#cfefff;font-family:inherit;pointer-events:auto}
  #jfSkBtn:hover{border-color:var(--accent);background:rgba(70,200,255,.14)}
  `;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);

  function dialog(title, onClose) {
    const back = mk("div", "jfBack"), dlg = mk("div", "jfDlg");
    const hd = mk("div", "hd"); hd.append(mk("h4", "", title));
    const x = mk("button", "", "✕"); x.title = "Закрыть"; hd.append(x);
    const bd = mk("div", "bd"), ft = mk("div", "ft");
    dlg.append(hd, bd, ft); back.append(dlg); document.body.append(back);
    const close = () => { back.remove(); if (onClose) onClose(); };
    x.onclick = close;
    back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
    dlg.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape") close(); });
    ["keyup", "keypress"].forEach((n) => dlg.addEventListener(n, (e) => e.stopPropagation()));
    return { back, dlg, hd, bd, ft, close };
  }

  // ================================================================ СКИЛЛЫ
  const btn = mk("button", "", "Скиллы"); btn.id = "jfSkBtn"; btn.type = "button"; btn.title = "Скиллы — инструкции «как делать» для всех агентов";
  function placeBtn() {
    const after = $("brBtn") || $("phoneBtn");
    if (after && after.parentNode) { if (btn.previousSibling !== after) after.after(btn); }
    else if (!btn.parentNode) { const h = document.querySelector("header"); if (h) h.appendChild(btn); }
  }
  placeBtn(); setTimeout(placeBtn, 1600); setTimeout(placeBtn, 4000);
  btn.addEventListener("click", () => openSkills());

  let skOpen = null;
  async function openSkills() {
    if (skOpen) skOpen.close();
    const D = dialog("Скиллы", () => { skOpen = null; });
    skOpen = D;
    const j = await get("/api/skills") || { items: [] };
    D.bd.append(mk("div", "note", "Инструкции «как делать» определённую работу. Их видят мозг Джарвиса и все агенты (DeepSeek и Claude). " +
      "Голосом: «Джарвис, запомни, как мы отвечаем на отзывы: …», «добавь в скилл дневника, что…»."));
    if (!j.items.length) D.bd.append(mk("div", "note", "Скиллов пока нет."));
    j.items.forEach((it) => {
      const row = mk("div", "jfSk" + (it.on ? "" : " off"));
      const sw = mk("div", "jfSw" + (it.on ? " on" : "")); sw.title = it.on ? "Включён — щёлкните, чтобы выключить" : "Выключен";
      const t = mk("div", "t"); t.append(mk("b", "", it.title), mk("small", "", it.description));
      row.append(sw, t);
      sw.onclick = async (e) => { e.stopPropagation(); await post("/api/skills/toggle", { name: it.name, on: !it.on }); openSkills(); };
      row.onclick = () => editSkill(it.name);
      D.bd.append(row);
    });
    const add = mk("button", "ok", "＋ Новый скилл"); add.onclick = () => editSkill(null);
    D.ft.append(add, mk("span", "sp"));
    if (j.pending) editPending(j.pending);
  }

  const TEMPLATE = "---\nname: imya-skilla\ndescription: Когда применять — одной строкой (по ней агенты выбирают скилл).\ntitle: Название\n---\n\n" +
    "Что делать, по шагам:\n1. …\n2. …\n\nПравила и стиль:\n- …\n\nПример результата:\n…\n";

  async function editSkill(name) {
    const s = name ? await get("/api/skills/get?name=" + encodeURIComponent(name)) : null;
    const D = dialog(s ? "Скилл: " + s.title : "Новый скилл", () => { if (skOpen && !document.body.contains(skOpen.back)) openSkills(); });
    const ta = mk("textarea"); ta.value = s ? s.text : TEMPLATE; ta.spellcheck = true;
    const msg = mk("div", "msg");
    D.bd.append(mk("div", "note", "Шапка между «---»: name — латиницей, description — когда применять, title — название. Ниже — сама инструкция."), ta, msg);
    const save = mk("button", "ok", "Сохранить"), del = mk("button", "del", "Удалить");
    save.onclick = async () => {
      save.disabled = true;
      const r = await post("/api/skills/save", { name: s ? s.name : "", text: ta.value });
      save.disabled = false;
      if (r.error) { msg.className = "msg err"; msg.textContent = r.error; return; }
      D.close(); openSkills();
    };
    let sure = false;
    del.onclick = async () => {
      if (!sure) { sure = true; del.textContent = "Точно удалить?"; return; }
      await post("/api/skills/delete", { name: s.name }); D.close(); openSkills();
    };
    if (s) {
      const files = (s.files || []).filter((f) => /\.md$/.test(f));
      const box = mk("div", "");
      box.append(mk("div", "note", files.length ? "Файлы скилла (шаблоны) — щёлкните, чтобы открыть:" : "Файлов у скилла нет."));
      files.forEach((f) => {
        const r = mk("div", "jfSk"); const t = mk("div", "t");
        t.append(mk("b", "", f.replace(/^templates\//, "")), mk("small", "", f.startsWith("templates/") ? "шаблон" : "файл"));
        r.append(t); r.onclick = () => editFile(s.name, f); box.append(r);
      });
      const addF = mk("button", "", "＋ Новый шаблон");
      addF.onclick = () => newFile(s.name);
      box.append(addF);
      D.bd.append(box);
      D.ft.append(del);
    }
    D.ft.append(mk("span", "sp"), save);
    setTimeout(() => ta.focus(), 50);
  }

  const TPL_NEW = "---\ntitle: Название процедуры\nkeywords: слова, по которым Джарвис узнает эту процедуру в диктовке\n---\n\n" +
    "Жалобы: …\nОбъективно: …\nПроведено: …\nРекомендации: …\nСледующий визит: …\n";

  function newFile(skill) {
    const D = dialog("Новый шаблон");
    const nm = mk("input"); nm.placeholder = "имя файла латиницей, например snyatie-retejnera";
    nm.style.cssText = "width:100%;box-sizing:border-box;margin-bottom:8px;background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.3);border-radius:6px;color:#e6f8ff;font:inherit;padding:6px 8px";
    const ta = mk("textarea"); ta.value = TPL_NEW;
    const msg = mk("div", "msg");
    D.bd.append(mk("div", "note", "Шаблон — ваша стандартная запись. При диктовке Джарвис меняет только продиктованное, остальное оставляет как здесь. «…» — то, что надо продиктовать."), nm, ta, msg);
    const save = mk("button", "ok", "Сохранить");
    save.onclick = async () => {
      const n = nm.value.trim().toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "");
      if (!n) { msg.className = "msg err"; msg.textContent = "Укажите имя файла латиницей."; return; }
      const r = await post("/api/skills/file", { name: skill, file: "templates/" + n + ".md", text: ta.value });
      if (r.error) { msg.className = "msg err"; msg.textContent = r.error; return; }
      D.close();
    };
    D.ft.append(mk("span", "sp"), save);
    setTimeout(() => nm.focus(), 50);
  }

  async function editFile(skill, file) {
    const j = await get("/api/skills/file?name=" + encodeURIComponent(skill) + "&file=" + encodeURIComponent(file));
    const D = dialog("Шаблон: " + file.replace(/^templates\//, ""));
    const ta = mk("textarea"); ta.value = (j && j.text) || "";
    const msg = mk("div", "msg");
    D.bd.append(mk("div", "note", "Всё, что вы не продиктуете, Джарвис возьмёт отсюда дословно. «…» — места, которые нужно продиктовать."), ta, msg);
    const save = mk("button", "ok", "Сохранить");
    save.onclick = async () => {
      const r = await post("/api/skills/file", { name: skill, file: file, text: ta.value });
      if (r.error) { msg.className = "msg err"; msg.textContent = r.error; return; }
      msg.className = "msg"; msg.textContent = "Сохранено."; setTimeout(() => D.close(), 700);
    };
    D.ft.append(mk("span", "sp"), save);
  }

  let pendingShown = "";
  function editPending(p) {
    pendingShown = p.name + p.t;
    const D = dialog((p.kind === "file" ? (p.new ? "Новый файл" : "Изменённый файл") + " «" + (p.rel || "") + "»"
      : (p.new ? "Новый скилл" : "Изменённый скилл")) + " — черновик от Джарвиса");
    const ta = mk("textarea"); ta.value = p.text;
    const msg = mk("div", "msg");
    D.bd.append(mk("div", "note", "Проверьте и при необходимости поправьте. Сохранить можно здесь или голосом: «да»."), ta, msg);
    const no = mk("button", "", "Не сохранять"), yes = mk("button", "ok", "Сохранить");
    no.onclick = async () => { await post("/api/skills/pending", { yes: false }); D.close(); };
    yes.onclick = async () => {
      const r = await post("/api/skills/pending", { yes: true, text: ta.value });
      if (r.error) { msg.className = "msg err"; msg.textContent = r.error; return; }
      D.close(); if (skOpen) openSkills();
    };
    D.ft.append(no, mk("span", "sp"), yes);
  }

  // ================================================================ ЧЕРНОВИК ПРИЁМА
  let dShown = "", dDlg = null;
  function openDraft(j) {
    const d = j.draft;
    if (dDlg) dDlg.close();
    const D = dialog("Черновик приёма", () => { dDlg = null; });
    dDlg = D; dShown = String(d.t);
    const meta = mk("div", "jfMeta");
    meta.append(mk("span", "", "Пациент: " + (d.patient_name || d.patient || "не назван")));
    if (d.visit) meta.append(mk("span", "", "Приём в 1С: " + d.visit.date));
    if ((d.teeth || []).length) meta.append(mk("span", "", "Зубы: " + d.teeth.join(", ")));
    meta.append(mk("span", "", d.kind || "дневник"));
    D.bd.append(meta);
    if ((j.templates || []).length) {
      const row = mk("div", "jfMeta");
      const sel = mk("select"); sel.title = "Шаблон карты: смените — Джарвис переоформит ту же диктовку";
      const o0 = mk("option", "", "Без шаблона"); o0.value = "-"; sel.append(o0);
      j.templates.forEach((t) => { const o = mk("option", "", "Шаблон: " + t.title); o.value = t.id; sel.append(o); });
      sel.value = d.template || "-";
      sel.onchange = async () => {
        msg.className = "msg"; msg.textContent = "Переоформляю по шаблону…"; sel.disabled = true; ta.disabled = true;
        const r = await post("/api/dictation/template", { id: sel.value });
        if (r.error) { msg.className = "msg err"; msg.textContent = r.error; sel.disabled = false; ta.disabled = false; }
      };
      row.append(sel); D.bd.append(row);
    }
    if (d.locate_error) D.bd.append(mk("div", "warn", "1С: " + d.locate_error));
    if ((d.questions || []).length) D.bd.append(mk("div", "warn", "Уточнить: " + d.questions.join("; ")));
    const ta = mk("textarea"); ta.value = d.text;
    const msg = mk("div", "msg");
    D.bd.append(ta, mk("div", "note", "Можно править здесь или голосом: «поменяй пломбу на Estelite A3». Исходная диктовка: «" + (d.raw || "").slice(0, 300) + "»"), msg);
    let tT = 0;
    ta.addEventListener("input", () => { clearTimeout(tT); tT = setTimeout(() => post("/api/dictation/update", { text: ta.value }), 600); });
    const eng = mk("select"); eng.title = "Какой ИИ оформляет черновики";
    (j.engines || []).forEach((x) => { const o = mk("option", "", "ИИ: " + x.name); o.value = x.id; eng.append(o); });
    eng.value = j.engine || "deepseek";
    eng.onchange = () => post("/api/features/engine", { engine: eng.value });
    const cancel = mk("button", "del", "Выбросить"), copy = mk("button", "", "Копировать"), save = mk("button", "ok", "Сохранить в 1С");
    cancel.onclick = async () => { await post("/api/dictation/cancel"); D.close(); };
    copy.onclick = () => { try { navigator.clipboard.writeText(ta.value); msg.className = "msg"; msg.textContent = "Скопировано."; } catch (_) { } };
    save.onclick = async () => {
      save.disabled = true; save.textContent = "Записываю…";
      const r = await post("/api/dictation/save", { text: ta.value });
      save.disabled = false; save.textContent = "Сохранить в 1С";
      msg.className = "msg" + (r.error || /не |нет /i.test(r.say || "") ? " err" : "");
      msg.textContent = r.error || r.say || "";
      if (r.say && /^Записал/.test(r.say)) setTimeout(() => D.close(), 2500);
    };
    D.ft.append(eng, mk("span", "sp"), cancel, copy, save);
  }

  async function poll() {
    try {
      const j = await get("/api/dictation");
      if (j && j.draft && !j.draft.saved && String(j.draft.t) !== dShown) openDraft(j);
      if (j && !j.draft && dDlg) { dDlg.close(); dShown = ""; }
      const s = await get("/api/skills");
      if (s && s.pending && pendingShown !== s.pending.name + s.pending.t) editPending(s.pending);
    } catch (_) { }
    setTimeout(poll, 2500);
  }
  setTimeout(poll, 1500);
})();
