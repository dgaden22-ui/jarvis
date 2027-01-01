// Режим «Браузер» в окне Джарвиса (23.11.2026). Браузер работает на сервере (browser_core.py): сюда приходят кадры
// страницы по /ws/browser, отсюда уходят мышь, прокрутка и клавиатура. Поэтому так же работает и окно Джарвиса,
// открытое с другого компьютера.
// В режиме: разговор — слева, браузер — посередине, правая колонка как была; «Сегодня», заметки, календарь, музыка
// и список чатов временно скрыты. Включается кнопкой «Браузер» в шапке или командой («Джарвис, открой ютуб…»).
// Если что-то пошло не так — удалите строку <script src="/static/browser_v1.js"> в index.html.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  const css = `
  #brBox{position:fixed;display:flex;flex-direction:column;z-index:4;bottom:auto;
    background:linear-gradient(180deg,rgba(6,22,38,.62),rgba(3,12,22,.45));border:1px solid rgba(70,200,255,.18);backdrop-filter:blur(4px)}
  #brBox[hidden],#brBox [hidden]{display:none!important}   /* иначе display:flex у заставки перебивает hidden */
  #brBox .bar{display:flex;align-items:center;gap:6px;padding:7px 8px 6px;flex:none}
  #brBox .ib{background:none;border:1px solid transparent;border-radius:6px;color:#cfefff;cursor:pointer;font:inherit;font-size:14px;
    width:28px;height:26px;display:inline-flex;align-items:center;justify-content:center;flex:none;padding:0}
  #brBox .ib:hover{border-color:rgba(70,200,255,.35);background:rgba(70,200,255,.08)}
  #brBox .ib.on{color:var(--accent)}
  #brBox .ib .jsvg{margin:auto}
  #brBox .star.on .jsvg{fill:currentColor}
  #brBox .ib.rl.stopping{color:var(--accent)}
  #brBox .prog{position:absolute;left:0;right:0;top:0;height:2px;z-index:3;pointer-events:none;opacity:0;transition:opacity .3s}
  #brBox .prog.on{opacity:1}
  #brBox .prog.done{opacity:0;transition-delay:.2s}
  #brBox .prog i{display:block;height:100%;width:0;background:var(--accent);box-shadow:0 0 8px var(--accent)}
  #brBox .tab .spin{width:14px;height:14px;flex:none;margin:1px;border-radius:50%;border:2px solid rgba(70,200,255,.2);
    border-top-color:var(--accent);animation:brSpin .8s linear infinite;box-sizing:border-box}
  @keyframes brSpin{to{transform:rotate(360deg)}}
  #brBox .agent{position:absolute;top:10px;right:10px;width:min(320px,70%);z-index:4;background:rgba(4,18,28,.93);
    border:1px solid rgba(255,184,107,.4);border-radius:8px;box-shadow:0 10px 30px rgba(0,0,0,.5);font-size:12.5px;color:#cfe8f5}
  #brBox .agent .ah{display:flex;align-items:center;gap:7px;padding:7px 8px 7px 11px}
  #brBox .agent .ah b{font-weight:400;font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--hot,#ffb86b)}
  #brBox .agent .ah small{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--dim,#7fa3b6);font-size:11px}
  #brBox .agent .dot{width:7px;height:7px;border-radius:50%;background:var(--hot,#ffb86b);flex:none;animation:brPulse 1.2s ease-in-out infinite}
  @keyframes brPulse{50%{opacity:.3}}
  #brBox .agent.fin{border-color:rgba(62,227,154,.45)}
  #brBox .agent.fin .ah b{color:var(--ok,#3ee39a)} #brBox .agent.fin .dot{background:var(--ok,#3ee39a);animation:none}
  #brBox .agent .ib{width:24px;height:22px;color:var(--muted)}
  #brBox .agent .astop{font:inherit;font-size:11.5px;border-radius:5px;padding:2px 9px;cursor:pointer;background:none;
    border:1px solid rgba(255,184,107,.5);color:var(--hot,#ffb86b)}
  #brBox .agent .astop:hover{background:rgba(255,184,107,.12)}
  #brBox .agent.fin .astop{display:none}
  #brBox .agent .al{display:flex;flex-direction:column;gap:4px;padding:0 11px 9px;border-top:1px solid rgba(255,184,107,.15);padding-top:7px}
  #brBox .agent.min .al{display:none}
  #brBox .agent .si{display:flex;gap:7px;align-items:flex-start;line-height:1.35;color:var(--dim,#7fa3b6)}
  #brBox .agent .si .jic,#brBox .agent .si i{flex:none;margin-top:2px;width:12px;font-style:normal;text-align:center}
  #brBox .agent .si span{overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
  #brBox .agent .si.cur{color:var(--text-hi,#e6f8ff)}
  #brBox .aw{flex:1;min-width:80px;position:relative;display:flex;align-items:center}
  #brBox .aw .lk{position:absolute;left:10px;top:50%;transform:translateY(-50%);display:flex;color:var(--muted);line-height:0}
  #brBox .aw .lk.warn{color:var(--warn)}
  #brBox .aw .pretty{position:absolute;left:31px;right:13px;top:0;bottom:0;display:none;align-items:center;pointer-events:none;
    font-size:12.5px;white-space:nowrap;overflow:hidden;-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 24px),transparent);
    mask-image:linear-gradient(90deg,#000 calc(100% - 24px),transparent)}
  #brBox .aw .pretty .h{color:var(--text-hi,#e6f8ff)}
  #brBox .aw .pretty .p,#brBox .aw .pretty .s{color:var(--dim,#7fa3b6)}
  #brBox .aw .pretty .s.warn{color:var(--warn)}
  #brBox .aw.pv .pretty{display:flex}
  #brBox .aw.pv .addr:not(:placeholder-shown){color:transparent}
  #brBox .addr{flex:1;width:100%;min-width:0;padding-left:30px!important;background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.22);border-radius:14px;
    color:#e6f8ff;font:inherit;font-size:12.5px;padding:5px 12px;outline:none}
  #brBox .addr:focus{border-color:var(--accent);background:rgba(70,200,255,.1)}
  #brBox .addr.load{background-image:linear-gradient(90deg,rgba(70,200,255,.18),rgba(70,200,255,.04));background-size:200% 100%;
    animation:brLoad 1.1s linear infinite}
  @keyframes brLoad{from{background-position:200% 0}to{background-position:0 0}}
  #brBox select{background:#071624;border:1px solid rgba(70,200,255,.25);border-radius:12px;color:#cfefff;font:inherit;font-size:11.5px;
    padding:3px 6px;outline:none;flex:none;max-width:150px}
  #brBox .bms{display:flex;gap:2px;padding:0 8px 5px;flex:none;overflow:hidden;align-items:center;min-height:24px}
  #brBox .bm.more{margin-left:auto;padding:3px 8px;font-size:13px;color:var(--accent)}
  #brBox .bm i.fd,#brBox .bmDrop i.fd{background:none;font-size:12px;line-height:14px}
  #brBox i.fd .jsvg{color:var(--warn,#ffd27a);opacity:.85}
  #brBox .bmDrop{position:absolute;z-index:7;width:280px;max-height:60vh;overflow-y:auto;background:#071624;border:1px solid rgba(70,200,255,.4);
    border-radius:8px;padding:4px;box-shadow:0 10px 30px rgba(0,0,0,.6)}
  #brBox .bmDrop .bd{display:flex;align-items:center;gap:8px;padding:5px 10px;font-size:12px;color:#cfefff;cursor:pointer;border-radius:5px;white-space:nowrap}
  #brBox .bmDrop .bd:hover{background:rgba(70,200,255,.12)}
  #brBox .bmDrop .bd span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis}
  #brBox .bmDrop .bd small{color:var(--muted)}
  #brBox .bmDrop .bd img,#brBox .bmDrop .bd i{width:14px;height:14px;flex:none;border-radius:3px;font-style:normal;font-size:9px;line-height:14px;text-align:center}
  #brBox .bmDrop .bd i:not(.fd){background:rgba(70,200,255,.25);color:#e6f8ff}
  #brBox .bmDrop .bd.back{color:var(--accent)}
  #brBox .bmDrop .bd.all{color:var(--muted);border-top:1px solid rgba(70,200,255,.15);border-radius:0;margin-top:3px}
  #brBox .bmDrop .bh{font-size:10.5px;letter-spacing:.12em;color:var(--muted);padding:5px 10px 3px;text-transform:uppercase}
  #brBox .bm{display:flex;align-items:center;gap:5px;max-width:160px;padding:3px 8px;border-radius:12px;font-size:11.5px;color:#cfefff;
    cursor:pointer;white-space:nowrap;flex:none;border:1px solid transparent;user-select:none}
  #brBox .bm:hover{background:rgba(70,200,255,.1);border-color:rgba(70,200,255,.25)}
  #brBox .bm span{overflow:hidden;text-overflow:ellipsis}
  #brBox .bm img,#brBox .bm i{width:14px;height:14px;flex:none;border-radius:3px}
  #brBox .bm i{font-style:normal;font-size:9px;line-height:14px;text-align:center;background:rgba(70,200,255,.25);color:#e6f8ff}
  #brBox .bm.drop{border-color:var(--accent)}
  #brBox .bm.hint{color:var(--muted);font-style:italic}
  #brBox .bmMenu{position:absolute;z-index:6;background:#071624;border:1px solid rgba(70,200,255,.4);border-radius:8px;padding:4px;
    box-shadow:0 10px 30px rgba(0,0,0,.6)}
  #brBox .bmMenu div{padding:6px 12px;font-size:12px;color:#cfefff;cursor:pointer;border-radius:5px;white-space:nowrap}
  #brBox .bmMenu div:hover{background:rgba(70,200,255,.12)}
  #brBox .star.on{color:#ffd36b}
  #brBox .hist{position:absolute;top:0;right:0;bottom:0;width:min(420px,92%);z-index:5;display:flex;flex-direction:column;
    background:#061420;border-left:1px solid rgba(70,200,255,.35);box-shadow:-12px 0 30px rgba(0,0,0,.5)}
  #brBox .hist .hh{display:flex;gap:6px;align-items:center;padding:8px;border-bottom:1px solid rgba(70,200,255,.15)}
  #brBox .hist .hh b{font-weight:400;letter-spacing:.2em;font-size:11px;color:var(--accent);margin-right:4px}
  #brBox .hist .hh input{flex:1;min-width:60px;background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.25);border-radius:12px;
    color:#e6f8ff;font:inherit;font-size:12px;padding:4px 10px;outline:none}
  #brBox .hist .hl{flex:1;overflow-y:auto;padding:4px 0}
  #brBox .hist .hd{font-size:10.5px;letter-spacing:.15em;color:var(--muted);text-transform:uppercase;padding:10px 12px 4px}
  #brBox .hist .hi{display:flex;align-items:center;gap:8px;padding:5px 10px 5px 12px;cursor:pointer;font-size:12px;color:#cfefff}
  #brBox .hist .hi:hover{background:rgba(70,200,255,.09)}
  #brBox .hist .hi .tm{color:var(--muted);font-size:11px;flex:none;width:36px}
  #brBox .hist .hi img,#brBox .hist .hi i.l{width:14px;height:14px;flex:none;border-radius:3px}
  #brBox .hist .hi i.l{font-style:normal;font-size:9px;line-height:14px;text-align:center;background:rgba(70,200,255,.25);color:#e6f8ff}
  #brBox .hist .hi .tx{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
  #brBox .hist .hi .tx small{color:var(--muted);margin-left:6px}
  #brBox .hist .hi .x{opacity:0;color:var(--muted);padding:0 4px;border-radius:3px}
  #brBox .hist .hi:hover .x{opacity:.8}
  #brBox .hist .hi .x:hover{opacity:1;background:rgba(255,255,255,.08);color:#ff9d8a}
  #brBox .hist .hf{display:flex;gap:6px;flex-wrap:wrap;padding:8px;border-top:1px solid rgba(70,200,255,.15)}
  #brBox .hist .hf button{font:inherit;font-size:11.5px;border-radius:12px;padding:3px 10px;cursor:pointer;background:none;
    border:1px solid rgba(70,200,255,.25);color:#cfefff}
  #brBox .hist .hf button:hover{border-color:#ff9d8a;color:#ff9d8a}
  #brBox .hist .empty{color:var(--muted);font-size:12px;padding:20px;text-align:center}
  #brBox .tabs{display:flex;align-items:flex-end;gap:0;padding:2px 8px 0;flex:none;height:30px;box-sizing:border-box;overflow:hidden}
  #brBox .tab{position:relative;display:flex;flex-direction:row;overflow:hidden;align-items:center;gap:7px;flex:1 1 0;min-width:0;max-width:220px;height:28px;box-sizing:border-box;
    padding:0 6px 0 10px;font-size:12px;color:var(--muted);border-radius:8px 8px 0 0;cursor:pointer;white-space:nowrap;user-select:none}
  #brBox .tab:not(.on):hover{background:rgba(70,200,255,.06);color:#cfefff}
  #brBox .tab:not(.on):not(:last-child)::after{content:"";position:absolute;right:0;top:8px;bottom:8px;width:1px;background:rgba(70,200,255,.18)}
  #brBox .tab.on{color:#e6f8ff;background:rgba(70,200,255,.13);box-shadow:inset 0 1px 0 rgba(70,200,255,.35)}
  #brBox .tab img,#brBox .tab .fl{width:16px;height:16px;flex:none;border-radius:3px}
  #brBox .tab .fl{font-style:normal;font-size:9.5px;line-height:16px;text-align:center;background:rgba(70,200,255,.25);color:#e6f8ff}
  #brBox .tab span{flex:1;min-width:0;overflow:hidden;text-overflow:clip;
    -webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 18px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 18px),transparent)}
  #brBox .tab .x{font-style:normal;flex:none;width:18px;height:18px;line-height:17px;text-align:center;border-radius:50%;opacity:.75;font-size:14px;color:#cfefff;cursor:pointer}
  #brBox .tab .x:hover{opacity:1;background:rgba(255,255,255,.12)}
  #brBox .tab.narrow{padding:0 4px;justify-content:center}
  #brBox .tab.narrow span,#brBox .tab.narrow:not(.on):not(:hover) .x{display:none}
  #brBox .tab.narrow:not(.on):hover img,#brBox .tab.narrow:not(.on):hover .fl{display:none}
  #brBox .tab.add{flex:none;width:28px;max-width:28px;justify-content:center;padding:0;color:var(--accent);font-size:16px;border-radius:50%;height:24px;margin:0 0 2px 4px}
  #brBox .tab.add::after{display:none}
  #brBox .ib.shield{position:relative;width:auto;padding:0 5px;gap:2px}
  #brBox .ib.shield b{font-weight:400;font-size:9.5px;background:#2a8;color:#021;border-radius:7px;padding:0 4px;line-height:13px}
  #brBox .ib.shield b:empty{display:none}
  #brBox .ib.shield.off{opacity:.45}
  #brBox .pop{position:absolute;top:6px;right:6px;width:min(380px,92%);max-height:calc(100% - 12px);overflow-y:auto;z-index:6;background:#061420;
    border:1px solid rgba(70,200,255,.4);border-radius:10px;box-shadow:0 14px 40px rgba(0,0,0,.6);padding:6px 0;font-size:12px;color:#cfefff}
  #brBox .pop .ph{font-size:10.5px;letter-spacing:.2em;color:var(--accent);padding:6px 14px 8px}
  #brBox .pop .pd{color:var(--muted);padding:6px 14px;font-size:11.5px;line-height:1.4}
  #brBox .pop .pd.lnk{color:var(--accent);cursor:pointer}
  #brBox .pop .pr{display:flex;align-items:center;gap:8px;padding:7px 14px;cursor:pointer}
  #brBox .pop .pr:hover,#brBox .pop .mi:hover,#brBox .pop .pe:hover{background:rgba(70,200,255,.09)}
  #brBox .pop .pr span{flex:1}
  #brBox .pop .sw i,#brBox .pop i.sw1{width:28px;height:15px;border-radius:8px;background:rgba(255,255,255,.15);position:relative;flex:none;cursor:pointer}
  #brBox .pop .sw i::after,#brBox .pop i.sw1::after{content:"";position:absolute;left:2px;top:2px;width:11px;height:11px;border-radius:50%;background:#9ab;transition:left .15s}
  #brBox .pop .sw.on i,#brBox .pop i.sw1.on{background:rgba(70,200,255,.55)}
  #brBox .pop .sw.on i::after,#brBox .pop i.sw1.on::after{left:15px;background:#e6f8ff}
  #brBox .pop .pl{max-height:220px;overflow-y:auto;margin:0 8px;border:1px solid rgba(70,200,255,.12);border-radius:6px}
  #brBox .pop .pi{display:flex;gap:8px;padding:3px 8px;font-size:11px;white-space:nowrap}
  #brBox .pop .pi small{color:var(--muted);width:58px;flex:none}
  #brBox .pop .pi span{overflow:hidden;text-overflow:ellipsis}
  #brBox .pop .pe{display:flex;align-items:center;gap:8px;padding:6px 10px 6px 14px}
  #brBox .pop .pe.dis img,#brBox .pop .pe.dis span{opacity:.45}
  #brBox .pop .pe.sure{background:rgba(255,120,100,.12)}
  #brBox .pop .pe img,#brBox .pop .pe i.l{width:18px;height:18px;flex:none;border-radius:4px}
  #brBox .pop .pe i.l{font-style:normal;text-align:center;line-height:18px;background:rgba(70,200,255,.25)}
  #brBox .pop .pe span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #brBox .pop .pf{display:flex;gap:6px;padding:8px 10px 4px 14px}
  #brBox .pop .pf input{flex:1;min-width:0;background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.25);border-radius:12px;color:#e6f8ff;
    font:inherit;font-size:11.5px;padding:4px 10px;outline:none}
  #brBox .pop .pf button{font:inherit;font-size:11.5px;border-radius:12px;padding:3px 10px;cursor:pointer;background:var(--accent);border:none;color:#04121c}
  #brBox .pop.menu{width:auto;min-width:220px;max-width:320px;padding:4px 0}
  #brBox .pop .mi{padding:6px 16px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #brBox .pop hr{border:none;border-top:1px solid rgba(70,200,255,.15);margin:4px 0}
  #brBox .find{position:absolute;top:6px;right:6px;z-index:6;display:flex;align-items:center;gap:4px;background:#061420;border:1px solid rgba(70,200,255,.4);
    border-radius:10px;padding:5px 6px 5px 10px;box-shadow:0 10px 30px rgba(0,0,0,.55)}
  #brBox .find input{width:200px;background:none;border:none;color:#e6f8ff;font:inherit;font-size:12.5px;outline:none}
  #brBox .find small{color:var(--muted);font-size:11px;min-width:48px;text-align:right}
  #brBox .find small.none{color:#ff9d8a}
  #brBox .view{position:relative;flex:1;margin:0 8px;border:1px solid rgba(70,200,255,.22);border-radius:6px;overflow:hidden;
    background:#020a12;min-height:120px}
  #brBox canvas{position:absolute;left:0;top:0;width:100%;height:100%;display:block;outline:none}
  #brBox textarea.kbd{position:absolute;left:-9999px;top:0;width:10px;height:10px;opacity:0}
  #brBox .cover{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:10px;
    color:var(--muted);font-size:12.5px;background:#020a12;text-align:center;padding:20px}
  #brBox .cover b{color:var(--accent);font-weight:400;letter-spacing:.3em;font-size:11px}
  #brBox .task{display:flex;gap:6px;align-items:center;padding:6px 8px 8px;flex:none}
  #brBox .task input{flex:1;background:rgba(70,200,255,.05);border:1px solid rgba(70,200,255,.2);border-radius:14px;color:#e6f8ff;
    font:inherit;font-size:12.5px;padding:6px 12px;outline:none}
  #brBox .task input:focus{border-color:var(--accent)}
  #brBox .task .st{font-size:11px;color:var(--muted);max-width:45%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  #brBox .task .st.run{color:#5dffb0}
  #brBox .task .stop{color:#ff9d8a}
  #brBox .toast{position:absolute;left:50%;bottom:14px;transform:translateX(-50%);background:#071624;border:1px solid rgba(70,200,255,.4);
    color:#e6f8ff;font-size:12px;padding:7px 14px;border-radius:16px;box-shadow:0 8px 24px rgba(0,0,0,.5);max-width:80%;z-index:3}
  #brBox .ask{position:absolute;left:50%;top:18px;transform:translateX(-50%);width:min(440px,90%);background:#071624;
    border:1px solid var(--accent);border-radius:10px;padding:14px 16px;box-shadow:0 14px 40px rgba(0,0,0,.65);z-index:4;color:#e6f8ff;font-size:12.5px}
  #brBox .ask .q{white-space:pre-wrap;line-height:1.4}
  #brBox .ask input{width:100%;box-sizing:border-box;margin-top:8px;background:rgba(70,200,255,.06);border:1px solid rgba(70,200,255,.3);
    border-radius:6px;color:#e6f8ff;font:inherit;padding:5px 8px}
  #brBox .ask .b{display:flex;gap:8px;justify-content:flex-end;margin-top:12px}
  #brBox .ask button{font:inherit;font-size:12px;border-radius:6px;padding:5px 14px;cursor:pointer;border:1px solid rgba(70,200,255,.3);background:none;color:#cfefff}
  #brBox .ask button.y{background:var(--accent);color:#04121c;border-color:var(--accent)}
  #brBtn{margin:0 0 0 6px;border-radius:16px;font-size:11.5px;padding:4px 10px;cursor:pointer;background:rgba(70,200,255,.06);
    border:1px solid rgba(70,200,255,.25);color:#cfefff;font-family:inherit;pointer-events:auto}
  #brBtn:hover,#brBtn.on{border-color:var(--accent);background:rgba(70,200,255,.14)}
  #brBtn.on{color:var(--accent)}
  `;
  const stl = document.createElement("style"); stl.textContent = css; document.head.appendChild(stl);

  // ---------- разметка
  const box = mk("aside", "", null); box.id = "brBox"; box.hidden = true;
  box.innerHTML = `
    <div class="bar">
      <button class="ib" data-a="back" title="Назад" data-ic="back">‹</button>
      <button class="ib" data-a="forward" title="Вперёд" data-ic="forward">›</button>
      <button class="ib rl" data-a="reload" title="Обновить" data-ic="reload">⟳</button>
      <div class="aw pv"><span class="lk"></span><input class="addr" spellcheck="false" placeholder="Адрес или запрос в Google"><div class="pretty"></div></div>
      <button class="ib star" title="Добавить страницу в закладки" data-ic="star">☆</button>
      <button class="ib hbtn" title="История (Ctrl+H)" data-ic="history">🕘</button>
      <button class="ib key" title="Заполнить логин и пароль (сохранённые в браузере)" data-ic="key">🔑</button>
      <button class="ib shield" title="Блокировка рекламы"><span data-ic="shield">🛡</span><b></b></button>
      <button class="ib exts" title="Расширения" data-ic="puzzle">🧩</button>
      <select class="eng" title="Кто выполняет задания в браузере"></select>
      <button class="ib zout" title="Мельче (Ctrl + колесо вниз)" data-ic="minus">−</button>
      <button class="ib zval" title="Масштаб: щёлкните — подобрать под ширину панели" style="width:auto;padding:0 4px;font-size:11px">авто</button>
      <button class="ib zin" title="Крупнее (Ctrl + колесо вверх)" data-ic="plus">+</button>
      <button class="ib dark" title="Тёмные сайты" data-ic="contrast">◐</button>
      <button class="ib ext" title="Открыть эту страницу в обычном Edge" data-ic="external">↗</button>
      <button class="ib more" title="Ещё: поиск, пароли, расширения…" data-ic="more">⋮</button>
      <button class="ib close" title="Закрыть браузер (окно вернётся как было)" data-ic="x">✕</button>
    </div>
    <div class="bms"></div>
    <div class="tabs"></div>
    <div class="view"><div class="prog"><i></i></div><canvas tabindex="-1"></canvas><textarea class="kbd" autocomplete="off" spellcheck="false"></textarea>
      <div class="cover"><b>БРАУЗЕР</b><span>Запускаю…</span></div>
      <div class="agent" hidden><div class="ah"><span class="dot"></span><b>Агент работает</b><small class="en"></small>
        <button class="ib amin" title="Свернуть" data-ic="minus">—</button><button class="astop" title="Остановить агента">Стоп</button></div>
        <div class="al"></div></div></div>
    <div class="task"><input placeholder="Задание браузеру: «перескажи видео», «найди 3 цены и сравни», «скачай PDF»… (Enter)">
      <span class="st"></span><button class="ib stop" title="Остановить агента" hidden data-ic="stop">■</button></div>`;
  document.body.appendChild(box);
  if (window.JIC) JIC.fill(box);                       // значки SVG вместо эмодзи (static/icons_v1.js, 10.12)
  const addr = box.querySelector(".addr"), tabsEl = box.querySelector(".tabs"), view = box.querySelector(".view");
  const cv = box.querySelector("canvas"), kbd = box.querySelector("textarea.kbd"), cover = box.querySelector(".cover");
  const eng = box.querySelector("select.eng"), darkB = box.querySelector(".dark"), taskIn = box.querySelector(".task input");
  const stEl = box.querySelector(".task .st"), stopB = box.querySelector(".task .stop");
  const g = cv.getContext("2d");
  const aw = box.querySelector(".aw"), lockEl = box.querySelector(".aw .lk"), prettyEl = box.querySelector(".aw .pretty");
  const progEl = box.querySelector(".prog"), progI = progEl.querySelector("i"), rlB = box.querySelector(".ib.rl");
  const agEl = box.querySelector(".agent"), agList = agEl.querySelector(".al"), agEn = agEl.querySelector(".en");

  // ---------- адрес: домен ярко, остальное тускло, замок для https (10.12)
  function addrPretty() {
    const v = addr.value || "";
    prettyEl.textContent = ""; lockEl.innerHTML = ""; lockEl.className = "lk"; lockEl.title = "";
    let u = null; try { u = /^https?:\/\//i.test(v) ? new URL(v) : null; } catch (_) { u = null; }
    if (!u) { prettyEl.append(mk("span", "h", v)); return; }
    const sec = u.protocol === "https:";
    if (window.JIC) JIC.set(lockEl, sec ? "lock" : "unlock", 13);
    lockEl.title = sec ? "Соединение защищено (https)" : "Соединение не защищено (http): не вводите здесь пароли";
    if (!sec) { lockEl.classList.add("warn"); prettyEl.append(mk("span", "s warn", "http://")); }
    prettyEl.append(mk("span", "h", u.host));
    const rest = (u.pathname === "/" ? "" : u.pathname) + u.search + u.hash;
    if (rest) prettyEl.append(mk("span", "p", rest));
  }

  // ---------- загрузка страницы: полоска сверху, кружок на вкладке, «Обновить» ↔ «Стоп» (10.12)
  // Сервер присылает meta.loading; до его ответа (сразу после щелчка) полоска включается заранее.
  let optT = 0, optUrl = "", progOn = false, progTimer = 0, progEvalT = 0;
  function loadOpt() { optT = Date.now(); optUrl = (B.meta && B.meta.url) || ""; loadEval(); }
  function loadEval() {
    const m = B.meta || {}, srvKnows = typeof m.loading === "boolean", srv = !!m.loading;
    if (optT) {
      const age = Date.now() - optT;
      if (srvKnows ? (srv || age > 1500) : ((m.url && m.url !== optUrl) || age > 6000)) optT = 0;
    }
    progSet(srv || !!optT);
    clearTimeout(progEvalT);
    if (optT) progEvalT = setTimeout(loadEval, 400);
  }
  function progSet(on) {
    if (on === progOn) return;
    progOn = on; clearTimeout(progTimer);
    if (on) {
      progEl.classList.remove("done"); progEl.classList.add("on");
      progI.style.transition = "none"; progI.style.width = "0"; void progI.offsetWidth;
      progI.style.transition = "width 8s cubic-bezier(.1,.7,.2,1)"; progI.style.width = "85%";
    } else {
      progI.style.transition = "width .2s ease"; progI.style.width = "100%"; progEl.classList.add("done");
      progTimer = setTimeout(() => { if (!progOn) { progEl.classList.remove("on", "done"); progI.style.width = "0"; } }, 500);
    }
    rlB.dataset.a = on ? "stop" : "reload";
    rlB.classList.toggle("stopping", on);
    rlB.title = on ? "Остановить загрузку" : "Обновить";
    if (window.JIC) JIC.set(rlB, on ? "x" : "reload"); else rlB.textContent = on ? "✕" : "⟳";
  }

  // ---------- плашка «Агент работает» над страницей: последние шаги и «Стоп» (10.12)
  let agSteps = [], agWas = false, agHideT = 0;
  try { if (localStorage.getItem("jarvis.brAgentMin") === "1") agEl.classList.add("min"); } catch (_) { }
  agEl.querySelector(".amin").addEventListener("click", () => {
    const m = agEl.classList.toggle("min");
    try { localStorage.setItem("jarvis.brAgentMin", m ? "1" : "0"); } catch (_) { }
  });
  agEl.querySelector(".astop").addEventListener("click", () => post("/api/browser/stop", {}).then((j) => toast((j && j.say) || "Останавливаю…")));
  function agDraw(a, engines) {
    const run = !!(a && a.browser);
    if (run) {
      clearTimeout(agHideT);
      if (!agWas) { agSteps = []; agEl.classList.remove("fin"); }
      const last = (a.steps && a.steps[a.steps.length - 1]) || "";
      if (last && agSteps[agSteps.length - 1] !== last) { agSteps.push(String(last)); agSteps = agSteps.slice(-5); }
      const en = (engines || []).find((x) => x.id === a.engine);
      agEn.textContent = en ? en.name : (a.engine || "");
      agEl.querySelector(".ah b").textContent = "Агент работает";
      agEl.hidden = false;
    } else if (agWas) {
      agEl.classList.add("fin"); agEl.querySelector(".ah b").textContent = "Агент закончил";
      agHideT = setTimeout(() => { agEl.hidden = true; agEl.classList.remove("fin"); agSteps = []; }, 5000);
    }
    agWas = run;
    agList.innerHTML = "";
    if (!agSteps.length && run) agList.append(mk("div", "si cur", "Начинаю…"));
    agSteps.forEach((t, i) => {
      const cur = i === agSteps.length - 1 && run;
      const r = mk("div", "si" + (cur ? " cur" : ""));
      r.append(window.JIC && !cur ? JIC.el("check", "", 12) : mk("i", "", cur ? "›" : "✓"), mk("span", "", t));
      agList.append(r);
    });
  }

  // ---------- кнопка в шапке
  const btn = mk("button", "", "Браузер"); btn.id = "brBtn"; btn.type = "button"; btn.title = "Встроенный браузер";
  function placeBtn() {
    const ph = $("phoneBtn");
    if (ph && ph.parentNode) { if (btn.previousSibling !== ph) ph.after(btn); }
    else if (!btn.parentNode) { const h = document.querySelector("header"); if (h) h.appendChild(btn); }
  }
  placeBtn(); setTimeout(placeBtn, 1500);
  btn.addEventListener("click", () => setOn(!B.on, true));

  // ---------- раскладка: вызывается из JLAY.apply() (index.html)
  const B = { on: false, ws: null, meta: null, size: "", wantClose: false };
  window.JBR = {
    get on() { return B.on; },
    // 18.12: ссылка из чата — новая вкладка во встроенном браузере (если он закрыт — сначала открыть)
    open: function (url) {
      if (!url) return;
      if (window.JLOOK && JLOOK.on && JLOOK.where() !== "browser") JLOOK.go("browser");
      if (!B.on) setOn(true, true);
      if (B.ws && B.ws.readyState === 1) send({ t: "tab", a: "new", url: url });
      else B.pendingUrl = url;
    },
    layout: function (D, A, GAP) {
      const r = D.rightp || null;
      const right = r ? r.x - GAP : A.x + A.w;
      let cw = Math.max(300, Math.min(440, Math.round(A.w * 0.26)));
      if (right - A.x - cw - GAP < 380) cw = Math.max(260, right - A.x - GAP - 380);
      const out = { chat: { x: A.x, y: A.y, w: cw, h: A.h } };
      if (r) out.rightp = r;
      const bx = A.x + cw + GAP;
      place({ x: bx, y: A.y, w: Math.max(300, right - bx), h: A.h });
      return out;
    }
  };
  function place(r) {
    const s = box.style;
    s.left = r.x + "px"; s.top = r.y + "px"; s.width = r.w + "px"; s.height = r.h + "px";
  }
  function relayout() {
    if (window.JLAY && typeof JLAY.apply === "function") { try { JLAY.apply(); } catch (e) { console.warn(e); } }
  }

  function setOn(on, tellServer) {
    if (on === B.on) return;
    B.on = on; B.mine = !!(on && tellServer);         // браузер открыли в этом окне — страница под него
    box.hidden = !on;
    btn.classList.toggle("on", on);
    document.body.classList.toggle("j-browser", on);
    if (tellServer) post("/api/browser/show", { on: on });
    relayout();
    if (on) { connect(); setTimeout(() => cv.focus(), 100); try { bmLoad(); } catch (_) { } }
    else disconnect();
  }

  // ---------- связь
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
      .then((r) => r.json()).catch(() => ({}));
  }
  function send(m) {
    if (B.ws && B.ws.readyState === 1) {
      B.ws.send(JSON.stringify(m));
      if (m && (m.t === "nav" || m.t === "back" || m.t === "forward" || m.t === "reload" || (m.t === "tab" && m.url))) loadOpt();
    }
  }
  function connect() {
    if (B.ws) return;
    const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/browser");
    ws.binaryType = "blob";
    B.ws = ws; B.size = "";
    ws.onopen = () => {
      sendSize(true);
      if (B.pendingUrl) { const u = B.pendingUrl; B.pendingUrl = ""; setTimeout(() => send({ t: "tab", a: "new", url: u }), 400); }
    };
    ws.onmessage = (e) => {
      if (typeof e.data !== "string") { draw(e.data); return; }
      let d; try { d = JSON.parse(e.data); } catch (_) { return; }
      if (d.meta) meta(d.meta);
      if (d.cur) cv.style.cursor = d.cur === "auto" ? "default" : d.cur;
      if (d.note) toast(d.note);
      if (d.copy != null) { try { navigator.clipboard.writeText(d.copy); } catch (_) { } }
      if (d.ask) ask(d.ask);
      if (B.extra) try { B.extra(d); } catch (err) { console.warn(err); }
      if (d.asked) { const a = view.querySelector('.ask[data-id="' + d.asked + '"]'); if (a) a.remove(); }
    };
    ws.onclose = () => { B.ws = null; if (B.on) { coverText("Связь с браузером прервалась, подключаюсь снова…"); setTimeout(connect, 1500); } };
  }
  function disconnect() { const w = B.ws; B.ws = null; if (w) try { w.close(); } catch (_) { } }

  // ---------- кадры
  let drawing = false, nextBlob = null, lastBlob = null;
  function draw(blob) {
    lastBlob = blob;
    if (drawing) { nextBlob = blob; return; }
    drawing = true;
    createImageBitmap(blob).then((img) => {
      const W = cv.width, H = cv.height, m = B.meta || {};
      // 31.12: страница наша, но кадр видео короче (Edge не показал низ) — рисуем сверху 1:1, низ остаётся прежним.
      // Раньше такой кадр считался чужим: сдвигался вниз, и мышь попадала мимо (шестерёнка YouTube пропадала).
      if (B.pg && m.vw === B.pg[0] && m.vh === B.pg[1] && Math.abs(img.width - W) <= 3 && img.height < H - 3 && img.height > H * 0.6) {
        B.fit = null; g.drawImage(img, 0, 0);
        if (img.close) img.close();
        cover.hidden = true; return;
      }
      g.fillStyle = "#020a12"; g.fillRect(0, 0, W, H); if (Math.abs(img.width - W) <= 3 && Math.abs(img.height - H) <= 3) B.fit = null;
      // чёткий кадр приходит ровно в пикселях панели (±пара пикселей от округления) — рисуем 1:1, без растяжения,
      // иначе весь кадр пересчитывается и буквы мылятся; кадры трансляции другого размера — растягиваем как раньше
      if (Math.abs(img.width - W) <= 3 && Math.abs(img.height - H) <= 3) g.drawImage(img, 0, 0);
      else {                                         // страница другой формы (её ведёт другое окно или телефон) — вписываем целиком
        const s = Math.min(W / img.width, H / img.height), near = Math.abs(W / img.width / (H / img.height) - 1) < 0.015;
        const w = near ? W : Math.round(img.width * s), h = near ? H : Math.round(img.height * s);
        B.fit = near ? null : { x: (W - w) / 2, y: (H - h) / 2, w: w, h: h };
        g.imageSmoothingQuality = "high"; g.drawImage(img, (W - w) / 2, (H - h) / 2, w, h);
        if (!near) claim();
      }
      if (img.close) img.close();
      cover.hidden = true;
    }).catch(() => { }).finally(() => {
      drawing = false;
      if (nextBlob) { const b = nextBlob; nextBlob = null; draw(b); }
    });
  }
  // Страница одна на все окна. Если она чужой формы, а пользователь сейчас здесь — просим форму под это окно.
  let claimT = 0, touchT = Date.now();
  ["pointerdown", "pointermove", "keydown", "wheel"].forEach((n) => window.addEventListener(n, () => { touchT = Date.now(); }, { passive: true, capture: true }));
  function claim() {
    const now = Date.now();
    if (!B.on || !document.hasFocus() || now - claimT < 2500 || now - touchT > 60000) return;
    claimT = now; sendSize(true);
  }
  function coverText(t) { cover.hidden = false; cover.querySelector("span").textContent = t; }
  // Масштаб: страница строится под ширину ≈1280 px (как на обычном мониторе) и уменьшается до размера панели.
  // B.zoom — выбранный вручную (0.3…1.5), null — «авто» (под ширину панели).
  try { const z = parseFloat(localStorage.getItem("jarvis.brZoom")); B.zoom = z > 0 ? z : null; } catch (_) { B.zoom = null; }
  function zoom() {
    if (B.zoom) return B.zoom;
    return Math.max(0.3, Math.min(1, (view.clientWidth || 1280) / 1280));
  }
  function showZoom() {
    const b = box.querySelector(".zval");
    if (b) b.textContent = (B.zoom ? "" : "авто ") + Math.round(zoom() * 100) + "%";
  }
  function setZoom(z) {
    B.zoom = z ? Math.max(0.3, Math.min(1.5, Math.round(z * 20) / 20)) : null;
    try { localStorage.setItem("jarvis.brZoom", B.zoom ? String(B.zoom) : ""); } catch (_) { }
    showZoom(); sendSize(true);
  }
  function sendSize(force) {
    const w = Math.round(view.clientWidth), h = Math.round(view.clientHeight);
    if (!w || !h) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const nw = Math.round(w * dpr), nh = Math.round(h * dpr);
    if (cv.width !== nw || cv.height !== nh) { cv.width = nw; cv.height = nh; if (lastBlob) draw(lastBlob); }   // смена размера стирает холст
    const z = zoom();
    const pw = Math.round(w / z), ph = Math.round(h / z);
    const sig = pw + "x" + ph + "@" + dpr + ":" + cv.width + "x" + cv.height;
    showZoom();
    if (!force && sig === B.size) return;
    B.size = sig; B.pg = [pw, ph];
    send({ t: "size", w: pw, h: ph, dpr: dpr, cw: cv.width, ch: cv.height, focus: document.hasFocus() || B.mine }); B.mine = false;
  }
  window.addEventListener("focus", () => { if (B.on) sendSize(true); });
  let rsT = 0;
  new ResizeObserver(() => { clearTimeout(rsT); rsT = setTimeout(() => { if (B.on) sendSize(false); }, 250); }).observe(view);

  // ---------- состояние страницы
  function meta(m) {
    B.meta = m;
    if (m.error) coverText(m.error);
    if (document.activeElement !== addr) addr.value = (m.url && m.url !== "about:blank") ? m.url : "";
    addrPretty(); loadEval();
    tabsEl.innerHTML = "";
    const nt = (m.tabs || []).length;
    const tw = tabsEl.clientWidth || view.clientWidth || 0;
    const narrow = nt > 1 && tw > 0 && (tw - 40) / nt < 60;          // много вкладок — как в Chrome, остаются значки
    (m.tabs || []).forEach((t, i) => {
      const el = mk("div", "tab" + (i === m.active ? " on" : "") + (narrow ? " narrow" : ""));
      el.title = (t.title || "") + "\n" + t.url;
      const hn = host(t.url || "");
      if (t.loading) el.append(mk("i", "spin"));
      else if (hn) {
        const im = mk("img"); im.src = "https://favicon.yandex.net/favicon/" + hn; im.alt = "";
        im.onerror = () => im.replaceWith(mk("i", "fl", (t.title || hn).trim().charAt(0).toUpperCase()));
        el.append(im);
      } else el.append(mk("i", "fl", "•"));
      el.append(mk("span", "", t.title || t.url || "Новая вкладка"));
      el.addEventListener("auxclick", (e) => { if (e.button === 1) { e.preventDefault(); send({ t: "tab", a: "close", i: i }); } });
      const x = mk("i", "x", "×"); x.title = "Закрыть вкладку";
      x.onclick = (e) => { e.stopPropagation(); send({ t: "tab", a: "close", i: i }); };
      el.append(x);
      el.onclick = () => send({ t: "tab", a: "switch", i: i });
      tabsEl.append(el);
    });
    const add = mk("div", "tab add", "+"); add.title = "Новая вкладка (Ctrl+T)";
    add.onclick = () => { send({ t: "tab", a: "new" }); setTimeout(() => { addr.focus(); addr.select(); }, 300); };
    tabsEl.append(add);
    if (m.ab && B.shieldDraw) B.shieldDraw(m.ab);
    darkB.classList.toggle("on", !!m.dark);
    if (typeof starDraw === "function") try { starDraw(); } catch (_) { }
    darkB.title = m.dark ? "Тёмные сайты: включено (щёлкните, чтобы выключить)" : "Тёмные сайты: выключено";
  }

  // ---------- панель
  box.querySelectorAll(".bar [data-a]").forEach((b) => b.addEventListener("click", () => { send({ t: b.dataset.a }); cv.focus(); }));
  addr.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") { e.preventDefault(); send({ t: "nav", url: addr.value }); cv.focus(); }
    if (e.key === "Escape") { addr.value = (B.meta && B.meta.url) || ""; cv.focus(); }
  });
  addr.addEventListener("focus", () => { aw.classList.remove("pv"); setTimeout(() => addr.select(), 0); });
  addr.addEventListener("blur", () => { addrPretty(); aw.classList.add("pv"); });
  box.querySelector(".close").addEventListener("click", () => setOn(false, true));
  box.querySelector(".zin").addEventListener("click", () => { setZoom(zoom() + 0.1); cv.focus(); });
  box.querySelector(".zout").addEventListener("click", () => { setZoom(zoom() - 0.1); cv.focus(); });
  box.querySelector(".zval").addEventListener("click", () => { setZoom(null); cv.focus(); });
  box.querySelector(".ext").addEventListener("click", () => { const u = B.meta && B.meta.url; if (u && u !== "about:blank") window.open(u, "_blank"); });
  darkB.addEventListener("click", () => { const on = !(B.meta && B.meta.dark); coverText("Перезапускаю браузер…"); post("/api/browser/settings", { dark: on }); });
  eng.addEventListener("change", () => post("/api/browser/settings", { engine: eng.value }).then((j) => { if (j && j.error) toast(j.error); }));
  taskIn.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key !== "Enter" || !taskIn.value.trim()) return;
    e.preventDefault();
    const t = taskIn.value.trim(); taskIn.value = ""; taskIn.placeholder = "Отправляю…";
    post("/api/browser/task", { task: t }).then((j) => {
      taskIn.placeholder = "Задание браузеру… (Enter)";
      toast((j && (j.say || j.error)) || "Поручил.");
    });
  });
  stopB.addEventListener("click", () => post("/api/browser/stop", {}).then((j) => toast((j && j.say) || "Останавливаю…")));

  let toastT = 0;
  function toast(t) {
    let el = view.querySelector(".toast");
    if (!el) { el = mk("div", "toast"); view.append(el); }
    el.textContent = t; clearTimeout(toastT);
    toastT = setTimeout(() => el.remove(), 4500);
  }
  function ask(a) {
    const old = view.querySelector('.ask[data-id="' + a.id + '"]'); if (old) old.remove();
    const el = mk("div", "ask"); el.dataset.id = a.id;
    el.append(mk("div", "q", a.text));
    let inp = null;
    if (/ввести/.test(a.text)) { inp = mk("input"); inp.value = a.value || ""; el.append(inp); }
    const b = mk("div", "b");
    const no = mk("button", "", "Нет"), yes = mk("button", "y", "Да");
    b.append(no, yes); el.append(b);
    const done = (y) => { post("/api/browser/answer", { id: a.id, yes: y, value: inp ? inp.value : "" }); el.remove(); };
    no.onclick = () => done(false); yes.onclick = () => done(true);
    el.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    view.append(el);
    setTimeout(() => (inp || yes).focus(), 50);
  }

  // ---------- мышь
  const pos = (e) => { const r = cv.getBoundingClientRect(), z = zoom(), f = B.fit, m = B.meta || {};
    if (f && m.vw && r.width) { const k = cv.width / r.width; return { x: ((e.clientX - r.left) * k - f.x) / f.w * m.vw, y: ((e.clientY - r.top) * k - f.y) / f.h * m.vh }; }
    return { x: (e.clientX - r.left) / z, y: (e.clientY - r.top) / z }; };
  const mods = (e) => (e.altKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.metaKey ? 4 : 0) | (e.shiftKey ? 8 : 0);
  let held = false, moveRaf = 0, lastMove = null;
  cv.addEventListener("mousemove", (e) => {
    lastMove = Object.assign(pos(e), { mods: mods(e) });
    if (moveRaf) return;
    moveRaf = requestAnimationFrame(() => { moveRaf = 0; send(Object.assign({ t: "m", e: "move", held: held }, lastMove)); });
  });
  cv.addEventListener("mousedown", (e) => {
    e.preventDefault();
    // 19.12: сначала довести курсор до места нажатия (движение ждёт кадра и иначе уходит ПОСЛЕ нажатия)
    if (moveRaf) { cancelAnimationFrame(moveRaf); moveRaf = 0; }
    send(Object.assign({ t: "m", e: "move", held: false, mods: mods(e) }, pos(e)));
    held = e.button === 0;
    kbd.focus({ preventScroll: true });
    send(Object.assign({ t: "m", e: "down", b: e.button, c: e.detail || 1, mods: mods(e) }, pos(e)));
  });
  window.addEventListener("mouseup", (e) => {
    if (!B.on) return;
    if (e.target !== cv && !held) return;
    held = false;
    send(Object.assign({ t: "m", e: "up", b: e.button, c: e.detail || 1, mods: mods(e) }, pos(e)));
  });
  cv.addEventListener("contextmenu", (e) => e.preventDefault());
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    const k = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 600 : 1;
    if (e.ctrlKey) { setZoom(zoom() * (e.deltaY < 0 ? 1.1 : 0.9)); return; }   // Ctrl + колесо — масштаб
    send(Object.assign({ t: "w", dx: e.deltaX * k / zoom(), dy: e.deltaY * k / zoom(), mods: mods(e) }, pos(e)));
  }, { passive: false });
  cv.addEventListener("focus", () => kbd.focus({ preventScroll: true }));

  // ---------- клавиатура (через скрытое поле — так работают русская раскладка, вставка и набор)
  const SPECIAL = /^(Enter|Backspace|Tab|Escape|Delete|Insert|Home|End|PageUp|PageDown|Arrow(Up|Down|Left|Right)|F\d{1,2})$/;
  kbd.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.isComposing) return;
    const m = mods(e);
    const ctl = e.ctrlKey || e.metaKey || e.altKey;
    if (ctl && (e.code === "KeyC" || e.code === "KeyX")) {
      send({ t: "copy" });
      if (e.code === "KeyX") send({ t: "k", key: "KeyX", mods: m });
      e.preventDefault(); return;
    }
    if (ctl && e.code === "KeyV") return;                 // вставку отдаст событие paste
    if (ctl && !/^(Control|Alt|Shift|Meta)$/.test(e.key)) {
      const key = /^(Key|Digit)/.test(e.code) ? e.code : e.key;
      if (e.code === "KeyL") { e.preventDefault(); addr.focus(); return; }
      if (e.code === "KeyF" && B.findShow) { e.preventDefault(); B.findShow(true); return; }
      if (e.code === "Equal" || e.code === "NumpadAdd") { e.preventDefault(); setZoom(zoom() + 0.1); return; }
      if (e.code === "Minus" || e.code === "NumpadSubtract") { e.preventDefault(); setZoom(zoom() - 0.1); return; }
      if (e.code === "Digit0" || e.code === "Numpad0") { e.preventDefault(); setZoom(null); return; }
      if (e.code === "KeyT") { e.preventDefault(); send({ t: "tab", a: "new" }); setTimeout(() => addr.focus(), 300); return; }
      if (e.code === "KeyW") { e.preventDefault(); if (B.meta) send({ t: "tab", a: "close", i: B.meta.active }); return; }
      e.preventDefault(); send({ t: "k", key: key, mods: m }); return;
    }
    if (SPECIAL.test(e.key)) {
      e.preventDefault();
      if (e.key === "F5") { send({ t: "reload" }); return; }
      send({ t: "k", key: e.key, mods: m });
    }
  });
  kbd.addEventListener("input", (e) => { if (e.isComposing) return; if (kbd.value) { send({ t: "txt", s: kbd.value }); kbd.value = ""; } });
  kbd.addEventListener("compositionend", () => { if (kbd.value) { send({ t: "txt", s: kbd.value }); kbd.value = ""; } });
  kbd.addEventListener("paste", (e) => {
    e.preventDefault();
    const t = (e.clipboardData || window.clipboardData).getData("text");
    if (t) send({ t: "txt", s: t });
  });
  ["keyup", "keypress"].forEach((n) => kbd.addEventListener(n, (e) => e.stopPropagation()));

  // ---------- закладки (как панель закладок в Chrome): щелчок — открыть, колесо — в новой вкладке, правая кнопка — меню,
  // перетаскивание — порядок; ☆ в строке адреса — добавить/убрать текущую страницу
  const bmsEl = box.querySelector(".bms"), starB = box.querySelector(".star");
  let BM = [];
  const host = (u) => { try { return new URL(u).hostname; } catch (_) { return ""; } };
  async function bmLoad() { const j = await fetch("/api/browser/bookmarks").then((r) => r.json()).catch(() => null); if (j) { BM = j.items || []; bmDraw(); } }
  async function bmDo(body) { const j = await post("/api/browser/bookmarks", body); if (j && j.items) { BM = j.items; bmDraw(); } if (j && j.say) toast(j.say); }
  function bmFlat(list) { let o = []; (list || []).forEach((b) => { if (b.children) o = o.concat(bmFlat(b.children)); else o.push(b); }); return o; }
  const isFolder = (b) => !!b.children || String(b.url || "").startsWith("folder:");
  function bmIcon(b) {
    if (isFolder(b)) { const f = mk("i", "fd", "📁"); if (window.JIC) JIC.set(f, "folder", 14); return f; }
    const hn = host(b.url);
    if (!hn) return mk("i", "", "•");
    const im = mk("img"); im.src = "https://favicon.yandex.net/favicon/" + hn; im.alt = "";
    im.onerror = () => { const l = mk("i", "", (b.title || hn || "?").trim().charAt(0).toUpperCase()); im.replaceWith(l); };
    return im;
  }
  function bmDraw() {
    bmsEl.innerHTML = "";
    bmsEl.hidden = !BM.length;                   // нет закладок — ряд не занимает место
    BM.forEach((b, i) => {
      const el = mk("div", "bm" + (isFolder(b) ? " folder" : "")); el.title = isFolder(b) ? b.title : b.title + "\n" + b.url; el.draggable = true;
      el.append(bmIcon(b), mk("span", "", b.title || host(b.url)));
      el.addEventListener("click", (e) => { if (isFolder(b)) { bmDrop(b.children || [], el, b.title); return; } send({ t: "nav", url: b.url }); cv.focus(); });
      el.addEventListener("auxclick", (e) => { if (e.button === 1 && !isFolder(b)) { e.preventDefault(); send({ t: "tab", a: "new", url: b.url }); } });
      el.addEventListener("contextmenu", (e) => { e.preventDefault(); bmMenu(b, e); });
      el.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/plain", b.url); });
      el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("drop"); });
      el.addEventListener("dragleave", () => el.classList.remove("drop"));
      el.addEventListener("drop", (e) => { e.preventDefault(); el.classList.remove("drop"); const u = e.dataTransfer.getData("text/plain"); if (u && u !== b.url) bmDo({ action: "move", url: u, to: i }); });
      bmsEl.append(el);
    });
    // как в Chrome: что не влезло — под кнопкой «»» в конце ряда
    const more = mk("div", "bm more", "»"); more.title = "Остальные закладки";
    bmsEl.append(more);
    const W = bmsEl.clientWidth, els = [...bmsEl.querySelectorAll(".bm:not(.more)")];
    let cut = -1;
    if (W) els.forEach((el, i) => { if (cut < 0 && el.offsetLeft + el.offsetWidth > W - 30) cut = i; });
    if (cut >= 0) {
      els.slice(cut).forEach((el) => el.remove());
      const rest = BM.slice(cut);
      more.onclick = () => bmDrop(rest, more, "");
    } else more.remove();
    starDraw();
  }
  new ResizeObserver(() => { if (B.on && B.meta) meta(B.meta); }).observe(tabsEl);
  let bmRsT = 0;
  new ResizeObserver(() => { clearTimeout(bmRsT); bmRsT = setTimeout(() => { if (B.on && BM.length) bmDraw(); }, 200); }).observe(bmsEl);
  // выпадающий список папки (вложенные папки — тут же, со стрелкой назад)
  function bmDrop(list, anchor, title, back) {
    const old = box.querySelector(".bmDrop"); if (old) old.remove();
    const m = mk("div", "bmDrop"); const r = box.getBoundingClientRect(), a = anchor.getBoundingClientRect();
    m.style.left = Math.max(4, Math.min(a.left - r.left, r.width - 290)) + "px"; m.style.top = (a.bottom - r.top + 2) + "px";
    if (back) { const bk = mk("div", "bd back", "‹ " + back.title); bk.onclick = () => bmDrop(back.list, anchor, back.title, back.back); m.append(bk); }
    if (title) m.append(mk("div", "bh", title));
    if (!list.length) m.append(mk("div", "bh", "Папка пуста"));
    list.forEach((b) => {
      const it = mk("div", "bd" + (isFolder(b) ? " folder" : "")); it.title = isFolder(b) ? b.title : b.url;
      it.append(bmIcon(b), mk("span", "", b.title || host(b.url)));
      if (isFolder(b)) { it.append(mk("small", "", "›")); it.onclick = () => bmDrop(b.children || [], anchor, b.title, { list: list, title: title, back: back }); }
      else {
        it.onclick = () => { send({ t: "nav", url: b.url }); m.remove(); cv.focus(); };
        it.addEventListener("auxclick", (e) => { if (e.button === 1) { e.preventDefault(); send({ t: "tab", a: "new", url: b.url }); } });
      }
      it.addEventListener("contextmenu", (e) => { e.preventDefault(); bmMenu(b, e); });
      m.append(it);
    });
    const pages = list.filter((b) => !isFolder(b));
    if (pages.length > 1) {
      const all = mk("div", "bd all", "Открыть все (" + pages.length + ") в новых вкладках");
      all.onclick = () => { pages.forEach((b) => send({ t: "tab", a: "new", url: b.url })); m.remove(); };
      m.append(all);
    }
    box.append(m);
    setTimeout(() => document.addEventListener("mousedown", function h(ev) {
      if (!m.isConnected) { document.removeEventListener("mousedown", h); return; }
      if (!m.contains(ev.target) && !(box.querySelector(".bmMenu") || { contains: () => false }).contains(ev.target)) { m.remove(); document.removeEventListener("mousedown", h); }
    }), 0);
  }
  function starDraw() {
    const u = B.meta && B.meta.url;
    const on = !!(u && bmFlat(BM).some((b) => b.url === u));
    starB.classList.toggle("on", on); if (window.JIC) JIC.set(starB, "star"); else starB.textContent = on ? "★" : "☆";
    starB.title = on ? "Убрать из закладок" : "Добавить страницу в закладки";
  }
  function bmMenu(b, e) {
    const old = box.querySelector(".bmMenu"); if (old) old.remove();
    const m = mk("div", "bmMenu"); const r = box.getBoundingClientRect();
    m.style.left = (e.clientX - r.left) + "px"; m.style.top = (e.clientY - r.top + 6) + "px";
    const items = [];
    if (!isFolder(b)) { const a = mk("div", "", "Открыть в новой вкладке"); a.onclick = () => { send({ t: "tab", a: "new", url: b.url }); m.remove(); }; items.push(a); }
    else {
      const pages = (b.children || []).filter((x) => !isFolder(x));
      if (pages.length) { const a = mk("div", "", "Открыть все (" + pages.length + ")"); a.onclick = () => { pages.forEach((x) => send({ t: "tab", a: "new", url: x.url })); m.remove(); }; items.push(a); }
    }
    const rn = mk("div", "", "Переименовать");
    rn.onclick = () => {
      m.innerHTML = ""; const inp = mk("input"); inp.value = b.title;
      inp.style.cssText = "background:rgba(70,200,255,.08);border:1px solid rgba(70,200,255,.3);border-radius:5px;color:#e6f8ff;font:inherit;padding:4px 6px;margin:4px";
      inp.addEventListener("keydown", (ev) => { ev.stopPropagation(); if (ev.key === "Enter") { send({ t: "bm", a: "rename", url: b.url, title: inp.value.trim() || b.title }); m.remove(); } if (ev.key === "Escape") m.remove(); });
      m.append(inp); setTimeout(() => { inp.focus(); inp.select(); }, 20);
    };
    const del = mk("div", "", isFolder(b) ? "Удалить папку" : "Удалить"); del.onclick = () => { send({ t: "bm", a: "remove", url: b.url }); m.remove(); const d = box.querySelector(".bmDrop"); if (d) d.remove(); };
    const imp = mk("div", "", "Перенести закладки из Chrome/Edge (с папками)"); imp.onclick = () => { bmDo({ action: "import" }); m.remove(); };
    items.push(rn, del, imp);
    m.append(...items); box.append(m);
    setTimeout(() => document.addEventListener("mousedown", function h(ev) { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener("mousedown", h); } }), 0);
  }
  starB.addEventListener("click", () => {
    const u = B.meta && B.meta.url; if (!u || u === "about:blank") return;
    if (bmFlat(BM).some((b) => b.url === u)) send({ t: "bm", a: "remove", url: u });
    else bmDo({ action: "add", url: u, title: (B.meta.title || host(u)).slice(0, 40) });
  });
  bmLoad();

  // ---------- история (j60): /api/browser/history — что открывалось во встроенном браузере
  const histB = box.querySelector(".hbtn");
  let histEl = null, histQ = "", histT = 0;
  const pad = (n) => String(n).padStart(2, "0");
  function dayName(d) {
    const t = new Date(); t.setHours(0, 0, 0, 0);
    const x = new Date(d); x.setHours(0, 0, 0, 0);
    const k = Math.round((t - x) / 86400000);
    if (k === 0) return "Сегодня";
    if (k === 1) return "Вчера";
    return x.toLocaleDateString("ru-RU", { weekday: "long", day: "numeric", month: "long" });
  }
  async function histLoad() {
    if (!histEl) return;
    const list = histEl.querySelector(".hl");
    const j = await fetch("/api/browser/history?limit=500&q=" + encodeURIComponent(histQ)).then((r) => r.json()).catch(() => null);
    list.innerHTML = "";
    const items = (j && j.items) || [];
    if (!items.length) { list.append(mk("div", "empty", histQ ? "Ничего не нашлось." : "История пока пустая.")); return; }
    let lastDay = "";
    items.forEach((h) => {
      const d = new Date((h.t || 0) * 1000), dn = dayName(d);
      if (dn !== lastDay) { list.append(mk("div", "hd", dn)); lastDay = dn; }
      const el = mk("div", "hi"); el.title = (h.title || "") + "\n" + h.url;
      el.append(mk("span", "tm", pad(d.getHours()) + ":" + pad(d.getMinutes())));
      const hn = host(h.url);
      const im = mk("img"); im.alt = ""; im.src = "https://favicon.yandex.net/favicon/" + hn;
      im.onerror = () => im.replaceWith(mk("i", "l", (h.title || hn || "?").trim().charAt(0).toUpperCase()));
      el.append(im);
      const tx = mk("span", "tx", h.title || hn); tx.append(mk("small", "", hn)); el.append(tx);
      const x = mk("span", "x", "✕"); x.title = "Удалить из истории";
      x.addEventListener("click", (e) => { e.stopPropagation(); post("/api/browser/history", { action: "remove", url: h.url }).then(histLoad); });
      el.append(x);
      el.addEventListener("click", () => { send({ t: "nav", url: h.url }); histShow(false); cv.focus(); });
      el.addEventListener("auxclick", (e) => { if (e.button === 1) { e.preventDefault(); send({ t: "tab", a: "new", url: h.url }); } });
      list.append(el);
    });
  }
  function histShow(on) {
    if (!on) { if (histEl) histEl.remove(); histEl = null; histB.classList.remove("on"); return; }
    if (histEl) return;
    histEl = mk("div", "hist");
    const hh = mk("div", "hh"); hh.append(mk("b", "", "ИСТОРИЯ"));
    const q = mk("input"); q.placeholder = "Поиск по названию или адресу"; q.value = histQ; q.spellcheck = false;
    q.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape") histShow(false); });
    q.addEventListener("input", () => { histQ = q.value; clearTimeout(histT); histT = setTimeout(histLoad, 250); });
    const cl = mk("button", "ib", "✕"); cl.title = "Закрыть"; cl.onclick = () => { histShow(false); cv.focus(); };
    hh.append(q, cl);
    const hf = mk("div", "hf");
    const mkClear = (label, sec) => {
      const b = mk("button", "", label);
      b.onclick = () => {
        if (!b.dataset.sure) { b.dataset.sure = "1"; b.textContent = label + " — точно?"; setTimeout(() => { b.textContent = label; delete b.dataset.sure; }, 3000); return; }
        post("/api/browser/history", { action: "clear", since: sec ? Date.now() / 1000 - sec : 0 }).then(histLoad);
        b.textContent = label; delete b.dataset.sure;
      };
      return b;
    };
    hf.append(mkClear("Удалить за час", 3600), mkClear("за сегодня", Math.max(60, (Date.now() - new Date().setHours(0, 0, 0, 0)) / 1000)), mkClear("Очистить всё", 0));
    histEl.append(hh, mk("div", "hl"), hf);
    view.append(histEl);
    histB.classList.add("on");
    setTimeout(() => q.focus(), 50);
    histLoad();
  }
  histB.addEventListener("click", () => histShow(!histEl));
  box.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && (e.key === "h" || e.key === "H" || e.key === "р" || e.key === "Р")) {
      e.preventDefault(); e.stopPropagation(); histShow(!histEl);
    }
  }, true);


  // ---------- 10.12: щит (реклама), расширения, меню ⋮, меню правой кнопки, поиск по странице (Ctrl+F)
  const shieldB = box.querySelector(".shield"), extB = box.querySelector(".exts"), moreB = box.querySelector(".more");
  let popEl = null, popKind = "";
  function popClose() { if (popEl) popEl.remove(); popEl = null; popKind = ""; [shieldB, extB, moreB].forEach((b) => b && b.classList.remove("on")); }
  function popOpen(kind, btnEl) {
    if (popKind === kind) { popClose(); return null; }
    popClose();
    popEl = mk("div", "pop"); popKind = kind; view.append(popEl);
    if (btnEl) btnEl.classList.add("on");
    popEl.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Escape") { popClose(); cv.focus(); } });
    return popEl;
  }
  const shortUrl = (u) => { try { const x = new URL(u); return x.hostname + (x.pathname.length > 1 ? x.pathname.slice(0, 40) : ""); } catch (_) { return u; } };
  const TYPE_RU = { Image: "картинка", Script: "скрипт", XHR: "запрос", Fetch: "запрос", Document: "рамка", Stylesheet: "стиль", Media: "видео", Font: "шрифт", Other: "другое" };

  function shieldDraw(ab) {
    if (!shieldB || !ab) return;
    const n = ab.on && !ab.site_off ? (ab.count || 0) : 0;
    shieldB.classList.toggle("off", !ab.on || !!ab.site_off);
    shieldB.querySelector("b").textContent = n ? (n > 99 ? "99+" : String(n)) : "";
    shieldB.title = !ab.on ? "Блокировка рекламы выключена" : ab.site_off ? "Реклама на этом сайте не блокируется" :
      "Блокировка рекламы: на странице заблокировано " + n;
  }
  function shieldPanel(d) {
    if (popKind !== "shield") return;
    popEl.innerHTML = "";
    popEl.append(mk("div", "ph", "БЛОКИРОВКА РЕКЛАМЫ"));
    const site = host((B.meta && B.meta.url) || "") || "этот сайт";
    const row = (label, on, fn) => { const r = mk("div", "pr sw" + (on ? " on" : "")); r.append(mk("span", "", label), mk("i")); r.onclick = fn; popEl.append(r); };
    row("Блокировать рекламу везде", d.on, () => send({ t: "ab", a: d.on ? "off" : "on" }));
    if (d.on) row("Блокировать на " + site, !d.site_off, () => send({ t: "ab", a: d.site_off ? "site_on" : "site_off" }));
    const items = d.items || [];
    popEl.append(mk("div", "pd", items.length ? "Заблокировано на странице: " + d.count + (d.count > items.length ? " (последние " + items.length + ")" : "") :
      "На этой странице ничего не заблокировано."));
    if (items.length) {
      const l = mk("div", "pl");
      items.slice().reverse().forEach((it) => {
        const r = mk("div", "pi"); r.title = it.url;
        r.append(mk("small", "", TYPE_RU[it.type] || it.type || ""), mk("span", "", shortUrl(it.url)));
        l.append(r);
      });
      popEl.append(l);
    }
    popEl.append(mk("div", "pd", "Если на сайте пропали картинки или кнопки — выключите блокировку на нём."));
  }
  if (shieldB) shieldB.addEventListener("click", () => { if (popOpen("shield", shieldB)) { popEl.append(mk("div", "pd", "Загружаю…")); send({ t: "ab", a: "list" }); } });

  function extPanel(list, busy) {
    if (popKind !== "ext") return;
    popEl.innerHTML = "";
    popEl.append(mk("div", "ph", "РАСШИРЕНИЯ"));
    if (busy) popEl.append(mk("div", "pd", busy));
    (list || []).forEach((x) => {
      const r = mk("div", "pe" + (x.on ? "" : " dis"));
      if (x.icon) { const im = mk("img"); im.src = x.icon; r.append(im); } else r.append(mk("i", "l", (x.name || "?").charAt(0)));
      const nm = mk("span", "", x.name); nm.title = x.name + " " + (x.version || ""); r.append(nm);
      const act = (t, title, fn) => { const b = mk("button", "ib", t); b.title = title; b.onclick = (e) => { e.stopPropagation(); fn(); }; r.append(b); };
      if (x.popup) act("▣", "Открыть окно расширения (во вкладке)", () => { send({ t: "ext", a: "open", url: x.popup }); popClose(); });
      if (x.options) act("⚙", "Настройки расширения", () => { send({ t: "ext", a: "open", url: x.options }); popClose(); });
      const sw = mk("i", "sw1" + (x.on ? " on" : "")); sw.title = x.on ? "Выключить" : "Включить";
      sw.onclick = () => send({ t: "ext", a: "toggle", folder: x.folder }); r.append(sw);
      act("🗑", "Удалить расширение", () => { if (confirmTwice(r)) send({ t: "ext", a: "remove", folder: x.folder }); });
      popEl.append(r);
    });
    if (!(list || []).length && !busy) popEl.append(mk("div", "pd", "Расширений пока нет."));
    const inp = mk("input"); inp.placeholder = "Ссылка на расширение в Chrome Web Store или Edge Add-ons"; inp.spellcheck = false;
    const go = mk("button", "", "Установить");
    const doIt = () => { const u = inp.value.trim(); if (!u) return; send({ t: "ext", a: "install", url: u }); extPanel(list, "Скачиваю и подключаю…"); };
    inp.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") doIt(); if (e.key === "Escape") popClose(); });
    go.onclick = doIt;
    const f = mk("div", "pf"); f.append(inp, go); popEl.append(f);
    const cws = mk("div", "pd lnk", "Открыть Chrome Web Store →"); cws.onclick = () => { send({ t: "tab", a: "new", url: "https://chromewebstore.google.com/" }); popClose(); };
    popEl.append(cws, mk("div", "pd", "Найдите расширение в магазине, скопируйте адрес его страницы и вставьте сюда. Окно расширения открывается отдельной вкладкой."));
  }
  function confirmTwice(el) { if (el.dataset.sure) return true; el.dataset.sure = "1"; el.classList.add("sure"); setTimeout(() => { delete el.dataset.sure; el.classList.remove("sure"); }, 3000); toast("Нажмите ещё раз, чтобы удалить"); return false; }
  if (extB) extB.addEventListener("click", () => { if (popOpen("ext", extB)) { extPanel([], "Загружаю…"); send({ t: "ext", a: "list" }); } });

  function menu(items, x, y) {
    popClose();
    popEl = mk("div", "pop menu"); popKind = "menu";
    items.forEach((it) => {
      if (it === "-") { popEl.append(mk("hr")); return; }
      const r = mk("div", "mi", it[0]); r.onclick = () => { popClose(); it[1](); cv.focus(); }; popEl.append(r);
    });
    view.append(popEl);
    const W = view.clientWidth, H = view.clientHeight, w = popEl.offsetWidth, h = popEl.offsetHeight;
    popEl.style.left = Math.max(4, Math.min(x, W - w - 4)) + "px"; popEl.style.top = Math.max(4, Math.min(y, H - h - 4)) + "px";
    popEl.style.right = "auto";
  }
  if (moreB) moreB.addEventListener("click", () => {
    if (popKind === "more") { popClose(); return; }
    const r = moreB.getBoundingClientRect(), v = view.getBoundingClientRect();
    menu([
      ["Новая вкладка  (Ctrl+T)", () => send({ t: "tab", a: "new" })],
      ["Найти на странице  (Ctrl+F)", () => findShow(true)],
      ["История  (Ctrl+H)", () => histShow(true)],
      ["Расширения", () => extB && extB.click()],
      ["Блокировка рекламы", () => shieldB && shieldB.click()],
      "-",
      ["Перенести пароли из Chrome", () => send({ t: "pwimport" })],
      ["Перенести закладки из Chrome/Edge (с папками)", () => bmDo({ action: "import" })],
      ["Код страницы", () => send({ t: "ctxdo", a: "source" })],
      ["Открыть страницу в обычном Edge", () => { const u = B.meta && B.meta.url; if (u && u !== "about:blank") window.open(u, "_blank"); }],
    ], r.right - v.left - 240, 4);
    popKind = "more"; moreB.classList.add("on");
  });

  // меню правой кнопки — как в Chrome (родное меню фонового Edge не видно)
  cv.addEventListener("contextmenu", (e) => {
    const v = view.getBoundingClientRect();
    send(Object.assign({ t: "ctx", cx: e.clientX - v.left, cy: e.clientY - v.top }, pos(e)));
  });
  function ctxMenu(c) {
    const it = [];
    if (c.link) {
      it.push(["Открыть ссылку в новой вкладке", () => send({ t: "ctxdo", a: "newtab", v: c.link })]);
      it.push(["Копировать адрес ссылки", () => copyText(c.link)]);
      if (c.text) it.push(["Копировать текст ссылки", () => copyText(c.text)]);
      it.push("-");
    }
    if (c.img) {
      it.push(["Открыть картинку в новой вкладке", () => send({ t: "ctxdo", a: "newtab", v: c.img })]);
      it.push(["Сохранить картинку в «Загрузки»", () => send({ t: "ctxdo", a: "saveimg", v: c.img })]);
      it.push(["Копировать адрес картинки", () => copyText(c.img)]);
      it.push("-");
    }
    if (c.sel) {
      it.push(["Копировать", () => copyText(c.sel)]);
      it.push(["Найти в Google «" + (c.sel.length > 24 ? c.sel.slice(0, 24) + "…" : c.sel) + "»", () => send({ t: "ctxdo", a: "search", v: c.sel })]);
      it.push("-");
    }
    if (c.edit) { it.push(["Вставить", () => { navigator.clipboard.readText().then((t) => { if (t) send({ t: "txt", s: t }); }).catch(() => toast("Вставьте Ctrl+V")); }]); it.push("-"); }
    it.push(["Назад", () => send({ t: "back" })], ["Вперёд", () => send({ t: "forward" })], ["Обновить", () => send({ t: "reload" })]);
    it.push("-", ["Код страницы", () => send({ t: "ctxdo", a: "source" })]);
    menu(it, c.x || 20, c.y || 20);
  }
  function copyText(t) { try { navigator.clipboard.writeText(t); toast("Скопировано"); } catch (_) { } }

  // поиск по странице
  let findEl = null;
  function findShow(on) {
    if (!on) { if (findEl) { findEl.remove(); findEl = null; send({ t: "find", q: "" }); } cv.focus(); return; }
    if (findEl) { findEl.querySelector("input").select(); return; }
    findEl = mk("div", "find");
    const q = mk("input"); q.placeholder = "Найти на странице"; q.spellcheck = false;
    const n = mk("small", "", "");
    const up = mk("button", "ib", "˄"), dn = mk("button", "ib", "˅"), x = mk("button", "ib", "✕");
    if (window.JIC) { JIC.set(up, "left"); up.firstChild.style.transform = "rotate(90deg)"; JIC.set(dn, "right"); dn.firstChild.style.transform = "rotate(90deg)"; JIC.set(x, "x", 14); }
    up.title = "Предыдущее (Shift+Enter)"; dn.title = "Следующее (Enter)";
    let t = 0;
    const go = (back) => send({ t: "find", q: q.value, back: !!back });
    q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => go(false), 250); });
    q.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") go(e.shiftKey); if (e.key === "Escape") findShow(false); });
    up.onclick = () => go(true); dn.onclick = () => go(false); x.onclick = () => findShow(false);
    findEl.append(q, n, up, dn, x); view.append(findEl);
    setTimeout(() => q.focus(), 30);
  }
  function found(r) { if (!findEl) return; const n = findEl.querySelector("small"); n.textContent = findEl.querySelector("input").value ? (r.n ? r.n + " совп." : "нет") : ""; n.classList.toggle("none", !r.n); }

  window.addEventListener("mousedown", (e) => { if (popEl && !popEl.contains(e.target) && ![shieldB, extB, moreB].some((b) => b && b.contains(e.target))) popClose(); }, true);
  B.extra = (d) => {
    if (d.bms) { BM = d.bms; bmDraw(); }
    if (d.ablist) { shieldDraw(d.ablist); shieldPanel(d.ablist); }
    if (d.extlist) extPanel(d.extlist, "");
    if (d.extbusy && popKind === "ext") { const p = mk("div", "pd", d.extbusy); popEl.insertBefore(p, popEl.children[1] || null); }
    if (d.ctx) ctxMenu(d.ctx);
    if (d.pwlist) pwMenu(d.pwlist);
    if (d.pwsuggest) pwSuggest(d.pwsuggest);
    if (d.fs != null) fsSet(d.fs);
    if (d.found) found(d.found);
  };
  // видео на весь экран: страница ушла в полноэкранный режим — разворачиваем панель браузера на весь монитор
  function fsSet(on) {
    if (on && document.fullscreenElement !== view) {
      view.requestFullscreen().catch(() => toast("Нажмите F11 или кнопку полного экрана ещё раз"));
    } else if (!on && document.fullscreenElement === view) {
      document.exitFullscreen().catch(() => { });
    }
  }
  document.addEventListener("fullscreenchange", () => {
    if (document.fullscreenElement !== view) send({ t: "fsexit" });   // Esc — выходит и видео
    setTimeout(() => sendSize(true), 120);
  });
  B.findShow = findShow;
  const keyB = box.querySelector(".key");
  function pwMenu(d) {
    if (d.err) { toast(d.err); return; }
    const u = d.users || [];
    if (!u.length) { toast("Для " + (d.host || "этого сайта") + " сохранённых паролей нет"); return; }
    if (u.length === 1) { send({ t: "pw", a: "fill", i: 0 }); return; }
    const r = keyB.getBoundingClientRect(), v = view.getBoundingClientRect();
    menu(u.map((name, i) => ["👤 " + name, () => send({ t: "pw", a: "fill", i: i })]), r.left - v.left - 100, 4);
  }
  // подсказка под полем входа, как в Chrome (выбор — подставить; Esc или набор текста — скрыть)
  function pwSuggest(d) {
    const z = zoom(), r = d.rect || {};
    const items = (d.users || []).map((name, i) => ["👤 " + name, () => send({ t: "pw", a: "fill", i: i })]);
    items.push("-", ["🔑 Сохранённые пароли этого сайта", () => send({ t: "pw", a: "list" })]);
    menu(items, (r.x || 0) * z, ((r.y || 0) + (r.h || 0)) * z + 2);
    popKind = "pwsug"; popEl.classList.add("pwsug");
    if (r.w) popEl.style.minWidth = Math.max(200, r.w * z) + "px";
  }
  kbd.addEventListener("keydown", (e) => { if (popKind === "pwsug" && e.key !== "Shift") popClose(); }, true);
  if (keyB) {
    keyB.addEventListener("mousedown", (e) => e.preventDefault());       // фокус остаётся в поле страницы
    keyB.addEventListener("click", () => { send({ t: "pw", a: "list" }); kbd.focus({ preventScroll: true }); });
  }
  B.shieldDraw = shieldDraw;


  // ---------- состояние с сервера: команда «открой…» сама включает режим, ход агента
  let engSig = "";
  async function poll() {
    try {
      const j = await (await fetch("/api/browser/state")).json();
      if (j.visible && !B.on) setOn(true, false);
      else if (!j.visible && B.on) setOn(false, false);
      const sig = JSON.stringify(j.engines) + j.engine;
      if (sig !== engSig) {
        engSig = sig; eng.innerHTML = "";
        (j.engines || []).forEach((x) => { const o = mk("option", "", "Агент: " + x.name); o.value = x.id; eng.append(o); });
        eng.value = j.engine;
      }
      const a = j.agent;
      stopB.hidden = true;                                 // «Стоп» теперь на плашке агента над страницей
      stEl.classList.remove("run"); stEl.textContent = ""; stEl.title = "";
      agDraw(a, j.engines);
    } catch (_) { }
    setTimeout(poll, B.on ? 1200 : 2000);
  }
  poll();
})();
