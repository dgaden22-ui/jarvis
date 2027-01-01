/* Панель «Работа агента» (20.12.2026, просьба пользователь).
   Стоит на месте панели «Сегодня»: этапы задачи агента, выполненные зачёркнуты, текущий выделен,
   сколько идёт, какой агент работает (Claude / ChatGPT / DeepSeek, схемы из нескольких агентов),
   вопрос агента с кнопками ответа, кнопка «Остановить». Данные — GET /api/agent/live (agent.live()).
   Этапы агент пишет сам: Claude — TodoWrite/TaskCreate, ChatGPT — update_plan, DeepSeek — progress_plan.
   Оранжевая плашка в разговоре (#agentBox) теперь показывает одну строку «Этап 2 из 5 …» и только
   когда панели не видно. Откат: убрать подключение этого файла в index.html. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const panel = $("today");
  if (!panel) return;

  // ------------------------------------------------------------ разметка и стиль
  const css = document.createElement("style");
  css.textContent = `
  #today #ygSect,#today #tgSect{display:none!important}
  #today .awRem[hidden]{display:none}
  #awBody{padding:2px 6px 6px;font-size:12.5px;line-height:1.4;color:var(--text-2)}
  #awBody .awTop{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:2px 0 6px}
  #awBody .awDot{width:8px;height:8px;border-radius:50%;background:var(--faint);flex:none}
  #awBody .awDot.run{background:var(--hot);box-shadow:0 0 0 0 rgba(255,184,107,.6);animation:awPulse 1.6s infinite}
  #awBody .awDot.ok{background:var(--ok)} #awBody .awDot.bad{background:var(--danger)}
  @keyframes awPulse{0%{box-shadow:0 0 0 0 rgba(255,184,107,.55)}70%{box-shadow:0 0 0 7px rgba(255,184,107,0)}100%{box-shadow:0 0 0 0 rgba(255,184,107,0)}}
  #awBody .awState{font-size:11px;letter-spacing:.08em;color:var(--hot)}
  #awBody .awState.idle{color:var(--muted)}
  #awBody .awChip{font-size:10.5px;padding:1px 7px;border:1px solid var(--line-2);border-radius:10px;color:var(--text-2);white-space:nowrap}
  #awBody .awTime{margin-left:auto;font-variant-numeric:tabular-nums;color:var(--muted);font-size:11.5px}
  #awBody .awReq{color:var(--text-hi);font-size:13px;margin:0 0 8px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  #awBody .awBar{height:3px;background:var(--fill-2);border-radius:2px;overflow:hidden;margin:0 0 8px}
  #awBody .awBar i{display:block;height:100%;background:var(--hot);transition:width .4s}
  #awBody .awBar.done i{background:var(--ok)}
  #awBody .awCnt{font-size:10.5px;color:var(--muted);margin:-4px 0 6px}
  #awBody ul.awPlan{list-style:none;margin:0;padding:0}
  #awBody ul.awTl li{padding:1px 2px;font-size:12px}
  #awBody .awPlan li{display:flex;gap:8px;align-items:flex-start;padding:3px 2px}
  #awBody .awPlan .ic{flex:none;width:14px;height:14px;margin-top:2px;border-radius:50%;border:1.5px solid var(--dim);position:relative}
  #awBody .awPlan li.completed .ic{background:var(--ok);border-color:var(--ok)}
  #awBody .awPlan li.completed .ic::after{content:"";position:absolute;left:4px;top:1px;width:3px;height:7px;border:solid #02121d;border-width:0 2px 2px 0;transform:rotate(45deg)}
  #awBody .awPlan li.in_progress .ic{border-color:var(--hot);border-top-color:transparent;animation:awSpin 1s linear infinite}
  @keyframes awSpin{to{transform:rotate(360deg)}}
  #awBody .awPlan .tx{flex:1;min-width:0}
  #awBody .awPlan li.completed .tx{text-decoration:line-through;color:var(--dim)}
  #awBody .awPlan li.in_progress .tx{color:var(--text-hi);font-weight:600}
  #awBody .awPlan li.pending .tx{color:var(--muted)}
  #awBody .awPlan .act{display:block;font-weight:400;color:var(--hot);font-size:11.5px;margin-top:1px}
  #awBody .awPlan .du{flex:none;font-size:10.5px;color:var(--dim);font-variant-numeric:tabular-nums;margin-top:2px}
  #awBody .awRole{margin:6px 0 2px;padding:5px 6px;border:1px solid var(--line);border-radius:var(--r-s)}
  #awBody .awRole.run{border-color:rgba(255,184,107,.45);background:rgba(255,184,107,.05)}
  #awBody .awRole .rh{display:flex;gap:6px;align-items:center;font-size:12px}
  #awBody .awRole .rh b{color:var(--text-hi);font-weight:600;white-space:nowrap}
  #awBody .awRole .rh .en{color:var(--muted);font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
  #awBody .awRole .rh .du{margin-left:auto;font-size:10.5px;color:var(--dim);white-space:nowrap;flex:none}
  #awBody .awRole ul.awPlan{margin-top:4px}
  #awBody .awNow{margin:8px 0 0;padding:6px 8px;border-left:2px solid var(--hot);background:rgba(255,184,107,.06);font-size:12px}
  #awBody .awNow .l{font-size:10px;letter-spacing:.18em;text-transform:uppercase;color:var(--hot);margin-bottom:2px}
  #awBody .awNow .t{word-break:break-word}
  #awBody details.awRaw{margin-top:6px}
  #awBody details.awRaw summary{cursor:pointer;font-size:11px;color:var(--dim);list-style:none}
  #awBody details.awRaw summary::-webkit-details-marker{display:none}
  #awBody details.awRaw summary:hover{color:var(--accent)}
  #awBody details.awRaw pre{margin:4px 0 0;white-space:pre-wrap;word-break:break-all;font:11px/1.35 Consolas,monospace;color:var(--muted);max-height:140px;overflow:auto}
  #awBody .awQ{margin:8px 0;padding:8px;border:1px solid rgba(255,210,122,.5);border-radius:var(--r-s);background:rgba(255,210,122,.07)}
  #awBody .awQ .qt{color:var(--text-hi);margin-bottom:6px}
  #awBody .awQ button{display:block;width:100%;text-align:left;margin:3px 0;padding:5px 8px;font:inherit;font-size:12px;color:var(--text);background:var(--fill);border:1px solid var(--line-2);border-radius:var(--r-s);cursor:pointer}
  #awBody .awQ button:hover{background:var(--fill-2)}
  #awBody .awQ button.rec{border-color:var(--warn)}
  #awBody .awQ form{display:flex;gap:4px;margin-top:4px}
  #awBody .awQ input{flex:1;min-width:0;font:inherit;font-size:12px;padding:4px 6px;color:var(--text);background:rgba(0,0,0,.25);border:1px solid var(--line-2);border-radius:var(--r-s)}
  #awBody .awBtns{display:flex;gap:6px;margin-top:8px}
  #awBody .awStop{font:inherit;font-size:11px;padding:3px 10px;color:var(--danger-text);background:transparent;border:1px solid rgba(255,143,120,.45);border-radius:var(--r-s);cursor:pointer}
  #awBody .awStop:hover{background:rgba(255,143,120,.12)}
  #awBody .awRes{overflow-wrap:anywhere;margin-top:8px;font-size:12px;color:var(--text-2);white-space:pre-wrap;display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden}
  #awBody .awRes.open{display:block}
  #awBody .awMore{font-size:11px;color:var(--dim);cursor:pointer;margin-top:2px}
  #awBody .awMore:hover{color:var(--accent)}
  #awBody .awQueue{margin-top:8px;font-size:11.5px;color:var(--muted)}
  #awBody .awQueue div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #awBody .awEmpty{color:var(--muted);font-size:12px;padding:4px 2px}
  #awBody .awHint{color:var(--dim);font-size:11.5px;margin-top:6px}
  #agentBox.aw{pointer-events:auto;cursor:pointer}
  #agentBox.aw .awLine{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--text-hi)}
  #agentBox.aw .awSub{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:.75;font-size:11.5px}
  #agentBox.aw .awBar{height:3px;background:rgba(255,184,107,.15);border-radius:2px;overflow:hidden;margin-top:5px}
  #agentBox.aw .awBar i{display:block;height:100%;background:var(--hot)}
  `;
  document.head.appendChild(css);

  const h3 = panel.querySelector("h3");
  if (h3) {
    h3.innerHTML = 'Работа агента <span class="cnt" id="todayCnt"></span>';
    h3.title = "Что делает агент: этапы задачи, текущее действие, сколько идёт";
  }
  const scroll = panel.querySelector(".scroll") || panel;
  const body = document.createElement("div");
  body.id = "awBody";
  scroll.prepend(body);
  // напоминания остаются ниже — только если они есть
  const remSect = $("remList") ? $("remList").closest(".sect") : null;
  if (remSect) remSect.classList.add("awRem");

  // ------------------------------------------------------------ помощники
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  let skew = 0;                                     // часы сервера минус часы окна (сек)
  const nowS = () => Date.now() / 1000 + skew;
  function dur(sec) {
    sec = Math.max(0, Math.round(sec || 0));
    if (sec < 60) return sec + " с";
    if (sec < 3600) return Math.round(sec / 60) + " мин";
    const h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
    return h + " ч" + (m ? " " + m + " мин" : "");
  }
  function clock(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0");
  }
  function hhmm(t) {
    if (!t) return "";
    const d = new Date(t * 1000);
    return d.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  }
  const base = (p) => String(p || "").replace(/\\/g, "/").split("/").filter(Boolean).pop() || p;
  // шаг агента («▸ powershell …», «⚙ …», «↳ DeepSeek: …») → понятная строка
  function human(raw) {
    let s = String(raw || "").replace(/^▸\s*/, "").trim();
    let who = "";
    const m = s.match(/^↳\s*([^:]{1,30}):\s*(.*)$/);
    if (m) { who = m[1] + ": "; s = m[2].replace(/^▸\s*/, ""); }
    let out;
    if (/^⚙\s*/.test(s)) out = cmd(s.replace(/^⚙\s*/, ""));
    else if (/^✎\s*/.test(s)) out = "Правлю файлы: " + s.replace(/^✎\s*/, "");
    else if (/^🔧\s*/.test(s)) out = "Инструмент: " + s.replace(/^🔧\s*/, "").replace(/^mcp__\w+?__/, "");
    else if (/^🔎\s*/.test(s)) out = "Ищу в интернете: " + s.replace(/^🔎\s*/, "");
    else if (/^(Читаю|Создаю|Правлю)\s+/.test(s)) out = s.replace(/^(\S+)\s+(.+)$/, (_, v, p) => v + " " + base(p));
    else if (/^(Ищу|Открываю|Экран|Пишу вам|Присылаю|Спрашиваю|переключился|модель|начал задачу|Схема|готово|не справился)/i.test(s)
             || /\((Claude|ChatGPT|DeepSeek|Gemini)[^)]*\) начал/.test(s)) out = s;
    else if (/^mcp__/.test(s)) out = "Инструмент: " + s.replace(/^mcp__\w+?__/, "");
    else if (/^[A-Z][A-Za-z]+$/.test(s)) out = "Инструмент: " + s;
    else out = cmd(s);
    return who + out;
  }
  // «cd X && python make.py …» → «Выполняю команду: python»
  const SKIP = /^(cd|set|export|for|while|until|if|then|do|done|fi|else|echo|sleep|true|false|\[|s=.*|[a-z_]+=.*)$/i;
  const NICE = { gh: "GitHub", git: "git", python: "Python", py: "Python", powershell: "PowerShell", pwsh: "PowerShell",
    flutter: "Flutter", ffmpeg: "ffmpeg", adb: "телефон/ТВ (adb)", curl: "запрос в интернет", ssh: "сервер (ssh)" };
  function cmd(c) {
    const segs = String(c || "").replace(/\$\(/g, ";").split(/&&|;|\|\||\||\bdo\b|\bthen\b/).map((x) => x.trim()).filter(Boolean);
    let prog = "";
    for (const sg of segs) {
      const ws = sg.split(/\s+/).map((x) => x.replace(/^["'(]+|["')]+$/g, "")).filter(Boolean);
      const hit = ws.map((w) => base(w).replace(/\.(exe|cmd|bat)$/i, "").toLowerCase()).find((b) => NICE[b]);
      if (hit) { prog = NICE[hit]; break; }
      const w0 = ws[0] || "";
      if (!prog && w0 && !SKIP.test(w0) && /^[\w.\-\/\\:]+$/.test(w0)) prog = base(w0).replace(/\.(exe|cmd|bat)$/i, "");
    }
    if (!prog && /\bsleep\b/.test(c)) return "Жду";
    return "Выполняю команду" + (prog && prog.length < 30 ? ": " + prog : "");
  }

  function planList(plan, running) {
    const ul = mk("ul", "awPlan");
    const t = nowS();
    (plan || []).forEach((p) => {
      const li = mk("li", p.status || "pending");
      li.append(mk("span", "ic"));
      const tx = mk("span", "tx", p.text);
      if (p.status === "in_progress" && running && p.active && p.active !== p.text) tx.append(mk("span", "act", p.active + "…"));
      li.append(tx);
      let d = "";
      if (p.status === "completed" && p.t0 && p.t1 && p.t1 - p.t0 >= 5) d = dur(p.t1 - p.t0);
      else if (p.status === "in_progress" && p.t0 && running) d = dur(t - p.t0);
      if (d) li.append(mk("span", "du", d));
      ul.append(li);
    });
    return ul;
  }
  // 22.12: агент не составил план — «ход работы» из его действий: прошлые зачёркнуты, последнее крутится
  function timeline(steps, running, maxN) {
    const acts = [];
    (steps || []).forEach((s) => {
      const h = human(s);
      if (h && (!acts.length || acts[acts.length - 1] !== h)) acts.push(h);
    });
    const shown = acts.slice(-(maxN || 6));
    const plan = shown.map((t, i) => ({ text: t, status: (running && i === shown.length - 1) ? "in_progress" : "completed" }));
    const ul = planList(plan, false);
    ul.classList.add("awTl");
    return ul;
  }
  function counts(plan) {
    const n = (plan || []).length, done = (plan || []).filter((p) => p.status === "completed").length;
    const cur = (plan || []).find((p) => p.status === "in_progress");
    return { n, done, cur, idx: cur ? (plan.indexOf(cur) + 1) : Math.min(n, done + 1) };
  }
  function bar(plan, ok) {
    const c = counts(plan);
    const b = mk("div", "awBar" + (ok ? " done" : ""));
    const i = mk("i"); i.style.width = (c.n ? Math.round(100 * c.done / c.n) : 0) + "%";
    b.append(i);
    return b;
  }
  function engineLine(j) {
    let e = j.engine || "";
    if (j.model) e += " · " + j.model;
    return e;
  }

  // ------------------------------------------------------------ отрисовка
  let L = null, lastSig = "", resOpen = false, rawOpen = false;
  function render() {
    const d = L;
    if (!d) return;
    // 23.12: задач несколько — этапы каждой видны в её треде (threads_v1.js), здесь остаётся список
    body.hidden = !!window.JTHREADS && ((d.jobs || []).length > 1 || (!d.running && (d.threads || []).length > 0));
    const run = !!d.running;
    const j = run ? d.job : d.last;
    // подпись: таймер обновляется каждую секунду, остальное — по данным
    const sig = JSON.stringify([d.running, j && j.id, j && j.plan, j && j.steps, j && j.status, j && (j.children || []).map((c) => [c.status, c.plan, c.steps]),
      d.question, (d.queue || []).length, resOpen, rawOpen]);
    if (sig === lastSig) { tick(); return; }
    lastSig = sig;
    body.replaceChildren();
    const cnt = $("todayCnt");
    if (!j) {
      if (cnt) cnt.textContent = "";
      body.append(mk("div", "awEmpty", "Агент сейчас свободен."),
        mk("div", "awHint", "Когда он возьмётся за задачу, здесь будут её этапы: что уже сделано (зачёркнуто), что делается сейчас и сколько это идёт."));
      chatBox(null);
      return;
    }
    const top = mk("div", "awTop");
    const okEnd = j.ok && !j.stopped;
    top.append(mk("span", "awDot " + (run ? "run" : okEnd ? "ok" : "bad")));
    top.append(mk("span", "awState" + (run ? "" : " idle"),
      run ? "Работает" : (j.stopped ? "Остановлен" : okEnd ? "Готово" : "Не вышло") + (j.finished ? " · " + hhmm(j.finished) : "")));
    if (j.scheme) top.append(mk("span", "awChip", "Схема «" + j.scheme + "»"));
    else if (j.engine) top.append(mk("span", "awChip", engineLine(j)));
    const tm = mk("span", "awTime");
    tm.dataset.started = j.started || 0;
    tm.dataset.run = run ? "1" : "";
    tm.textContent = run ? clock(nowS() - (j.started || nowS())) : (j.elapsed > 0 ? dur(j.elapsed) : "");
    tm.title = run ? "Сколько идёт задача" : "Сколько шла задача";
    top.append(tm);
    body.append(top);
    if (j.request) { const r = mk("div", "awReq", j.request); r.title = j.request; body.append(r); }

    if (d.question && run) body.append(questionBox(d.question));

    const kids = j.children || [];
    if (j.scheme || (kids.length && !(j.plan || []).length)) {
      // схема: каждый агент — свой блок со своими этапами
      kids.forEach((k) => {
        const kr = k.status === "running";
        const box = mk("div", "awRole" + (kr ? " run" : ""));
        const rh = mk("div", "rh");
        rh.append(mk("span", "awDot " + (kr ? "run" : (k.ok && !k.stopped) ? "ok" : "bad")));
        const b = mk("b", "", (k.role || "Агент"));
        rh.append(b, mk("span", "en", k.engine ? engineLine(k).replace(" (подписка)", "") : ""));
        rh.append(mk("span", "du", kr ? clock(nowS() - k.started) : dur(k.elapsed)));
        box.append(rh);
        if ((k.plan || []).length) box.append(planList(k.plan, kr));
        else if ((k.steps || []).length) box.append(timeline(k.steps, kr, kr ? 5 : 2));
        body.append(box);
      });
      if (!kids.length) body.append(mk("div", "awHint", "Схема запускается…"));
    } else if ((j.plan || []).length) {
      const c = counts(j.plan);
      body.append(bar(j.plan, !run && okEnd));
      body.append(mk("div", "awCnt", run ? `Этап ${c.idx} из ${c.n} · выполнено ${c.done}` : `Выполнено этапов: ${c.done} из ${c.n}`));
      body.append(planList(j.plan, run));
      // помощники главного агента (team_delegate)
      kids.forEach((k) => {
        const kr = k.status === "running";
        const box = mk("div", "awRole" + (kr ? " run" : ""));
        const rh = mk("div", "rh");
        rh.append(mk("span", "awDot " + (kr ? "run" : (k.ok ? "ok" : "bad"))), mk("b", "", (k.role || "Помощник")),
          mk("span", "en", (k.engine || "").replace(" (подписка)", "")), mk("span", "du", kr ? clock(nowS() - k.started) : dur(k.elapsed)));
        box.append(rh);
        if (k.plan && k.plan.length) box.append(planList(k.plan, kr));
        else if ((k.steps || []).length) box.append(timeline(k.steps, kr, 3));
        body.append(box);
      });
    } else if (run) {
      if ((j.steps || []).length) {
        body.append(mk("div", "awCnt", "Ход работы (агент пока не составил план)"));
        body.append(timeline(j.steps, true, 7));
      } else body.append(mk("div", "awHint", "Агент разбирается в задаче и составляет план…"));
    }

    if (run) {
      const live = kids.filter((k) => k.status === "running");
      const nowLines = live.length && j.scheme
        ? live.map((k) => (k.role || "Агент") + ": " + human((k.steps || []).slice(-1)[0] || "начинает"))
        : [(j.steps || []).length ? human(j.steps[j.steps.length - 1]) : ""].filter(Boolean);
      if (nowLines.length) {
        const now = mk("div", "awNow");
        now.append(mk("div", "l", "Сейчас"));
        nowLines.forEach((t) => now.append(mk("div", "t", t)));
        body.append(now);
      }
      const raw = [];
      (j.steps || []).forEach((s) => raw.push(String(s).replace(/^▸\s*/, "")));
      kids.forEach((k) => (k.steps || []).forEach((s) => raw.push((k.role || "Агент") + ": " + String(s).replace(/^▸\s*/, ""))));
      if (raw.length) body.append(rawBox(raw.slice(-24)));
      const btns = mk("div", "awBtns");
      const stop = mk("button", "awStop", "Остановить");
      stop.type = "button";
      stop.title = "Остановить работу агента";
      stop.addEventListener("click", async () => {
        stop.disabled = true; stop.textContent = "Останавливаю…";
        try {
          await fetch("/api/agent/stop", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: j.id }) });
        } catch (_) { }
        poll(true);
      });
      btns.append(stop);
      body.append(btns);
    } else {
      if (j.result) {
        const r = mk("div", "awRes" + (resOpen ? " open" : ""), j.result.replace(/\*\*/g, "").trim());
        body.append(r);
        if (j.result.length > 260) {
          const more = mk("div", "awMore", resOpen ? "Свернуть" : "Показать отчёт целиком");
          more.addEventListener("click", () => { resOpen = !resOpen; render(); });
          body.append(more);
        }
      }
    }
    if ((d.queue || []).length && !window.JTHREADS) {             // с тредами очередь видна в их списке
      const q = mk("div", "awQueue");
      q.append(mk("div", "", "В очереди: " + d.queue.length));
      d.queue.forEach((x, i) => { const r = mk("div", "", (i + 1) + ". " + (x.request || x.task || "")); r.title = x.request || x.task || ""; q.append(r); });
      body.append(q);
    }
    if (cnt) {
      const c = counts(j.plan);
      cnt.textContent = run && c.n ? c.done + "/" + c.n : "";
    }
    chatBox(run ? j : null);
    // текущий этап — в зону видимости (панель бывает невысокой)
    const cur = body.querySelector(".awRole.run li.in_progress") || body.querySelector("li.in_progress");
    if (cur && run && !window.JTHREADS) {
      const sc = scroll, cr = cur.getBoundingClientRect(), sr = sc.getBoundingClientRect();
      if (cr.bottom > sr.bottom || cr.top < sr.top) sc.scrollTop += cr.top - sr.top - 60;
    }
  }
  function rawBox(lines) {
    const det = mk("details", "awRaw");
    det.open = rawOpen;
    det.append(mk("summary", "", (rawOpen ? "▾" : "▸") + " Подробности (последние действия)"));
    det.append(mk("pre", "", lines.map((s) => "• " + s).join("\n")));
    det.addEventListener("toggle", () => { rawOpen = det.open; render(); });
    return det;
  }
  function questionBox(q) {
    const box = mk("div", "awQ");
    box.append(mk("div", "qt", "❓ " + q.question));
    const send = async (text) => {
      box.style.opacity = .5;
      try {
        await fetch("/api/agent/answer", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, job: q.job || "" }) });
      } catch (_) { }
      poll(true);
    };
    (q.options || []).forEach((o, i) => {
      const b = mk("button", (i + 1 === q.rec ? "rec" : ""), (i + 1) + ") " + o + (i + 1 === q.rec ? "  ← советует" : ""));
      b.type = "button";
      b.addEventListener("click", () => send(String(i + 1)));
      box.append(b);
    });
    const f = mk("form");
    const inp = mk("input"); inp.placeholder = "или ответьте своими словами…";
    const ok = mk("button", "", "Ответить"); ok.type = "submit"; ok.style.width = "auto"; ok.style.display = "inline-block";
    f.append(inp, ok);
    f.addEventListener("submit", (e) => { e.preventDefault(); if (inp.value.trim()) send(inp.value.trim()); });
    box.append(f);
    return box;
  }
  function tick() {
    body.querySelectorAll(".awTime").forEach((t) => {
      if (t.dataset.run) t.textContent = clock(nowS() - Number(t.dataset.started || 0));
    });
  }

  // ------------------------------------------------------------ плашка в разговоре
  function panelVisible() {
    if (panel.hidden || panel.classList.contains("jEmpty")) return false;
    const r = panel.getBoundingClientRect();
    if (r.width < 60 || r.height < 120) return false;
    const cs = getComputedStyle(panel);
    return cs.display !== "none" && cs.visibility !== "hidden";
  }
  function chatBox(j) {
    const box = $("agentBox");
    if (!box) return;
    box.classList.add("aw");
    if (!j || panelVisible()) { box.classList.remove("on"); return; }
    const c = counts(j.plan);
    const line = mk("div", "awLine");
    const sub = mk("div", "awSub");
    if (c.n) {
      line.textContent = `Этап ${c.idx} из ${c.n}: ` + (c.cur ? c.cur.text : "завершаю");
      sub.textContent = human((j.steps || []).slice(-1)[0] || "") + " · " + clock(nowS() - j.started);
    } else {
      line.textContent = human((j.steps || []).slice(-1)[0] || "Разбираюсь в задаче");
      sub.textContent = (j.engine || "") + " · " + clock(nowS() - j.started);
    }
    const ttl = box.querySelector(".ttl"), list = box.querySelector(".list");
    if (ttl) ttl.textContent = "Агент работает" + (j.scheme ? " · схема «" + j.scheme + "»" : (j.engine ? " · " + j.engine : ""));
    if (list) {
      const parts = [line, sub];
      if (c.n) { const b = mk("div", "awBar"); const i = mk("i"); i.style.width = Math.round(100 * c.done / c.n) + "%"; b.append(i); parts.push(b); }
      list.replaceChildren(...parts);
    }
    box.title = "Подробно — в панели «Работа агента» (меню «Вид»)";
    box.classList.add("on");
  }

  // ------------------------------------------------------------ опрос сервера
  let timer = null, busy = false;
  async function poll(soon) {
    clearTimeout(timer);
    if (busy) { timer = setTimeout(poll, 500); return; }
    busy = true;
    try {
      const r = await fetch("/api/agent/live", { cache: "no-store" });
      const d = await r.json();
      if (d && typeof d.now === "number") skew = d.now - Date.now() / 1000;
      L = d;
      render();
      document.dispatchEvent(new CustomEvent("jagent", { detail: d }));      // threads_v1.js: список тредов и окно треда
      if (window.applyJEmpty) try { window.applyJEmpty(); } catch (_) { }
    } catch (_) { }
    busy = false;
    const run = L && L.running;
    const wait = document.hidden ? 10000 : run ? 1500 : 6000;
    timer = setTimeout(poll, soon === true ? 300 : wait);
  }
  window.JAGENT = { poll: poll, data: () => L, ui: { mk, planList, timeline, human, dur, clock, hhmm, counts, nowS }, has: () => !!(L && (L.job || L.last)) };
  // старая плашка шагов: теперь шаг агента только будит опрос (сама плашка рисуется в chatBox)
  window.agentStep = function () { clearTimeout(timer); timer = setTimeout(poll, 250); };
  setInterval(() => { if (L && L.running) { tick(); chatBox(L.job); } }, 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  // напоминания: секцию видно, только если они есть
  function remVis() {
    if (!remSect) return;
    const list = $("remList");
    const has = list && Array.prototype.some.call(list.children, (c) => !/empty/.test(c.className || ""));
    remSect.hidden = !has;
  }
  if ($("remList")) new MutationObserver(remVis).observe($("remList"), { childList: true });
  remVis();
  poll();
})();
