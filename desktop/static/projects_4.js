/* ПРОЕКТЫ И ИМПОРТ ИЗ CLAUDE: часть 4 — история текущего проекта в окне чата */
(function () {
  "use strict";
  var JP = window.JarvisProjects;
  if (!JP) return;
  var $ = JP.$, esc = JP.esc, api = JP.api, ST = JP.ST;

  var PAGE = 30;          // сколько разговоров показываем по умолчанию и добавляем по кнопке
  var view = "latest";    // latest — сама беседа; hist — открыт прошлый разговор
  var shown = PAGE;

  function md(text) {
    if (typeof window.mdToHtml === "function") return window.mdToHtml(text);
    var d = document.createElement("div");
    d.textContent = text;
    return d.innerHTML.replace(/\n/g, "<br>");
  }

  function fmt(ts) {
    if (!ts) return "";
    var d = new Date(ts * 1000), now = new Date();
    var t = d.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === now.toDateString()) return "сегодня, " + t;
    var y = new Date(now.getTime() - 86400000);
    if (d.toDateString() === y.toDateString()) return "вчера, " + t;
    return d.toLocaleDateString("ru-RU", { day: "numeric", month: "long" }) + ", " + t;
  }

  function plural(n, one, few, many) {
    var a = n % 10, b = n % 100;
    return a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many;
  }

  function scrollBottom() {
    var fs = $("feedScroll");
    if (!fs) return;
    fs.scrollTop = fs.scrollHeight;
    requestAnimationFrame(function () { fs.scrollTop = fs.scrollHeight; });
  }

  function showMessages(title, projectName, messages, extra) {
    if (window.jarvisChatFilter) messages = window.jarvisChatFilter(messages || []);   // 13.12: без служебного
    var list = $("feedList");
    if (!list) return;
    list.innerHTML = "";
    if ($("chatEmpty")) $("chatEmpty").hidden = true;
    if (extra && extra.head) list.appendChild(extra.head);
    var box = document.createElement("div");
    box.className = "bubbleHist";
    var prevRole = "";
    messages.forEach(function (m) {
      var d = document.createElement("div");
      var user = m.role === "user";
      d.className = "m " + (user ? "u" : "a");
      if (user) {
        d.textContent = m.text;
      } else {
        var inner = document.createElement("div");
        inner.className = "md";
        inner.innerHTML = md(m.text);
        d.appendChild(inner);
      }
      var t = document.createElement("span");
      t.className = "tt";
      t.textContent = fmt(m.ts);
      d.appendChild(t);
      box.appendChild(d);
      prevRole = m.role;
    });
    if (!messages.length) {
      var e = document.createElement("div");
      e.className = "histEmpty";
      e.textContent = "В этом разговоре пока нет сообщений. Напишите что-нибудь — и он начнётся.";
      box.appendChild(e);
    }
    list.appendChild(box);
    if (extra && extra.more) list.appendChild(extra.more);
    if ($("feedTitle")) $("feedTitle").textContent = "";
    if (extra && extra.title) {
      if ($("feedTitle")) $("feedTitle").textContent = extra.title;
    }
    scrollBottom();

    // подпись в шапке окна: проект
    var tag = $("projName");
    if (tag) tag.textContent = projectName ? "проект: " + projectName : "";
  }

  function histRow(c, projectName, onOpen) {
    var el = document.createElement("div");
    el.className = "row";
    el.style.cursor = "pointer";
    var ic = document.createElement("span");
    ic.className = "ic";
    ic.textContent = c.source === "claude" ? "\u21e8" : "\u25cb";
    var nm = document.createElement("span");
    nm.className = "nm";
    nm.style.cssText = "flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
    nm.textContent = c.title || "Без названия";
    var ct = document.createElement("span");
    ct.className = "when";
    ct.textContent = fmt(c.updated);
    el.appendChild(ic);
    el.appendChild(nm);
    el.appendChild(ct);
    el.title = (c.title || "") + (c.source === "claude" ? " · импортирован из Claude" : "");
    el.addEventListener("click", onOpen);
    return el;
  }

  function openConversation(id, title) {
    return api("/api/conversations/messages", { id: id }).then(function (j) {
      view = "hist";
      showMessages(j.title, null, j.messages || [], {
        title: (j.title || "") + (j.source === "claude" ? " · из Claude" : "") + " · " + fmt(j.updated),
        back: true,
      });
      // кнопка «назад к текущему разговору»
      var list = $("feedList");
      var head = document.createElement("div");
      head.className = "histHead";
      head.innerHTML = "<b>" + esc(title || j.title || "Разговор") + "</b><span>· " + fmt(j.updated) + "</span>" +
        (j.source === "claude" ? "<span>· импортирован из Claude</span>" : "");
      var cur = document.createElement("button");
      cur.type = "button";
      cur.className = "btn";
      cur.textContent = "К текущему разговору";
      cur.addEventListener("click", function () { loadFeed(); });
      var res = document.createElement("button");
      res.type = "button";
      res.className = "btn";
      res.textContent = "Продолжить этот разговор";
      res.title = "Сделать разговор текущим и продолжить с ним";
      res.addEventListener("click", function () {
        fetch("/api/conversations/resume", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: id }),
        }).then(function () { view = "latest"; loadFeed(); if (window.JarvisProjects.loadProjects) window.JarvisProjects.loadProjects(); });
      });
      head.appendChild(res);
      head.appendChild(cur);
      list.insertBefore(head, list.firstChild);
    }).catch(function (e) { alert("Не получилось открыть разговор: " + e.message); });
  }

  function loadFeed() {
    if (view === "hist") { view = "latest"; }
    var state = ST.current || "none";
    return api("/api/conversations?project=" + encodeURIComponent(state)).then(function (j) {
      var list = $("feedList");
      if (!list) return j;
      var items = j.items || [];
      var curId = (j.current && j.current.id) || "";
      var listMessages = [];

      // 1) история разговоров проекта: от новых к старым
      var more = null;
      if (items.length > 1 || (items.length === 1 && items[0].id !== curId)) {
        shown = PAGE;
        more = renderHist(items, curId);
      }
      list.innerHTML = "";
      if ($("chatEmpty")) $("chatEmpty").hidden = true;
      if (more) list.appendChild(more);

      // 2) сама беседа текущего разговора
      return api("/api/conversation/current").then(function (c) {
        var msgs = c.messages || [];
        var title = c.private ? "не записывается" : (c.previous ? "прошлый разговор" : "");
        showMessages(c.title, ST.current ? null : null, msgs, { title: title });
        if (more) list.insertBefore(more, list.firstChild);
        var tag = $("projName");
        if (tag) tag.textContent = ST.current ? tag.textContent : "";
        return c;
      });
    }).catch(function () {
      // сервер ещё старой версии — обычная лента
      if (typeof window._jarvisLoadFeedOrig === "function") return window._jarvisLoadFeedOrig();
      return null;
    });
  }

  function renderHist(items, curId) {
    var wrap = document.createElement("div");
    wrap.className = "histWrap";
    var head = document.createElement("div");
    head.className = "histHead";
    head.innerHTML = "<b>История разговоров</b><span>· " + items.length + " " +
      plural(items.length, "разговор", "разговора", "разговоров") + "</span>";
    wrap.appendChild(head);
    var box = document.createElement("div");
    box.className = "bubbleHist";
    box.style.gap = "2px";
    var render = function () {
      box.innerHTML = "";
      items.slice(0, shown).forEach(function (c) {
        var r = histRow(c, null, function () {
          if (c.id === curId) { view = "latest"; loadFeed(); return; }
          openConversation(c.id, c.title);
        });
        if (c.id === curId) r.style.background = "rgba(70,200,255,.10)";
        if (c.source === "claude") r.style.borderLeft = "2px solid rgba(255,179,107,.5)";
        box.appendChild(r);
      });
      if (items.length > shown) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "btn";
        b.textContent = "Показать ещё " + Math.min(PAGE, items.length - shown);
        b.addEventListener("click", function () { shown += PAGE; render(); });
        var m = document.createElement("div");
        m.className = "histMore";
        m.appendChild(b);
        box.appendChild(m);
      }
    };
    render();
    wrap.appendChild(box);
    var sep = document.createElement("div");
    sep.className = "histHead";
    sep.style.marginTop = "18px";
    sep.innerHTML = "<b>Текущий разговор</b>";
    wrap.appendChild(sep);
    return wrap;
  }

  // ------------------------------------------------------------------ запуск
  function ready() {
    // Новая вкладка «Разговор» (chat_sidebar.js) сама показывает проекты и чаты слева —
    // тогда старую панель в левой колонке не строим.
    if (window.jarvisSidebarLoaded) {
      window.jarvisLoadFeedOrig = window.jarvisLoadFeed;
      if (JP.loadProjects) JP.loadProjects();
      return;
    }
    JP.makePanel();
    JP.makeHead();
    window.jarvisLoadFeed = loadFeed;
    if (typeof window.jarvisLoadFeed === "function" && typeof window.jarvisLoadFeedOrig === "undefined") {
      window.jarvisLoadFeedOrig = window.jarvisLoadFeed;
    }
    JP.loadProjects().then(function () { loadFeed(); });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready);
  else ready();
})();
