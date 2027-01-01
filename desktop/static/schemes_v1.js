// Схема работы агентов (16.12.2026): рядом с «Мозг» и «Агент» — выпадающее меню «Схема» с ролями выбранной схемы.
// Вид — как у остальных меню шапки (классы .hdd/.ddBtn/.ddMenu из ui_v2.js).
// Данные — DASH.schemes (server._schemes_state → agent_schemes.state()), смена — /api/control agent_scheme(_role).
(function () {
  const css = document.createElement("style");
  css.textContent = `
  #schSel .ddBtn{text-transform:uppercase;letter-spacing:1.38px;font-family:inherit}
  #schSel .ddMenu .seg button{background:none;font-family:inherit;cursor:pointer}
  #schSel .ddMenu .seg button:hover{background:rgba(70,200,255,.1)}
  #schSel .ddMenu .seg button.on{background:var(--accent);color:#04121c}
  #schSel .ddMenu{min-width:330px;max-width:380px;display:none;position:absolute;top:calc(100% + 6px);left:0;z-index:80;
    padding:8px;background:#071624;border:1px solid rgba(70,200,255,.35);border-radius:8px}
  #schSel.open .ddMenu{display:block}
  #schRoles{display:flex;flex-direction:column;gap:6px;margin:2px 6px 4px}
  #schRoles label{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:12px;color:#cfefff}
  #schRoles select{background:#0b1f30;color:#e6f8ff;border:1px solid rgba(70,200,255,.35);border-radius:5px;
    font:inherit;padding:3px 6px;cursor:pointer;min-width:190px}
  #schSel .hint{font-size:10.5px;color:var(--muted);margin:8px 6px 2px;line-height:1.35}`;
  document.head.appendChild(css);

  const TIPS = {
    auto: "Джарвис сам выбирает схему по задаче и говорит, какую выбрал",
    single: "Задачу делает один агент (движок — меню «Агент»)",
    review: "Исполнитель делает, Проверяющий смотрит глазами заказчика, Исполнитель дорабатывает",
    plan: "Сильная модель пишет план и в конце принимает работу, другая (дешевле) делает шаги",
    parts: "Бригадир делит задачу на части, Работники делают их одновременно, Бригадир собирает",
    variants: "Два агента делают одно и то же независимо — вы выбираете лучший",
  };

  function build() {
    const ag = document.getElementById("agSel");
    const have = document.getElementById("schSel");
    if (have) {
      // шапку перестраивает ui_v2.js (переносит «Мозг» и «Агент» в #hbar) — держим «Схему» сразу за «Агентом»
      if (ag && have.previousElementSibling !== ag) ag.after(have);
      return true;
    }
    if (!ag) return false;
    const box = document.createElement("div");
    box.id = "schSel"; box.className = "hdd";
    box.setAttribute("role", "group"); box.setAttribute("aria-label", "Как работают агенты");
    box.innerHTML =
      '<button type="button" class="ddBtn" title="Как работают агенты: один, с проверкой, план + исполнение, по частям, два варианта">' +
      '<span class="k">Схема:</span><span class="v" id="schV">—</span><span class="car">▾</span></button>' +
      '<div class="ddMenu"><div class="sec">Как работают агенты</div><div class="seg" id="schSeg"></div>' +
      '<div class="sec" id="schRolesSec">Кто что делает</div><div id="schRoles"></div>' +
      '<div class="hint">На одну задачу можно сказать словами: «с проверкой», «сначала план», «по частям», «два варианта», «проверяет DeepSeek».</div></div>';
    ag.after(box);
    box.querySelector(".ddBtn").addEventListener("click", (ev) => {
      ev.stopPropagation();
      const open = !box.classList.contains("open");
      document.querySelectorAll("#hbar .hdd.open").forEach((x) => x.classList.remove("open"));
      box.classList.toggle("open", open);
    });
    box.querySelector(".ddMenu").addEventListener("click", (ev) => ev.stopPropagation());
    document.addEventListener("click", () => box.classList.remove("open"));
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") box.classList.remove("open"); });
    return true;
  }

  async function ctl(action, arg) {
    try {
      const j = await (await fetch("/api/control", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, arg }) })).json();
      if (j && j.schemes) { try { if (typeof DASH !== "undefined" && DASH) DASH.schemes = j.schemes; } catch (_) {} }
      render(j && j.schemes);
    } catch (_) {}
  }

  function render(st) {
    st = st || (typeof DASH !== "undefined" && DASH && DASH.schemes);
    if (!st || !st.schemes || !build()) return;
    const seg = document.getElementById("schSeg");
    const sig = Object.keys(st.schemes).join(",");
    if (seg.dataset.sig !== sig) {
      seg.innerHTML = "";
      for (const [k, title] of Object.entries(st.schemes)) {
        const b = document.createElement("button");
        b.type = "button"; b.dataset.sch = k;
        b.textContent = title;
        const d = document.createElement("span"); d.className = "d"; d.textContent = TIPS[k] || ""; b.appendChild(d);
        b.addEventListener("click", () => ctl("agent_scheme", k));
        seg.appendChild(b);
      }
      seg.dataset.sig = sig;
    }
    seg.querySelectorAll("[data-sch]").forEach((x) => x.classList.toggle("on", x.dataset.sch === st.scheme));
    document.getElementById("schV").textContent = st.schemes[st.scheme] || st.scheme;
    const roles = document.getElementById("schRoles");
    const names = (st.role_names || {})[st.scheme];
    document.getElementById("schRolesSec").hidden = !names;
    const rsig = st.scheme + JSON.stringify((st.roles || {})[st.scheme] || {});
    if (roles.dataset.sig !== rsig) {
      roles.innerHTML = "";
      if (names) {
        for (const [role, title] of Object.entries(names)) {
          const lab = document.createElement("label");
          lab.append(title);
          const sel = document.createElement("select");
          for (const [eng, et] of Object.entries(st.engines || {})) {
            const o = document.createElement("option"); o.value = eng; o.textContent = et; sel.appendChild(o);
          }
          sel.value = ((st.roles || {})[st.scheme] || {})[role] || "";
          sel.title = "Кто в этой схеме — " + title.toLowerCase();
          sel.addEventListener("change", () => ctl("agent_scheme_role", `${st.scheme}.${role}=${sel.value}`));
          lab.appendChild(sel);
          roles.appendChild(lab);
        }
      }
      roles.dataset.sig = rsig;
    }
  }

  if (typeof window.renderStatus === "function") {
    const orig = window.renderStatus;
    window.renderStatus = function () { orig.apply(this, arguments); render(); };
  }
  setInterval(() => render(), 4000);
  render();
})();
