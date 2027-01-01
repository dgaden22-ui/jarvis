/* ПРОЕКТЫ И ИМПОРТ ИЗ CLAUDE: часть 1 — состояние, стили, панель проектов */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c];
    });
  };
  var ST = { current: null, loaded: false };

  function api(url, body) {
    var opt = body === undefined
      ? { cache: "no-store" }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error((j && j.error) || ("ошибка " + r.status));
        return j;
      });
    });
  }

  var CSS = [
    "#projBox{flex:0 0 auto;max-height:min(46vh,340px)}",
    "#projBox .scroll{max-height:min(32vh,250px)}",
    "#projBox .prow{cursor:pointer;border-radius:3px;border:1px solid transparent}",
    "#projBox .prow.on{background:rgba(70,200,255,.12);border-color:rgba(70,200,255,.28)}",
    "#projBox .prow .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
    "#projBox .prow .ct{font-size:10px;color:var(--muted);padding:0 4px;border:1px solid rgba(70,200,255,.16);border-radius:8px}",
    "#projBox .prow .ic{background:none;border:none;color:#4f7488;cursor:pointer;font-size:12px;padding:0 2px;line-height:1;opacity:0}",
    "#projBox .prow:hover .ic{opacity:1}",
    "#projBox .prow .ic:hover{color:var(--accent)}",
    "#projBox .prow .ic.d:hover{color:#ff9b7a}",
    "#projBox .acts{display:flex;gap:6px;padding:2px 8px 8px}",
    "#projBox .acts .btn{flex:1;height:26px;font-size:9.5px;letter-spacing:.1em;padding:0 4px}",
    "#projBox .curr{font-size:10.5px;color:var(--muted);padding:0 9px 6px;letter-spacing:.06em}",
    "#projBox .curr b{color:#ffb36b;font-weight:400}",
    "#chatHead #projName{color:#9fe8ff;letter-spacing:.1em;font-size:10px;border:1px solid rgba(70,200,255,.25);border-radius:10px;padding:2px 9px;cursor:pointer}",
    "#chatHead #projName:hover{border-color:var(--accent)}",
    "#chatHead #projName:empty{display:none}",
    ".bubbleHist{margin:0 auto;max-width:820px;padding:0 28px;display:flex;flex-direction:column;gap:16px}",
    ".bubbleHist .m{font-size:14.5px;line-height:1.6;white-space:pre-wrap;word-wrap:break-word}",
    ".bubbleHist .m.u{align-self:flex-end;max-width:78%;padding:9px 14px;background:rgba(70,200,255,.11);border:1px solid rgba(70,200,255,.16);color:#e2f6ff;border-radius:12px}",
    ".bubbleHist .m.a{align-self:stretch;color:#d9eef8;padding:0 2px}",
    ".bubbleHist .m .tt{display:block;font-size:9.5px;color:#4f7488;margin-top:4px;letter-spacing:.08em}",
    ".histHead{max-width:820px;margin:0 auto 14px;padding:0 28px;font-size:12px;color:var(--muted);display:flex;gap:10px;align-items:center;flex-wrap:wrap}",
    ".histHead b{color:#ffb36b;font-weight:400}",
    ".histHead .btn{height:26px;font-size:10px;letter-spacing:.1em}",
    ".histMore{max-width:820px;margin:12px auto;padding:0 28px;display:flex;justify-content:center}",
    ".histEmpty{max-width:640px;margin:12vh auto 0;text-align:center;color:var(--muted);font-size:13.5px;line-height:1.6}",
    "#impDlg{position:fixed;inset:0;display:none;align-items:center;justify-content:center;background:rgba(2,8,14,.78);z-index:70}",
    "#impDlg.open{display:flex}",
    "#impDlg .box{background:#07141f;border:1px solid rgba(70,200,255,.3);border-radius:8px;padding:20px 24px;width:min(680px,94vw);max-height:88vh;overflow-y:auto;color:#cfefff;font-size:13px;line-height:1.5}",
    "#impDlg h3{margin:0 0 6px;font-size:14px;letter-spacing:.16em;text-transform:uppercase;color:var(--accent)}",
    "#impDlg p.muted{color:var(--muted);font-size:12px;margin:4px 0 12px}",
    "#impDlg .drop{border:1px dashed rgba(70,200,255,.35);border-radius:8px;padding:16px;text-align:center;color:var(--muted);cursor:pointer;margin-bottom:10px}",
    "#impDlg .drop.hot{border-color:var(--accent);color:var(--accent);background:rgba(70,200,255,.06)}",
    "#impDlg .drop b{color:#e6f8ff;font-weight:500}",
    "#impDlg .files{margin:6px 0 8px}",
    "#impDlg .files .f{padding:5px 8px;border:1px solid rgba(70,200,255,.14);border-radius:4px;margin-bottom:5px;cursor:pointer}",
    "#impDlg .files .f:hover{border-color:var(--accent)}",
    "#impDlg .files .f.on{border-color:var(--accent);background:rgba(70,200,255,.08)}",
    "#impDlg .files .f small{color:var(--muted)}",
    "#impDlg .prev{border:1px solid rgba(70,200,255,.18);border-radius:6px;padding:10px 12px;margin:10px 0;background:rgba(10,30,50,.35);display:none}",
    "#impDlg .prev.on{display:block}",
    "#impDlg .prev .k{color:#9fe8ff}",
    "#impDlg .prev ul{margin:6px 0 0;padding-left:18px;color:var(--muted);font-size:12px}",
    "#impDlg .prev li{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
    "#impDlg .row{display:flex;gap:8px;justify-content:flex-end;margin-top:14px}",
    "#impDlg button{background:none;border:1px solid rgba(70,200,255,.3);color:#9fe8ff;border-radius:4px;padding:6px 14px;cursor:pointer;font:inherit;font-size:12px}",
    "#impDlg button:hover{border-color:var(--accent);background:rgba(70,200,255,.08)}",
    "#impDlg button[disabled]{opacity:.4;cursor:default}",
    "#impDlg #impGo{border-color:rgba(255,179,107,.5);color:#ffcf9e}",
    "#impDlg .msg{margin-top:10px;font-size:12.5px;color:#9fe}",
    "#impDlg .msg.err{color:#ff9b7a}",
    "#impDlg .bar{height:3px;background:rgba(70,200,255,.15);border-radius:2px;overflow:hidden;margin-top:10px;display:none}",
    "#impDlg .bar.on{display:block}",
    "#impDlg .bar i{display:block;height:100%;width:30%;background:var(--accent);animation:impRun 1.1s ease-in-out infinite}",
    "@keyframes impRun{0%{margin-left:-30%}100%{margin-left:100%}}",
    "@media (max-width:1250px){#projBox{display:none}}"
  ].join("\n");
  var style = document.createElement("style");
  style.textContent = CSS;
  document.head.appendChild(style);

  function makePanel() {
    var box = document.createElement("aside");
    box.className = "panel";
    box.id = "projBox";
    box.innerHTML =
      '<h3>Проекты <span class="cnt" id="projCnt"></span></h3>' +
      '<div class="acts">' +
      '<button class="btn" type="button" id="projNew" title="Создать проект">+ Проект</button>' +
      '<button class="btn" type="button" id="projImp" title="Перенести чаты из Claude">Из Claude</button>' +
      '</div>' +
      '<div class="curr" id="projCurr"></div>' +
      '<div class="scroll" id="projList"></div>';
    var left = $("leftcol");
    if (left) left.insertBefore(box, left.firstChild);
    else document.body.appendChild(box);
    $("projNew").addEventListener("click", newProject);
    $("projImp").addEventListener("click", openImport);
  }

  function makeHead() {
    var head = $("chatHead");
    if (!head) return;
    var tag = document.createElement("span");
    tag.id = "projName";
    tag.title = "Текущий проект — нажмите, чтобы выбрать";
    var first = head.firstElementChild;
    if (first) first.insertAdjacentElement("afterend", tag);
    else head.appendChild(tag);
    tag.addEventListener("click", function () {
      var box = $("projBox");
      if (!box) return;
      box.scrollIntoView({ block: "nearest", behavior: "smooth" });
      box.style.outline = "1px solid rgba(70,200,255,.55)";
      setTimeout(function () { box.style.outline = ""; }, 1200);
    });
    var b = document.createElement("button");
    b.type = "button";
    b.id = "impBtnHead";
    b.title = "Перенести историю чатов из экспорта Claude";
    b.textContent = "Из Claude";
    var sp = head.querySelector(".sp");
    if (sp) sp.insertAdjacentElement("afterend", b);
    else head.appendChild(b);
    b.addEventListener("click", openImport);
  }

  // Продолжение — в следующем файле-части
  window.JarvisProjects = { api: api, $: $, esc: esc, ST: ST, makePanel: makePanel, makeHead: makeHead };
})();
