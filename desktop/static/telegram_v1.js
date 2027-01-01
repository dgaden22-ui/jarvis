/* Окно «Телеграм» в Джарвисе на ПК (18.12.2026): личные переписки (без групп, каналов и ботов), закреплённые сверху
   как в Telegram; переписка (последние 50, прочитанным НЕ помечается), поле ответа, «Подсказать ответ» (ИИ даёт 2–3
   варианта), «Задачи из переписки» и предложения «Добавить в календарь / YouGile / заметки».
   Раскладка — как «Браузер» и «Финансы»: разговор уходит влево, Телеграм посередине (JLAY.apply() в index.html через
   JTG.layout). Вид — как Telegram Desktop (ночная тема, шрифт Open Sans / Segoe UI).
   Отправка — ТОЛЬКО кнопкой «Отправить» (это и есть подтверждение пользователь). API — POST /api/telegram/<op>
   (tg_features.py; send и task_add принимаются только из этой страницы).
   Если что-то пошло не так — удалите строку <script src="/static/telegram_v1.js"> в index.html. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const hm = (t) => { const d = new Date(t * 1000), n = new Date();
    const time = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    if (d.toDateString() === n.toDateString()) return time;
    if (n - d < 6 * 86400000) return d.toLocaleDateString("ru-RU", { weekday: "short" });
    return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "2-digit" }); };
  const tm = (t) => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
  const TGT = { calendar: "В календарь", yougile: "В YouGile", notes: "В заметки" };
  const COLORS = ["#e17076", "#7bc862", "#e5ca77", "#65aadd", "#a695e7", "#ee7aae", "#6ec9cb", "#faa774"];
  const initials = (n) => String(n || "?").replace(/[^\p{L}\p{N} ]/gu, "").trim().split(/\s+/).slice(0, 2).map((w) => w[0] || "").join("").toUpperCase() || "?";

  const css = document.createElement("style");
  css.textContent = `
  #tgBtn{margin:0 0 0 6px;border-radius:16px;font-size:11.5px;padding:4px 10px;cursor:pointer;background:rgba(70,200,255,.06);
    border:1px solid rgba(70,200,255,.25);color:#cfefff;font-family:inherit;pointer-events:auto}
  #tgBtn:hover,#tgBtn.on{border-color:var(--accent);background:rgba(70,200,255,.14)} #tgBtn.on{color:var(--accent)}
  #tgBtn b{background:#3e88c7;color:#fff;border-radius:9px;font-size:10px;padding:0 5px;margin-left:4px;font-weight:normal}
  #tgBox{position:fixed;z-index:4;display:flex;flex-direction:column;min-width:0;overflow:hidden;border-radius:10px;
    background:#0e1621;border:1px solid #101921;color:#f5f5f5;
    font-family:"Open Sans","Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;font-size:14px;line-height:1.35}
  #tgBox[hidden],#tgBox [hidden]{display:none!important}
  #tgBox button,#tgBox input,#tgBox textarea{font-family:inherit}
  #tgBox .main{flex:1;min-height:0;display:flex}
  #tgBox .left{width:clamp(220px,36%,320px);flex:none;display:flex;flex-direction:column;background:#17212b;border-right:1px solid #0e1621;min-height:0}
  #tgBox .flt{display:flex;gap:6px;padding:10px;align-items:center}
  #tgBox .flt input{flex:1;min-width:0;background:#242f3d;border:none;border-radius:18px;color:#f5f5f5;font-size:13.5px;padding:7px 14px;outline:none}
  #tgBox .flt input::placeholder{color:#6d7f8f}
  #tgBox .tabs{display:flex;gap:2px;padding:0 10px 6px}
  #tgBox .chip{flex:1;background:none;border:none;border-bottom:2px solid transparent;color:#708499;font-size:13px;padding:5px 4px;cursor:pointer;font-weight:600}
  #tgBox .chip.on{color:#6ab3f3;border-bottom-color:#6ab3f3}
  #tgBox .list{flex:1;overflow:auto;min-height:0}
  #tgBox .ci{display:flex;gap:10px;padding:7px 10px;cursor:pointer;align-items:center;height:62px;box-sizing:border-box}
  #tgBox .ci:hover{background:#202b36} #tgBox .ci.sel{background:#2b5278}
  #tgBox .av{width:46px;height:46px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;
    color:#fff;font-weight:600;font-size:16px}
  #tgBox .av{position:relative;overflow:hidden}
  #tgBox .av img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:50%}
  #tgBox .rh .av{margin-right:2px}
  #tgBox .ci .g{flex:1;min-width:0}
  #tgBox .ci .row{display:flex;gap:6px;align-items:baseline}
  #tgBox .ci .n{flex:1;font-size:14px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #tgBox .ci .tt{font-size:12px;color:#6d7f8f;flex:none}
  #tgBox .ci .l{flex:1;font-size:13.5px;color:#7f91a4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #tgBox .ci .l i{font-style:normal;color:#6ab3f3}
  #tgBox .ci.sel .tt,#tgBox .ci.sel .l,#tgBox .ci.sel .l i{color:#d0e2f3}
  #tgBox .ci .u{background:#3e88c7;color:#fff;border-radius:11px;min-width:22px;height:22px;box-sizing:border-box;padding:0 6px;
    font-size:12px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;flex:none}
  #tgBox .ci .u.mu{background:#3b4a5a}
  #tgBox .ci .pin{color:#6d7f8f;font-size:12px;flex:none;transform:rotate(45deg)}
  #tgBox .tasks{border-top:1px solid #0e1621;max-height:38%;overflow:auto;padding:8px 10px}
  #tgBox .tasks h4{margin:0 0 6px;font-size:12px;font-weight:600;color:#6ab3f3}
  #tgBox .tk{background:#202b36;border-radius:8px;padding:7px 9px;margin-bottom:6px;font-size:13px}
  #tgBox .tk small{color:#7f91a4} #tgBox .tk .bt{display:flex;gap:4px;flex-wrap:wrap;margin-top:6px}
  #tgBox .fb{white-space:nowrap;background:none;border:1px solid #2f3e4f;border-radius:6px;color:#6ab3f3;cursor:pointer;font-size:12.5px;padding:4px 10px;font-weight:600}
  #tgBox .fb:hover{background:#232e3c}
  #tgBox .fb.pr{background:#2b5278;border-color:#2b5278;color:#fff}
  #tgBox .fb:disabled{opacity:.45;cursor:default}
  #tgBox .tk .bt .fb{font-size:11.5px;padding:2px 7px}
  #tgBox .right{flex:1;min-width:0;display:flex;flex-direction:column;min-height:0;background:#0e1621}
  #tgBox .rh{display:flex;align-items:center;gap:8px;padding:0 14px;height:54px;flex:none;background:#17212b;border-bottom:1px solid #0e1621}
  #tgBox .rh .nm{font-size:14.5px;font-weight:600} #tgBox .rh .stt{font-size:12.5px;color:#7f91a4} #tgBox .rh .stt.err{color:#e17076}
  #tgBox .rh .sp{flex:1}
  #tgBox .ib{background:none;border:none;color:#6d7f8f;font-size:18px;cursor:pointer;width:32px;height:32px;border-radius:50%}
  #tgBox .ib:hover{background:#232e3c;color:#f5f5f5}
  #tgBox .msgs{flex:1;overflow:auto;padding:12px 14% 12px;display:flex;flex-direction:column;gap:4px;min-height:0}
  #tgBox .m{max-width:min(480px,78%);padding:6px 10px 6px 11px;border-radius:12px;font-size:14px;line-height:1.38;white-space:pre-wrap;word-wrap:break-word}
  #tgBox .m.i{align-self:flex-start;background:#182533;border-bottom-left-radius:4px}
  #tgBox .m.o{align-self:flex-end;background:#2b5278;border-bottom-right-radius:4px}
  #tgBox .m .t{font-size:12px;color:#6d8396;float:right;margin:6px 0 -4px 10px}
  #tgBox .m.o .t{color:#7da8d3}
  #tgBox .m .md{color:#6ab3f3}
  #tgBox .day{align-self:center;background:rgba(30,44,58,.8);color:#d0dbe6;font-size:12.5px;border-radius:12px;padding:2px 10px;margin:8px 0 4px;font-weight:600}
  #tgBox .empty{color:#7f91a4;font-size:13.5px;padding:24px;text-align:center}
  #tgBox .vars{display:flex;gap:6px;flex-wrap:wrap;padding:0 14px 6px}
  #tgBox .var{background:#182533;border:1px solid #2b5278;color:#f5f5f5;border-radius:10px;font-size:13.5px;padding:6px 10px;cursor:pointer;text-align:left;max-width:100%}
  #tgBox .var:hover{background:#2b5278}
  #tgBox .cmp{display:flex;gap:8px;padding:8px 12px;align-items:flex-end;background:#17212b;border-top:1px solid #0e1621}
  #tgBox .cmp textarea{flex:1;min-height:40px;max-height:160px;resize:vertical;background:none;border:none;color:#f5f5f5;font-size:14px;
    padding:9px 6px;outline:none;line-height:1.35}
  #tgBox .cmp textarea::placeholder{color:#6d7f8f}
  #tgBox .cmp .col{display:flex;gap:6px;padding-bottom:4px}
  #tgBox .note{font-size:12.5px;color:#7bc862;padding:4px 14px;background:#17212b}
  #tgBox .m.hasmedia{padding:3px}
  #tgBox .m.hasmedia .cap{padding:4px 7px 2px}
  #tgBox .m.hasmedia>.t{margin:-22px 8px 4px 0;position:relative;background:rgba(0,0,0,.45);color:#fff;border-radius:9px;padding:0 6px}
  #tgBox .m.hasmedia.withcap>.t{margin:6px 6px 2px 10px;background:none;color:#6d8396}
  #tgBox .m.o.hasmedia.withcap>.t{color:#7da8d3}
  #tgBox .ph{display:block;max-width:100%;max-height:340px;border-radius:9px;cursor:zoom-in;background:#0b1118;min-width:120px;min-height:80px;object-fit:cover}
  #tgBox .vw{position:relative;display:inline-block;cursor:pointer;max-width:100%}
  #tgBox .vw .pl{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:48px;height:48px;border-radius:50%;
    background:rgba(0,0,0,.55);color:#fff;display:flex;align-items:center;justify-content:center;font-size:20px}
  #tgBox .vw .du{position:absolute;left:6px;top:6px;background:rgba(0,0,0,.55);color:#fff;font-size:12px;border-radius:8px;padding:0 6px}
  #tgBox .vw.round .ph{border-radius:50%;width:220px;height:220px;max-height:none;object-fit:cover}
  #tgBox .m.round{background:none!important;padding:0}
  #tgBox .m.stk{background:none!important;padding:0} #tgBox .m.stk img{width:160px;height:160px;object-fit:contain;cursor:default;background:none}
  #tgBox .vc{display:flex;align-items:center;gap:10px;padding:6px 8px 2px 4px;min-width:230px}
  #tgBox .vc .pb{width:42px;height:42px;border-radius:50%;border:none;background:#4f9cd9;color:#fff;font-size:16px;cursor:pointer;flex:none}
  #tgBox .m.o .vc .pb{background:#fff;color:#2b5278}
  #tgBox .vc .wv{display:flex;align-items:flex-end;gap:2px;height:24px;cursor:pointer}
  #tgBox .vc .wv i{width:3px;border-radius:2px;background:#4a6984;min-height:2px}
  #tgBox .m.o .vc .wv i{background:#7da8d3}
  #tgBox .vc .wv i.on{background:#6ab3f3} #tgBox .m.o .vc .wv i.on{background:#fff}
  #tgBox .vc .vd{font-size:12px;color:#7f91a4;margin-top:3px} #tgBox .m.o .vc .vd{color:#a7c7e7}
  #tgBox .vc .trb,#tgBox .vw .trb{border:none;border-radius:8px;background:rgba(106,179,243,.18);color:#6ab3f3;font-size:12px;font-weight:700;
    padding:3px 7px;cursor:pointer;align-self:center;font-family:inherit}
  #tgBox .m.o .vc .trb{background:rgba(255,255,255,.18);color:#fff}
  #tgBox .vw .trb{position:absolute;right:8px;bottom:8px;background:rgba(0,0,0,.55);color:#fff}
  #tgBox .trx{font-size:14px;line-height:1.38;padding:4px 8px 2px;white-space:pre-wrap;max-width:440px}
  #tgBox .trx.wait{color:#7f91a4;font-style:italic;animation:tgpulse 1.2s infinite}
  #tgBox .fd{display:flex;align-items:center;gap:10px;padding:6px 8px;color:inherit;text-decoration:none}
  #tgBox .fd .fi{width:42px;height:42px;border-radius:50%;background:#4f9cd9;display:flex;align-items:center;justify-content:center;font-size:18px;flex:none}
  #tgBox .fd small{display:block;color:#7f91a4;font-size:12px}
  #tgView{position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,.88);display:flex;align-items:center;justify-content:center;cursor:zoom-out}
  #tgView img,#tgView video{max-width:94vw;max-height:92vh;border-radius:6px}
  #tgBox .mic{width:38px;height:38px;border-radius:50%;border:none;background:none;color:#6d7f8f;font-size:19px;cursor:pointer;flex:none}
  #tgBox .mic:hover{color:#6ab3f3;background:#232e3c} #tgBox .mic.rec{color:#fff;background:#e17076;animation:tgpulse 1.2s infinite}
  @keyframes tgpulse{50%{opacity:.6}}
  #tgBox .vrec{display:flex;align-items:center;gap:8px;padding:6px 12px;background:#17212b;border-top:1px solid #0e1621;font-size:13px}
  #tgBox .vrec audio{height:32px;flex:1;min-width:0}
  #tgBox .m.pick{outline:2px solid #6ab3f3;outline-offset:1px}
  #tgBox.selmode .m{cursor:pointer}
  #tgBox .rq{border-left:2px solid #6ab3f3;padding:1px 7px;margin:2px 0 4px;font-size:13px;color:#b8c7d6;cursor:pointer;
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:420px;background:rgba(106,179,243,.08);border-radius:3px}
  #tgBox .m.o .rq{border-left-color:#fff;background:rgba(255,255,255,.08)} #tgBox .rq b{display:block;color:#6ab3f3;font-weight:600;font-size:12.5px}
  #tgBox .m.o .rq b{color:#fff}
  #tgBox .m.flash{animation:tgflash 1.2s}
  @keyframes tgflash{30%{filter:brightness(1.6)}}
  #tgBox .rbar,#tgBox .sbar{display:flex;align-items:center;gap:8px;padding:6px 12px;background:#17212b;border-top:1px solid #0e1621;font-size:13px}
  #tgBox .rbar .ic{color:#6ab3f3;font-size:18px} #tgBox .rbar .rt{flex:1;min-width:0;border-left:2px solid #6ab3f3;padding-left:8px}
  #tgBox .rbar .rt b{display:block;color:#6ab3f3;font-size:12.5px} #tgBox .rbar .rt span{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#b8c7d6}
  #tgBox .sbar .sc{color:#6ab3f3;font-weight:600}
  #tgBox .up{padding:8px 12px;background:#17212b;border-top:1px solid #0e1621;display:flex;flex-direction:column;gap:6px}
  #tgBox .up .ul{display:flex;gap:8px;flex-wrap:wrap;max-height:170px;overflow:auto}
  #tgBox .up .ui{position:relative;width:96px;font-size:11.5px;color:#b8c7d6;text-align:center}
  #tgBox .up .ui .th{width:96px;height:72px;border-radius:8px;background:#242f3d;display:flex;align-items:center;justify-content:center;overflow:hidden;font-size:26px}
  #tgBox .up .ui .th img{width:100%;height:100%;object-fit:cover}
  #tgBox .up .ui .nm2{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}
  #tgBox .up .ui .rm{position:absolute;right:2px;top:2px;width:20px;height:20px;border-radius:50%;border:none;background:rgba(0,0,0,.6);color:#fff;cursor:pointer;font-size:11px}
  #tgBox .up .ui .bar{height:3px;background:#2b5278;border-radius:2px;margin-top:2px} #tgBox .up .ui .bar i{display:block;height:100%;background:#6ab3f3;width:0}
  #tgBox .up .ucap{background:#242f3d;border:none;border-radius:8px;color:#f5f5f5;padding:7px 10px;font-size:13.5px;outline:none}
  #tgBox .up .uf{font-size:12.5px;color:#b8c7d6;display:flex;align-items:center;gap:6px}
  #tgBox .up .ub{display:flex;align-items:center;gap:8px} #tgBox .up .upr{font-size:12.5px;color:#7f91a4}
  #tgBox.drag .right{outline:2px dashed #6ab3f3;outline-offset:-8px}
  #tgMenu{position:fixed;z-index:10000;min-width:210px;background:#17212b;border-radius:10px;padding:6px 0;box-shadow:0 6px 24px rgba(0,0,0,.55);
    font-family:"Open Sans","Segoe UI",system-ui,sans-serif;font-size:13.5px;color:#f5f5f5}
  #tgMenu div.it{padding:7px 16px;cursor:pointer;white-space:nowrap} #tgMenu div.it:hover{background:#232e3c}
  #tgMenu div.it.dg{color:#e17076} #tgMenu hr{border:none;border-top:1px solid #0e1621;margin:4px 0}
  #tgMenu div.it.sub::after{content:"›";float:right;color:#6d7f8f;margin-left:12px}
  #tgDlg{position:fixed;inset:0;z-index:10001;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;
    font-family:"Open Sans","Segoe UI",system-ui,sans-serif}
  #tgDlg .bx{background:#17212b;color:#f5f5f5;border-radius:12px;padding:18px 20px 12px;width:min(380px,92vw);box-shadow:0 10px 40px rgba(0,0,0,.6)}
  #tgDlg h3{margin:0 0 10px;font-size:15.5px;font-weight:600} #tgDlg p{margin:0 0 12px;font-size:13.5px;color:#b8c7d6;line-height:1.4}
  #tgDlg label{display:flex;gap:8px;align-items:center;font-size:13.5px;margin:6px 0}
  #tgDlg .bt{display:flex;justify-content:flex-end;gap:6px;margin-top:12px}
  #tgDlg button{background:none;border:none;color:#6ab3f3;font-weight:600;font-size:13.5px;padding:7px 12px;border-radius:6px;cursor:pointer;font-family:inherit}
  #tgDlg button:hover{background:#232e3c} #tgDlg button.dg{color:#e17076}
  #tgDlg .fl{max-height:300px;overflow:auto;margin:6px 0} #tgDlg .fl label{padding:3px 2px}
  #tgDlg input[type=text]{width:100%;box-sizing:border-box;background:#242f3d;border:none;border-radius:8px;color:#f5f5f5;padding:7px 10px;font-size:13.5px;outline:none}
  `;
  document.head.appendChild(css);

  // ---------- кнопка в шапке — после «Дети» / «Камеры»
  const btn = document.createElement("button");
  btn.id = "tgBtn"; btn.type = "button"; btn.innerHTML = "Телеграм<b hidden></b>";
  btn.title = "Telegram: личные переписки, ответ с подсказкой ИИ (отправка — только кнопкой «Отправить»)";
  function place() {
    const after = $("kdBtn") || $("ccBtn") || $("finBtn") || $("schBtn") || $("brBtn");
    if (after && after.parentNode) { if (btn.previousSibling !== after) after.after(btn); }
    else if (!btn.parentNode) { const h = document.querySelector("header"); if (h) h.appendChild(btn); }
  }
  place(); setTimeout(place, 1800); setTimeout(place, 4500); setTimeout(place, 8000);

  const box = document.createElement("aside");
  box.id = "tgBox"; box.hidden = true;
  box.innerHTML = `
    <div class="main">
      <div class="left">
        <div class="flt"><input type="text" class="q" placeholder="Поиск"></div>
        <div class="tabs"><button class="chip on" data-f="all" type="button">Все</button><button class="chip" data-f="unread" type="button">Непрочитанные</button></div>
        <div class="list"></div>
        <div class="tasks" hidden></div>
      </div>
      <div class="right">
        <div class="rh"><span class="hav"></span><div><div class="nm">Телеграм</div><div class="stt">Выберите переписку слева</div></div><span class="sp"></span>
          <button class="fb ex" type="button" hidden title="ИИ найдёт в этой переписке просьбы и договорённости со сроками">Задачи из переписки</button>
          <button class="ib cal" type="button" hidden title="Аудиозвонок: откроется Telegram — нажмите трубку">📞</button>
          <button class="ib cal" type="button" hidden title="Видеозвонок: откроется Telegram — нажмите камеру">🎥</button>
          <button class="ib rf" type="button" title="Обновить">⟳</button>
          <button class="ib cl" type="button" title="Закрыть (окно Джарвиса вернётся как было)">✕</button></div>
        <div class="msgs"><div class="empty">Переписка откроется здесь. Прочитанной она не помечается — в Телеграме останется непрочитанной.</div></div>
        <div class="note" hidden></div>
        <div class="vars"></div>
        <div class="rbar" hidden><span class="ic">↩</span><div class="rt"><b></b><span></span></div><button class="ib rx" type="button" title="Отменить">✕</button></div>
        <div class="sbar" hidden><span class="sc"></span><span class="sp"></span><button class="fb s-copy" type="button">Копировать</button>
          <button class="fb s-fwd" type="button">Переслать</button><button class="fb s-save" type="button">Сохранить файлы</button>
          <button class="fb s-del" type="button">Удалить</button><button class="fb s-x" type="button">Отмена</button></div>
        <div class="up" hidden><div class="ul"></div><input type="text" class="ucap" placeholder="Подпись…">
          <label class="uf"><input type="checkbox" class="uasfile"> Отправить как файл (без сжатия)</label>
          <div class="ub"><span class="upr"></span><span class="sp"></span><button class="fb ux" type="button">Отмена</button><button class="fb pr us" type="button">Отправить</button></div></div>
        <div class="vrec" hidden><span class="vt">Голосовое</span><audio controls></audio>
          <button class="fb vno" type="button">Отменить</button><button class="fb pr vsend" type="button">Отправить голосовое</button></div>
        <div class="cmp" hidden><button class="mic clip" type="button" title="Прикрепить файлы (или перетащите их в окно, или Ctrl+V картинку)">📎</button><input type="file" class="fpick" multiple hidden><button class="mic vmic" type="button" title="Записать голосовое (нажмите ещё раз, чтобы остановить). Отправится только кнопкой «Отправить голосовое»">🎤</button><textarea class="txt" placeholder="Написать сообщение… (уйдёт только по кнопке «Отправить»)"></textarea>
          <div class="col"><button class="fb sg" type="button" title="ИИ предложит 2–3 варианта по переписке (если в поле есть текст — учтёт его как подсказку)">Подсказать ответ</button>
          <button class="fb pr snd" type="button">Отправить</button></div></div>
      </div>
    </div>`;
  document.body.appendChild(box);
  const Q = (s) => box.querySelector(s);
  const S = { on: false, filter: "all", chats: [], sel: null, selName: "", personal: false, timer: 0, hist: 0, sig: "", lsig: "" };

  // ---------- раскладка (зовёт JLAY.apply в index.html) — как «Дети»/«Финансы»: разговор слева, Телеграм посередине
  window.JTG = {
    get on() { return S.on; },
    layout: function (D, A, GAP) {
      const r = D.rightp || null;
      if (A.w < 760) { place2({ x: A.x, y: A.y, w: A.w, h: A.h }); return {}; }
      const right = r ? r.x - GAP : A.x + A.w;
      let cw = Math.max(300, Math.min(440, Math.round(A.w * 0.26)));
      if (right - A.x - cw - GAP < 560) cw = Math.max(260, right - A.x - GAP - 560);
      const out = { chat: { x: A.x, y: A.y, w: cw, h: A.h } };
      if (r) out.rightp = r;
      const bx = A.x + cw + GAP;
      place2({ x: bx, y: A.y, w: Math.max(360, right - bx), h: A.h });
      return out;
    },
    open: () => setOn(true), close: () => setOn(false),
  };
  function place2(r) { const s = box.style; s.left = r.x + "px"; s.top = r.y + "px"; s.width = r.w + "px"; s.height = r.h + "px"; }
  function relayout() { if (window.JLAY && typeof JLAY.apply === "function") { try { JLAY.apply(); } catch (e) { console.warn(e); } } }

  async function api(op, body) {
    const r = await fetch("/api/telegram/" + op, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    let j = null; try { j = await r.json(); } catch (e) { /* пусто */ }
    if (!r.ok || !j || j.ok === false) throw new Error((j && j.error) || ("HTTP " + r.status));
    return j;
  }
  function status(t, err) { const s = Q(".rh .stt"); s.textContent = t || ""; s.classList.toggle("err", !!err); }
  function avatar(c, small) {
    const st = `background:${COLORS[Math.abs(Number(c.id)) % COLORS.length]}` + (small ? ";width:38px;height:38px;font-size:14px" : "");
    const img = c.photo ? `<img src="/api/telegram/avatar/${Number(c.id)}?v=${Number(c.photo)}" alt="" onerror="this.remove()">` : "";
    return `<div class="av" style="${st}">${esc(initials(c.name))}${img}</div>`;
  }

  // ---------- чаты: только личные, закреплённые сверху в порядке Telegram, дальше по дате
  async function loadChats() {
    try {
      const j = await api("chats", { limit: 150 });
      S.chats = j.items || [];
      drawChats(); badge();
    } catch (e) { status("⚠ " + e.message, true); }
  }
  function badge() {
    const n = S.chats.filter((c) => c.unread && !c.muted).reduce((a, c) => a + c.unread, 0);
    const b = btn.querySelector("b"); b.hidden = !n; b.textContent = n > 99 ? "99+" : n;
  }
  function drawChats() {
    const q = Q(".q").value.trim().toLowerCase();
    let items = S.chats;
    if (S.filter === "unread") items = items.filter((c) => c.unread);
    if (q) items = items.filter((c) => c.name.toLowerCase().includes(q));
    items = items.slice().sort((a, b) => (b.pinned - a.pinned) || (a.pinned && b.pinned ? a.order - b.order : (b.t - a.t)));
    const sig = JSON.stringify([items, S.sel]);
    if (sig === S.lsig) return;
    S.lsig = sig;
    const list = Q(".list");
    if (!items.length) { list.innerHTML = `<div class="empty">${S.filter === "unread" ? "Непрочитанных нет 👍" : "Переписок не найдено"}</div>`; return; }
    list.innerHTML = items.map((c) => `<div class="ci${c.id === S.sel ? " sel" : ""}" data-id="${c.id}">${avatar(c)}
      <div class="g"><div class="row"><span class="n">${c.important ? "★ " : ""}${esc(c.name)}</span><span class="tt">${c.t ? hm(c.t) : ""}</span></div>
      <div class="row"><span class="l">${c.out ? "<i>Вы: </i>" : ""}${esc(c.last)}</span>${c.unread ? `<span class="u${c.muted ? " mu" : ""}">${c.unread}</span>` : (c.pinned ? '<span class="pin" title="Закреплён">📌</span>' : "")}</div></div></div>`).join("");
    list.querySelectorAll(".ci").forEach((el) => el.addEventListener("click", () => openChat(Number(el.dataset.id))));
  }

  // ---------- переписка
  async function openChat(id) {
    S.sel = id; S.sig = ""; drawChats();
    const c = S.chats.find((x) => x.id === id);
    Q(".rh .nm").textContent = c ? c.name : "…"; status("загрузка…");
    Q(".hav").innerHTML = c ? avatar(c, true) : "";
    Q(".vars").innerHTML = ""; Q(".txt").value = ""; Q(".note").hidden = true; stopPlayer();
    if (R.rec && R.rec.state === "recording") R.rec.stop();
    resetRec(); barOff(); selMode(false); clearFiles();
    Q(".msgs").innerHTML = '<div class="empty">Загружаю…</div>';
    await loadHistory(true);
  }
  function dayLabel(t) {
    const d = new Date(t * 1000), n = new Date();
    if (d.toDateString() === n.toDateString()) return "Сегодня";
    const y = new Date(n); y.setDate(n.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return "Вчера";
    return d.toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: d.getFullYear() === n.getFullYear() ? undefined : "numeric" });
  }
  async function loadHistory(scroll) {
    if (!S.sel) return;
    const id = S.sel;
    try {
      const j = await api("history", { id, limit: 50 });
      if (id !== S.sel) return;
      S.selName = j.name; S.personal = !!j.personal;
      Q(".hav").innerHTML = avatar({ id: j.id, name: j.name, photo: j.photo }, true);
      Q(".rh .nm").textContent = j.name; status("личная переписка · последние " + j.items.length);
      { const c = (S.chats || []).find((x) => x.id === S.sel);
        document.querySelectorAll("#tgBox .rh .cal").forEach((b) => { b.hidden = !!(c && c.kind && c.kind !== "личный"); }); }
      Q(".ex").hidden = !j.personal;
      if (Q(".vrec").hidden) Q(".cmp").hidden = false;
      const sig = JSON.stringify(j.items.map((m) => [m.id, m.text, m.pinned, m.edited]));
      if (sig === S.sig || (player && !player.paused)) return;
      S.sig = sig;
      const box2 = Q(".msgs");
      const atEnd = box2.scrollHeight - box2.scrollTop - box2.clientHeight < 60;
      S.items = {}; j.items.forEach((m) => { S.items[m.id] = m; });
      let html = "", last = "";
      for (const m of j.items) {
        const dl = dayLabel(m.t);
        if (dl !== last) { html += `<div class="day">${esc(dl)}</div>`; last = dl; }
        html += bubble(m, id);
      }
      box2.innerHTML = html || '<div class="empty">Сообщений нет</div>';
      if (scroll || atEnd) box2.scrollTop = box2.scrollHeight;
    } catch (e) { Q(".msgs").innerHTML = `<div class="empty">⚠ ${esc(e.message)}</div>`; status(""); }
  }

  // ---------- вложения: голосовые, фото, видео, кружки, стикеры, файлы
  const durS = (s) => { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  const kb = (b) => b > 1048576 ? (b / 1048576).toFixed(1) + " МБ" : Math.max(1, Math.round(b / 1024)) + " КБ";
  const murl = (chat, mid, thumb) => `/api/telegram/media/${Number(chat)}/${Number(mid)}${thumb ? "?t=1" : ""}`;
  function bars(w) {
    let a = (w && w.length ? w : Array.from({ length: 40 }, () => 6)).slice();
    const n = 40, out = [];
    for (let i = 0; i < n; i++) out.push(a[Math.floor(i * a.length / n)] || 0);
    return out.map((v) => `<i style="height:${Math.max(2, Math.round(v / 31 * 24))}px"></i>`).join("");
  }
  function mediaHtml(m, chat) {
    const x = m.mi;
    if (!x) return m.media ? `<span class="md">${esc(m.media)}</span> ` : "";
    const id = Number(m.id);
    if (x.type === "voice" || x.type === "audio")
      return `<div class="vc" data-src="${murl(chat, id)}" data-dur="${Number(x.dur || 0)}"><button class="pb" type="button">▶</button>
        <div><div class="wv">${bars(x.wave)}</div><div class="vd">${durS(x.dur)}${x.type === "audio" && x.name ? " · " + esc(x.name) : ""}</div></div>
        ${x.type === "voice" ? `<button class="trb" type="button" data-mid="${id}" title="Расшифровать в текст">→A</button>` : ""}</div>
        ${x.type === "voice" ? `<div class="trx" data-for="${id}"${m.tr ? "" : " hidden"}>${esc(m.tr || "")}</div>` : ""}`;
    if (x.type === "photo" || x.type === "image")
      return `<img class="ph" loading="lazy" src="${murl(chat, id, true)}" data-full="${murl(chat, id)}" data-kind="img" alt="">`;
    if (x.type === "video" || x.type === "gif" || x.type === "round")
      return `<div class="vw${x.type === "round" ? " round" : ""}" data-full="${murl(chat, id)}" data-kind="video">${x.thumb ? `<img class="ph" loading="lazy" src="${murl(chat, id, true)}" alt="">` : '<div class="ph"></div>'}
        <span class="pl">▶</span>${x.dur ? `<span class="du">${durS(x.dur)}</span>` : ""}${x.type === "round" ? `<button class="trb" type="button" data-mid="${id}" title="Расшифровать в текст">→A</button>` : ""}</div>
        ${x.type === "round" ? `<div class="trx" data-for="${id}"${m.tr ? "" : " hidden"}>${esc(m.tr || "")}</div>` : ""}`;
    if (x.type === "sticker") return `<img class="ph" loading="lazy" src="${murl(chat, id)}" alt="стикер">`;
    if (x.type === "sticker_anim") return `<span style="font-size:40px">🙂</span>`;
    return `<a class="fd" href="${murl(chat, id)}" target="_blank" rel="noopener"><span class="fi">📄</span><span>${esc(x.name || "файл")}<small>${x.size ? kb(x.size) : ""}</small></span></a>`;
  }
  function bubble(m, chat) {
    const x = m.mi, rich = x && x.type !== "doc" && x.type !== "voice" && x.type !== "audio";
    const cls = ["m", m.out ? "o" : "i"];
    if (x) cls.push("hasmedia");
    if (x && m.text) cls.push("withcap");
    if (x && x.type === "round") cls.push("round");
    if (x && (x.type === "sticker" || x.type === "sticker_anim")) cls.push("stk");
    if (M.picked.has(m.id)) cls.push("pick");
    const cap = m.text ? (x ? `<div class="cap">${esc(m.text)}</div>` : esc(m.text)) : "";
    const q = m.reply && S.items[m.reply] ? S.items[m.reply] : null;
    const quote = m.reply ? `<div class="rq" data-go="${Number(m.reply)}"><b>${q ? esc(q.out ? "Вы" : q.from) : "Ответ"}</b>${q ? esc((q.media ? q.media + " " : "") + q.text).slice(0, 90) : "сообщение выше"}</div>` : "";
    return `<div class="${cls.join(" ")}" data-id="${Number(m.id)}">${quote}${mediaHtml(m, chat)}${cap}<span class="t">${m.pinned ? "📌 " : ""}${m.edited ? "изм. " : ""}${tm(m.t)}</span></div>`;
  }
  let player = null, playerEl = null;
  function stopPlayer() {
    if (player) { player.pause(); player = null; }
    if (playerEl) { playerEl.querySelector(".pb").textContent = "▶"; playerEl.querySelectorAll(".wv i").forEach((i) => i.classList.remove("on")); playerEl = null; }
  }
  Q(".msgs").addEventListener("click", async (e) => {
    const tb = e.target.closest(".trb");
    if (tb) {
      e.stopPropagation();
      const mid = Number(tb.dataset.mid), out = Q(`.trx[data-for="${mid}"]`); if (!out) return;
      if (!out.hidden && !out.classList.contains("wait")) { out.hidden = true; return; }      // повторное нажатие — свернуть
      if (out.textContent.trim() && !out.classList.contains("wait")) { out.hidden = false; return; }
      out.hidden = false; out.classList.add("wait"); out.textContent = "расшифровываю…";
      const chat = S.sel;
      try {
        const j = await api("transcribe", { id: chat, mid });
        if (S.items[mid]) S.items[mid].tr = j.text;
        out.textContent = j.text || "(пусто)";
      } catch (err) { out.textContent = "⚠ " + err.message; }
      finally { out.classList.remove("wait"); }
      return;
    }
    const pb = e.target.closest(".vc");
    if (pb) {
      if (playerEl === pb) { if (player.paused) { player.play(); pb.querySelector(".pb").textContent = "❚❚"; } else { player.pause(); pb.querySelector(".pb").textContent = "▶"; } return; }
      stopPlayer();
      const a = new Audio(pb.dataset.src); player = a; playerEl = pb;
      const bs = pb.querySelectorAll(".wv i"), vd = pb.querySelector(".vd"), total = Number(pb.dataset.dur) || 0;
      pb.querySelector(".pb").textContent = "…";
      a.addEventListener("playing", () => { pb.querySelector(".pb").textContent = "❚❚"; });
      a.addEventListener("timeupdate", () => {
        const d = a.duration && isFinite(a.duration) ? a.duration : total, k = d ? a.currentTime / d : 0;
        bs.forEach((b, i) => b.classList.toggle("on", i / bs.length < k)); vd.textContent = durS(a.currentTime) + " / " + durS(d);
      });
      a.addEventListener("ended", stopPlayer);
      a.addEventListener("error", () => { status("⚠ голосовое не загрузилось", true); stopPlayer(); });
      a.play().catch(() => { status("⚠ не получилось включить голосовое", true); stopPlayer(); });
      return;
    }
    const v = e.target.closest("[data-full]");
    if (v && !e.target.closest("a")) {
      const ov = document.createElement("div"); ov.id = "tgView";
      ov.innerHTML = v.dataset.kind === "video" ? `<video controls autoplay src="${esc(v.dataset.full)}"></video>` : `<img src="${esc(v.dataset.full)}" alt="">`;
      ov.addEventListener("click", (ev) => { if (ev.target === ov || ev.target.tagName === "IMG") ov.remove(); });
      const vid = ov.querySelector("video"); if (vid) vid.addEventListener("error", () => { ov.innerHTML = '<div style="color:#fff">Видео не загрузилось (больше 300 МБ — откройте в Telegram)</div>'; });
      document.body.appendChild(ov);
    }
  });
  document.addEventListener("keydown", (e) => { const ov = $("tgView"); if (e.key === "Escape" && ov) ov.remove(); });

  // ---------- голосовое из окна: запись → прослушать → «Отправить голосовое» (только по нажатию пользователь)
  const R = { rec: null, chunks: [], blob: null, t0: 0, dur: 0, stream: null, wasPaused: true };
  function jarvisMic(pause) {      // на время записи — Джарвис не слушает (pauseRec/resumeRec из index.html)
    try {
      if (pause) { R.wasPaused = !!(0, eval)("typeof S !== 'undefined' && S.recPaused"); if (typeof pauseRec === "function") pauseRec(); }
      else if (!R.wasPaused && typeof resumeRec === "function") resumeRec();
    } catch (e) { console.warn(e); }
  }
  function resetRec() {
    R.blob = null; R.chunks = []; Q(".vrec").hidden = true; Q(".cmp").hidden = !S.sel;
    const au = Q(".vrec audio"); if (au.src) { URL.revokeObjectURL(au.src); au.removeAttribute("src"); }
  }
  Q(".vmic").addEventListener("click", async () => {
    const mic = Q(".vmic");
    if (R.rec && R.rec.state === "recording") { R.rec.stop(); return; }
    if (!S.sel) return;
    jarvisMic(true);
    try {
      R.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch (e) { jarvisMic(false); status("⚠ нет доступа к микрофону: " + e.message, true); return; }
    const type = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "";
    R.rec = new MediaRecorder(R.stream, type ? { mimeType: type } : undefined);
    R.chunks = []; R.t0 = Date.now(); R.chat = S.sel; R.chatName = S.selName;
    R.rec.ondataavailable = (ev) => { if (ev.data && ev.data.size) R.chunks.push(ev.data); };
    R.rec.onstop = () => {
      R.stream.getTracks().forEach((t) => t.stop()); jarvisMic(false);
      mic.classList.remove("rec"); mic.textContent = "🎤";
      R.dur = Math.max(1, Math.round((Date.now() - R.t0) / 1000));
      R.blob = new Blob(R.chunks, { type: R.rec.mimeType || "audio/webm" });
      if (R.blob.size < 500) { resetRec(); status("Запись пустая", true); return; }
      Q(".vrec audio").src = URL.createObjectURL(R.blob);
      Q(".vrec .vt").textContent = "Голосовое " + durS(R.dur) + " → " + R.chatName;
      Q(".vrec").hidden = false; Q(".cmp").hidden = true;
      status("Прослушайте и нажмите «Отправить голосовое» — или «Отменить»");
    };
    R.rec.start(250);
    mic.classList.add("rec"); mic.textContent = "■"; status("Идёт запись… нажмите ■, чтобы остановить");
  });
  Q(".vno").addEventListener("click", () => { resetRec(); status("Голосовое отменено"); });
  Q(".vsend").addEventListener("click", async () => {      // нажатие пользователь = подтверждение отправки
    if (!R.blob || !R.chat) return;
    const b = Q(".vsend"); b.disabled = true; b.textContent = "Отправляю…";
    try {
      const r = await fetch(`/api/telegram/voice?id=${Number(R.chat)}&dur=${R.dur}&ext=.webm`, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: R.blob });
      const j = await r.json().catch(() => null);
      if (!r.ok || !j || !j.ok) throw new Error((j && j.error) || ("HTTP " + r.status));
      const n = Q(".note"); n.hidden = false; n.textContent = "✓ Голосовое отправлено: " + R.chatName;
      resetRec(); S.sig = ""; loadHistory(true);
    } catch (e) { status("⚠ Голосовое не отправлено: " + e.message, true); }
    finally { b.disabled = false; b.textContent = "Отправить голосовое"; }
  });


  // ---------- меню по правой кнопке, диалоги, ответ, изменение, выделение, пересылка, файлы
  const M = { reply: 0, edit: 0, picked: new Set(), files: [] };
  function closeMenu() { const m = $("tgMenu"); if (m) m.remove(); }
  function showMenu(x, y, items) {
    closeMenu();
    const m = document.createElement("div"); m.id = "tgMenu";
    items.forEach((it) => {
      if (!it) return;
      if (it === "-") { m.appendChild(document.createElement("hr")); return; }
      const d = document.createElement("div"); d.className = "it" + (it.danger ? " dg" : "") + (it.sub ? " sub" : "");
      d.textContent = it.label;
      d.addEventListener("click", (e) => {
        e.stopPropagation();
        if (it.sub) { const r = d.getBoundingClientRect(); showMenu(r.right - 4, r.top, it.sub); return; }
        closeMenu(); it.fn();
      });
      m.appendChild(d);
    });
    document.body.appendChild(m);
    const r = m.getBoundingClientRect();
    m.style.left = Math.min(x, innerWidth - r.width - 6) + "px"; m.style.top = Math.min(y, innerHeight - r.height - 6) + "px";
  }
  document.addEventListener("click", (e) => { if (!e.target.closest("#tgMenu")) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
  function dialog(title, html, buttons) {            // своё окно-подтверждение (не alert)
    return new Promise((res) => {
      const d = document.createElement("div"); d.id = "tgDlg";
      d.innerHTML = `<div class="bx"><h3>${esc(title)}</h3>${html}<div class="bt"></div></div>`;
      const bt = d.querySelector(".bt");
      const done = (v) => { d.remove(); res(v); };
      buttons.forEach((b) => { const e = document.createElement("button"); e.type = "button"; e.textContent = b.label; if (b.danger) e.className = "dg"; e.onclick = () => done(b.value === undefined ? b.label : b.value); bt.appendChild(e); });
      d.addEventListener("click", (e) => { if (e.target === d) done(null); });
      document.body.appendChild(d);
      const inp = d.querySelector("input[type=text]"); if (inp) inp.focus();
    });
  }
  async function act(op, body, okText) {
    try {
      const j = await api(op, body);
      if (okText) status(typeof okText === "function" ? okText(j) : okText);
      S.lsig = ""; S.sig = ""; loadChats(); loadHistory(false);
      return j;
    } catch (e) { status("⚠ " + e.message, true); return null; }
  }
  function copy(text) { navigator.clipboard.writeText(text).then(() => status("Скопировано"), () => status("⚠ Не удалось скопировать", true)); }

  // --- меню чата
  Q(".list").addEventListener("contextmenu", (e) => {
    const el = e.target.closest(".ci"); if (!el) return;
    e.preventDefault();
    const c = S.chats.find((x) => x.id === Number(el.dataset.id)); if (!c) return;
    const id = c.id;
    showMenu(e.clientX, e.clientY, [
      { label: "Открыть", fn: () => openChat(id) },
      { label: c.pinned ? "Открепить" : "Закрепить", fn: () => act("chat_action", { id, op: c.pinned ? "unpin" : "pin" }, c.pinned ? "Откреплено" : "Закреплено") },
      c.unread ? { label: "Отметить прочитанным", fn: () => act("chat_action", { id, op: "read" }, "Отмечено прочитанным") }
        : { label: "Отметить непрочитанным", fn: () => act("chat_action", { id, op: "unread" }, "Отмечено непрочитанным") },
      c.muted ? { label: "Включить звук", fn: () => act("chat_action", { id, op: "unmute" }, "Звук включён") }
        : { label: "Без звука", sub: [
          { label: "На 1 час", fn: () => act("chat_action", { id, op: "mute", hours: 1 }, "Без звука на час") },
          { label: "На 8 часов", fn: () => act("chat_action", { id, op: "mute", hours: 8 }, "Без звука на 8 часов") },
          { label: "Навсегда", fn: () => act("chat_action", { id, op: "mute", hours: 0 }, "Без звука") }] },
      { label: "Архивировать", fn: () => act("chat_action", { id, op: "archive" }, "Чат в архиве") },
      "-",
      { label: "Очистить историю", danger: true, fn: async () => {
        if (await dialog("Очистить историю?", `<p>Вся переписка с «${esc(c.name)}» будет удалена у вас. Это нельзя отменить.</p>`,
          [{ label: "Отмена", value: false }, { label: "Очистить", value: true, danger: true }])) act("chat_action", { id, op: "clear" }, "История очищена");
      } },
      { label: "Удалить чат", danger: true, fn: async () => {
        if (await dialog("Удалить чат?", `<p>Чат с «${esc(c.name)}» будет удалён из вашего списка вместе с перепиской у вас. Это нельзя отменить.</p>`,
          [{ label: "Отмена", value: false }, { label: "Удалить", value: true, danger: true }])) {
          await act("chat_action", { id, op: "delete" }, "Чат удалён");
          if (S.sel === id) { S.sel = null; Q(".msgs").innerHTML = '<div class="empty">Чат удалён</div>'; Q(".cmp").hidden = true; }
        }
      } },
    ]);
  });

  // --- меню сообщения
  function barOff() { Q(".rbar").hidden = true; M.reply = 0; M.edit = 0; }
  function barOn(kind, m) {
    const b = Q(".rbar"); b.hidden = false;
    b.querySelector(".ic").textContent = kind === "edit" ? "✎" : "↩";
    b.querySelector("b").textContent = kind === "edit" ? "Изменение сообщения" : "Ответ " + (m.out ? "себе" : m.from);
    b.querySelector("span").textContent = ((m.media ? m.media + " " : "") + m.text).slice(0, 160);
    Q(".txt").focus();
  }
  Q(".rx").addEventListener("click", () => { if (M.edit) Q(".txt").value = ""; barOff(); });
  function editable(m) { return m.out && (Date.now() / 1000 - m.t) < 48 * 3600 && (m.text || m.mi); }
  async function delMsgs(ids) {
    const all = ids.map((i) => S.items[i]).filter(Boolean), mine = all.every((m) => m.out);
    const html = `<p>Удалить ${ids.length > 1 ? "сообщения (" + ids.length + ")" : "сообщение"}? Это нельзя отменить.</p>` +
      (mine ? `<label><input type="checkbox" class="rv"> Удалить также у «${esc(S.selName)}»</label>` : "");
    const box3 = { revoke: false };
    const p = dialog("Удалить", html, [{ label: "Отмена", value: false }, { label: "Удалить", value: true, danger: true }]);
    setTimeout(() => { const cb = document.querySelector("#tgDlg .rv"); if (cb) cb.onchange = () => { box3.revoke = cb.checked; }; }, 0);
    if (await p) { await act("msg_action", { id: S.sel, ids, op: "delete", revoke: box3.revoke }, "Удалено"); return true; }
    return false;
  }
  async function forward(ids) {
    const list = S.chats.map((c) => `<label data-n="${esc(c.name.toLowerCase())}"><input type="checkbox" value="${Number(c.id)}"> ${esc(c.name)}</label>`).join("");
    const p = dialog("Переслать", `<input type="text" class="fq" placeholder="Поиск"><div class="fl">${list}</div>`,
      [{ label: "Отмена", value: false }, { label: "Переслать", value: true }]);
    setTimeout(() => { const q = document.querySelector("#tgDlg .fq"); if (q) q.oninput = () => document.querySelectorAll("#tgDlg .fl label").forEach((l) => { l.hidden = !l.dataset.n.includes(q.value.toLowerCase()); }); }, 0);
    let to = [];
    const watch = setInterval(() => { const d = $("tgDlg"); if (d) to = [...d.querySelectorAll(".fl input:checked")].map((x) => Number(x.value)); }, 100);
    const ok = await p; clearInterval(watch);
    if (ok && to.length) await act("msg_action", { id: S.sel, ids, op: "forward", to }, "Переслано: " + to.length);
    return ok;
  }
  Q(".msgs").addEventListener("contextmenu", (e) => {
    const el = e.target.closest(".m[data-id]"); if (!el) return;
    e.preventDefault();
    const m = S.items[Number(el.dataset.id)]; if (!m) return;
    const ids = [m.id];
    showMenu(e.clientX, e.clientY, [
      { label: "Ответить", fn: () => { M.edit = 0; M.reply = m.id; barOn("reply", m); } },
      m.text ? { label: "Копировать текст", fn: () => copy(m.text) } : null,
      m.mi ? { label: "Сохранить файл в «Загрузки»", fn: () => act("msg_action", { id: S.sel, ids, op: "save" }, (j) => "Сохранено в " + j.folder) } : null,
      m.mi && m.mi.type !== "voice" ? { label: "Открыть файл", fn: () => window.open(`/api/telegram/media/${Number(S.sel)}/${Number(m.id)}`, "_blank") } : null,
      { label: "Переслать", fn: () => forward(ids) },
      { label: m.pinned ? "Открепить" : "Закрепить", fn: () => act("msg_action", { id: S.sel, ids, op: m.pinned ? "unpin" : "pin" }, m.pinned ? "Откреплено" : "Закреплено") },
      editable(m) ? { label: "Изменить", fn: () => { M.reply = 0; M.edit = m.id; Q(".txt").value = m.text; barOn("edit", m); } } : null,
      { label: "Выделить", fn: () => { selMode(true); togglePick(m.id); } },
      "-",
      { label: "Удалить", danger: true, fn: () => delMsgs(ids) },
    ]);
  });
  Q(".msgs").addEventListener("click", (e) => {
    const rq = e.target.closest(".rq");
    if (rq) { const t = Q(`.m[data-id="${Number(rq.dataset.go)}"]`); if (t) { t.scrollIntoView({ block: "center", behavior: "smooth" }); t.classList.add("flash"); setTimeout(() => t.classList.remove("flash"), 1300); } return; }
    if (!box.classList.contains("selmode")) return;
    const el = e.target.closest(".m[data-id]"); if (!el) return;
    e.stopPropagation(); togglePick(Number(el.dataset.id));
  }, true);

  // --- выделение нескольких
  function selMode(on) {
    box.classList.toggle("selmode", on); Q(".sbar").hidden = !on;
    if (!on) { M.picked.clear(); box.querySelectorAll(".m.pick").forEach((x) => x.classList.remove("pick")); }
    updSel();
  }
  function togglePick(id) {
    if (M.picked.has(id)) M.picked.delete(id); else M.picked.add(id);
    const el = Q(`.m[data-id="${id}"]`); if (el) el.classList.toggle("pick", M.picked.has(id));
    if (!M.picked.size) selMode(false); else updSel();
  }
  function updSel() { Q(".sbar .sc").textContent = "Выбрано: " + M.picked.size; }
  const picked = () => [...M.picked].sort((a, b) => a - b);
  Q(".s-x").addEventListener("click", () => selMode(false));
  Q(".s-copy").addEventListener("click", () => {
    copy(picked().map((i) => S.items[i]).filter(Boolean).map((m) => `[${tm(m.t)}] ${m.out ? "Вы" : m.from}: ${(m.media ? m.media + " " : "") + m.text}`).join("\n"));
  });
  Q(".s-fwd").addEventListener("click", async () => { if (await forward(picked())) selMode(false); });
  Q(".s-save").addEventListener("click", async () => { await act("msg_action", { id: S.sel, ids: picked(), op: "save" }, (j) => "Сохранено в " + j.folder); selMode(false); });
  Q(".s-del").addEventListener("click", async () => { if (await delMsgs(picked())) selMode(false); });

  // --- файлы: скрепка, перетаскивание, Ctrl+V → предпросмотр → «Отправить» (только по нажатию пользователь)
  const FMAX = 2 * 1024 * 1024 * 1024;
  function addFiles(list) {
    if (!S.sel) { status("Сначала выберите переписку", true); return; }
    for (const f of list) {
      if (f.size > FMAX) { status("⚠ " + f.name + " больше 2 ГБ — Telegram не примет", true); continue; }
      M.files.push({ f, url: /^image\//.test(f.type) ? URL.createObjectURL(f) : "" });
    }
    drawFiles();
  }
  function drawFiles() {
    const up = Q(".up"); up.hidden = !M.files.length; Q(".cmp").hidden = !!M.files.length || !S.sel;
    const ul = Q(".ul");
    ul.innerHTML = M.files.map((x, i) => `<div class="ui"><div class="th">${x.url ? `<img src="${x.url}" alt="">` : (/^video\//.test(x.f.type) ? "🎬" : "📄")}</div>
      <div class="nm2" title="${esc(x.f.name)}">${esc(x.f.name)}</div><div class="bar"><i></i></div><button class="rm" type="button" data-i="${i}" title="Убрать">✕</button></div>`).join("");
    ul.querySelectorAll(".rm").forEach((b) => b.addEventListener("click", () => { const x = M.files.splice(Number(b.dataset.i), 1)[0]; if (x && x.url) URL.revokeObjectURL(x.url); drawFiles(); }));
    const total = M.files.reduce((a, x) => a + x.f.size, 0);
    Q(".upr").textContent = M.files.length ? `Файлов: ${M.files.length}, ${kb(total)} → ${S.selName}` : "";
  }
  function clearFiles() { M.files.forEach((x) => x.url && URL.revokeObjectURL(x.url)); M.files = []; Q(".ucap").value = ""; Q(".uasfile").checked = false; drawFiles(); }
  Q(".clip").addEventListener("click", () => Q(".fpick").click());
  Q(".fpick").addEventListener("change", (e) => { addFiles([...e.target.files]); e.target.value = ""; });
  Q(".right").addEventListener("dragover", (e) => { if (S.sel && e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { e.preventDefault(); box.classList.add("drag"); } });
  Q(".right").addEventListener("dragleave", (e) => { if (!Q(".right").contains(e.relatedTarget)) box.classList.remove("drag"); });
  Q(".right").addEventListener("drop", (e) => { box.classList.remove("drag"); if (e.dataTransfer && e.dataTransfer.files.length) { e.preventDefault(); addFiles([...e.dataTransfer.files]); } });
  Q(".txt").addEventListener("paste", (e) => {
    const fs = [...(e.clipboardData ? e.clipboardData.items : [])].filter((i) => i.kind === "file").map((i) => i.getAsFile()).filter(Boolean);
    if (fs.length) { e.preventDefault(); addFiles(fs.map((f, i) => f.name && f.name !== "image.png" ? f : new File([f], `вставка_${Date.now()}_${i}.png`, { type: f.type }))); }
  });
  Q(".ux").addEventListener("click", () => { clearFiles(); status("Отправка файлов отменена"); });
  function uploadOne(x, el) {
    return new Promise((res, rej) => {
      const r = new XMLHttpRequest();
      r.open("POST", "/api/telegram/upload");
      r.setRequestHeader("Content-Type", "application/octet-stream");
      r.setRequestHeader("X-Name", encodeURIComponent(x.f.name || "file"));
      r.upload.onprogress = (e) => { if (e.lengthComputable && el) el.style.width = Math.round(e.loaded / e.total * 100) + "%"; };
      r.onload = () => { try { const j = JSON.parse(r.responseText); if (j.ok) res(j.token); else rej(new Error(j.error)); } catch (e) { rej(new Error("HTTP " + r.status)); } };
      r.onerror = () => rej(new Error("сеть"));
      r.send(x.f);
    });
  }
  Q(".us").addEventListener("click", async () => {         // нажатие пользователь = подтверждение отправки файлов
    if (!M.files.length || !S.sel) return;
    const b = Q(".us"); b.disabled = true; Q(".ux").disabled = true;
    const tokens = [];
    try {
      const bars2 = Q(".ul").querySelectorAll(".bar i");
      for (let i = 0; i < M.files.length; i++) {
        Q(".upr").textContent = `Загружаю ${i + 1} из ${M.files.length}…`;
        tokens.push(await uploadOne(M.files[i], bars2[i]));
      }
      Q(".upr").textContent = "Отправляю в Telegram…";
      const j = await api("send_files", { id: S.sel, tokens, caption: Q(".ucap").value.trim(), as_file: Q(".uasfile").checked, reply_to: M.reply || 0 });
      const n = Q(".note"); n.hidden = false; n.textContent = `✓ Отправлено файлов: ${j.sent} → ${S.selName}`;
      M.reply = 0; barOff(); clearFiles(); S.sig = ""; loadHistory(true);
    } catch (e) {
      status("⚠ Файлы не отправлены: " + e.message, true);
      if (tokens.length) api("upload_cancel", { tokens }).catch(() => {});
      Q(".upr").textContent = "Ошибка — можно нажать «Отправить» ещё раз или «Отмена»";
    } finally { b.disabled = false; Q(".ux").disabled = false; }
  });

  Q(".sg").addEventListener("click", async () => {
    if (!S.sel) return;
    const b = Q(".sg"); b.disabled = true; b.textContent = "Думаю…";
    try {
      const j = await api("suggest", { id: S.sel, hint: Q(".txt").value.trim() });
      const v = Q(".vars");
      v.innerHTML = (j.variants || []).map((t) => `<button class="var" type="button">${esc(t)}</button>`).join("") || '<span class="empty">ИИ не предложил вариантов</span>';
      v.querySelectorAll(".var").forEach((el) => el.addEventListener("click", () => { Q(".txt").value = el.textContent; Q(".txt").focus(); }));
    } catch (e) { status("⚠ " + e.message, true); }
    finally { b.disabled = false; b.textContent = "Подсказать ответ"; }
  });

  Q(".snd").addEventListener("click", async () => {      // кнопка «Отправить» — подтверждение пользователь
    const text = Q(".txt").value.trim();
    if (!S.sel || !text) return;
    const b = Q(".snd"); b.disabled = true; b.textContent = "Отправляю…";
    try {
      if (M.edit) {
        await api("msg_action", { id: S.sel, ids: [M.edit], op: "edit", text });
        M.edit = 0; barOff();
      } else {
        await api("send", { id: S.sel, text, reply_to: M.reply || 0 });
        M.reply = 0; barOff();
      }
      Q(".txt").value = ""; Q(".vars").innerHTML = "";
      const n = Q(".note"); n.hidden = false; n.textContent = "✓ Отправлено: " + S.selName;
      S.sig = ""; await loadHistory(true);
    } catch (e) { status("⚠ Не отправлено: " + e.message, true); }
    finally { b.disabled = false; b.textContent = "Отправить"; }
  });

  // ---------- задачи из переписки
  async function loadTasks() {
    try { drawTasks((await api("tasks")).items || []); } catch (e) { /* молчим */ }
  }
  function drawTasks(items) {
    const t = Q(".tasks");
    t.hidden = !items.length;
    t.innerHTML = `<h4>Договорённости из переписки</h4>` + items.map((x) => `<div class="tk" data-id="${x.id}">
      ${esc(x.text)}<br><small>${esc(x.chat)}${x.when ? " · " + esc(x.when) : " · без срока"}</small>
      <div class="bt">${["calendar", "yougile", "notes"].map((k) => `<button class="fb${k === x.target ? " pr" : ""}" data-t="${k}" type="button">${TGT[k]}</button>`).join("")}
      <button class="fb" data-t="x" type="button" title="Не нужно">✕</button></div></div>`).join("");
    t.querySelectorAll(".tk").forEach((el) => el.querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
      const id = Number(el.dataset.id);
      b.disabled = true;
      try {
        if (b.dataset.t === "x") await api("task_dismiss", { id });
        else { const j = await api("task_add", { id, target: b.dataset.t }); status(j.text || "Добавлено"); }
      } catch (e) { status("⚠ " + e.message, true); }
      loadTasks();
    })));
  }
  Q(".ex").addEventListener("click", async () => {
    if (!S.sel) return;
    const b = Q(".ex"); b.disabled = true; b.textContent = "Ищу…";
    try {
      const j = await api("extract", { id: S.sel, name: S.selName });
      status((j.items || []).length ? "Нашёл договорённостей: " + j.items.length + " (слева внизу)" : "Договорённостей со сроками не нашёл");
      loadTasks();
    } catch (e) { status("⚠ " + e.message, true); }
    finally { b.disabled = false; b.textContent = "Задачи из переписки"; }
  });

  // ---------- открыть / закрыть (браузер, финансы и «Дети» вместе с Телеграмом не живут)
  function setOn(on) {
    if (on === S.on) return;
    if (on) ["brBtn", "finBtn", "kdBtn"].forEach((id) => { const b = $(id); if (b && b.classList.contains("on")) b.click(); });
    S.on = on; box.hidden = !on; btn.classList.toggle("on", on);
    document.body.classList.toggle("j-telegram", on);
    relayout();
    clearInterval(S.timer); clearInterval(S.hist);
    if (on) {
      S.lsig = ""; loadChats(); loadTasks(); setTimeout(loadChats, 8000);
      S.timer = setInterval(() => { loadChats(); loadTasks(); }, 30000);
      S.hist = setInterval(() => loadHistory(false), 12000);
    }
  }
  btn.addEventListener("click", () => setOn(!S.on));
  Q(".cl").addEventListener("click", () => setOn(false));
  document.querySelectorAll("#tgBox .rh .cal").forEach((b) => b.addEventListener("click", async () => {
    if (!S.sel) return;
    try { await api("open_call", { id: S.sel }); status("Открыл чат в Telegram — нажмите " + (b.textContent === "🎥" ? "камеру" : "трубку") + " вверху справа"); }
    catch (err) { status(err.message, true); }
  }));
  Q(".rf").addEventListener("click", () => { S.lsig = ""; loadChats(); loadTasks(); S.sig = ""; loadHistory(false); });
  Q(".q").addEventListener("input", drawChats);
  box.querySelectorAll(".chip[data-f]").forEach((b) => b.addEventListener("click", () => {
    S.filter = b.dataset.f; box.querySelectorAll(".chip[data-f]").forEach((x) => x.classList.toggle("on", x === b)); drawChats();
  }));
  new MutationObserver(() => {
    const c = document.body.classList;
    if (S.on && (c.contains("j-browser") || c.contains("j-finance") || c.contains("j-kids"))) setOn(false);
  }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  window.addEventListener("resize", () => { if (S.on) relayout(); });
})();
