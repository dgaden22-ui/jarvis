/* Заметки в окне Джарвиса с галочкой «выполнено» и архивом (10.12.2026) — как во вкладке «Заметки» на телефоне.
   Те же данные: «Документы\Заметки Джарвиса.txt» (активные) и data/notes_archive.json (архив), API — /api/notes/*
   (plugins/notes_tab.py). Подменяет renderNotes() из index.html; без умения notes_tab работает старый вид. */
(function () {
  "use strict";
  if (typeof renderNotes !== "function" || !document.getElementById("noteList")) return;
  const old = renderNotes;
  const S = { archive: false, items: null, arch: null, at: 0, busy: false, gone: new Set() };

  const css = document.createElement("style");
  css.textContent =
    ".note .ck{width:15px;height:15px;flex:none;border:1.5px solid #46c8ff;border-radius:4px;margin-right:7px;cursor:pointer;" +
    "display:inline-flex;align-items:center;justify-content:center;font-size:11px;color:#5dffb0;background:none;padding:0}" +
    ".note .ck:hover{background:rgba(70,200,255,.15)}" +
    ".note.done .tx{text-decoration:line-through;color:#7fa3b6}" +
    ".note.fade{opacity:.35;transition:opacity .25s}" +
    ".note .tx{cursor:text}" +
    "#notesArch{margin-left:auto;background:none;border:1px solid rgba(70,200,255,.35);color:#7fa3b6;border-radius:9px;" +
    "font-size:10px;padding:1px 7px;cursor:pointer}#notesArch.on{color:#fff;border-color:#46c8ff;background:rgba(70,200,255,.15)}" +
    ".note .x2{background:none;border:none;color:#7fa3b6;cursor:pointer;font-size:13px;padding:0 3px}.note .x2:hover{color:#fff}";
  document.head.appendChild(css);

  const h3 = document.querySelector("#notesBox h3");
  const btn = document.createElement("button");
  btn.id = "notesArch"; btn.type = "button"; btn.textContent = "Архив"; btn.title = "Выполненные заметки";
  if (h3) { h3.style.display = "flex"; h3.style.alignItems = "center"; h3.style.gap = "6px"; h3.append(btn); }
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    S.sig = ""; S.archive = !S.archive; btn.classList.toggle("on", S.archive);
    const f = document.getElementById("noteForm"); if (f) f.style.display = S.archive ? "none" : "";
    load(true);
  });

  async function api(op, body) {
    const r = await fetch("/api/notes/" + op, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const j = await r.json();
    if (j && j.ok === false && j.error) throw new Error(j.error);
    return j;
  }

  async function load(force) {
    if (S.busy) return;
    if (!force && Date.now() - S.at < 2500 && (S.archive ? S.arch : S.items)) return draw();
    S.busy = true;
    try {
      const j = await api("list", { archive: S.archive });
      if (S.archive) S.arch = j.items || []; else S.items = j.items || [];
      S.at = Date.now();
      draw();
    } catch (e) {
      S.err = String(e && e.message || e);
      console.warn("[заметки]", S.err);
      if (!S.items) { S.sig = ""; old(); note("⚠ Заметки с галочками недоступны: " + S.err); }
    } finally { S.busy = false; }
  }

  function note(t) {
    const list = document.getElementById("noteList"); if (!list) return;
    const d = el("div", "empty2", t); d.style.color = "#ffb86b"; list.prepend(d);
  }

  function short(w) {
    if (!w) return "";
    const [d, t] = String(w).split(" ");
    return d === new Date().toLocaleDateString("ru-RU") ? (t || "") : d;
  }

  function draw() {
    const list = document.getElementById("noteList"); if (!list) return;
    const items = (S.archive ? S.arch : S.items) || [];
    const sig = (S.archive ? "a" : "n") + JSON.stringify(items);
    if (sig === S.sig && list.querySelector(".ck, .empty2")) return;   // ничего не поменялось — не трогаем (клик не теряется)
    S.sig = sig;
    if (!S.archive) document.getElementById("notesCnt").textContent = items.length ? items.length : "";
    list.innerHTML = "";
    if (!items.length) {
      list.append(el("div", "empty2", S.archive ? "Архив пуст. Сюда уходят заметки, отмеченные галочкой."
        : "Пусто. Скажите: «Джарвис, запиши: …»"));
      return;
    }
    for (const n of items) {
      const key = n.i + "|" + n.text;
      if (!S.archive && S.gone.has(key)) continue;
      const row = el("div", "row note" + (S.archive ? " done" : ""));
      const ck = el("button", "ck", S.archive ? "✓" : "");
      ck.type = "button"; ck.title = S.archive ? "Вернуть в заметки" : "Выполнено — в архив";
      ck.addEventListener("click", async (ev) => {
        ev.preventDefault(); ev.stopPropagation();
        row.classList.add("fade");
        try {
          if (S.archive) await api("restore", { id: n.id });
          else { S.gone.add(key); await api("done", { i: n.i, text: n.text }); }
        } catch (e) { S.gone.delete(key); row.classList.remove("fade"); note("⚠ Не отметилось: " + (e && e.message || e)); return; }
        S.sig = ""; await load(true); S.gone.clear();
      });
      const tx = el("span", "tx", n.text);
      tx.title = S.archive ? ("выполнено " + (n.done_s || "")) : "Двойной щелчок — изменить";
      if (!S.archive) tx.addEventListener("dblclick", async () => {
        const v = prompt("Заметка", n.text);
        if (v == null || !v.trim() || v.trim() === n.text) return;
        try { await api("edit", { i: n.i, text: n.text, new: v.trim() }); } catch (_) {}
        load(true);
      });
      const when = el("span", "when", S.archive ? short(n.done_s) : short(n.when));
      const x = el("button", "x2", "×"); x.title = "Удалить совсем";
      x.addEventListener("click", async () => {
        row.classList.add("fade");
        try { await api("del", S.archive ? { id: n.id } : { i: n.i, text: n.text }); } catch (_) {}
        load(true);
      });
      row.append(ck, tx, when, x); list.append(row);
    }
  }

  // index.html вызывает renderNotes() после каждого обновления сводки
  renderNotes = function () { load(Date.now() - S.at > 1000); };
  load(true);
})();
