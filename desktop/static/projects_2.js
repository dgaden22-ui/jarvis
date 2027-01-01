/* ПРОЕКТЫ И ИМПОРТ ИЗ CLAUDE: часть 2 — список проектов, окно импорта, история текущего проекта */
(function () {
  "use strict";
  var JP = window.JarvisProjects;
  if (!JP) return;
  var $ = JP.$, esc = JP.esc, api = JP.api, ST = JP.ST;

  // ------------------------------------------------------------------ список проектов
  function prow(name, count, id, desc) {
    var el = document.createElement("div");
    var active = id === "none" ? !ST.current : id === ST.current;
    el.className = "row prow" + (active ? " on" : "");
    el.dataset.id = id;
    var ic = document.createElement("span");
    ic.className = "ic";
    ic.textContent = id === "none" ? "\u2605" : "\u25b8";
    var nm = document.createElement("span");
    nm.className = "nm";
    nm.textContent = name;
    var ct = document.createElement("span");
    ct.className = "ct";
    ct.textContent = count;
    el.appendChild(ic);
    el.appendChild(nm);
    el.appendChild(ct);
    if (id !== "none") {
      var ren = document.createElement("button");
      ren.className = "ic";
      ren.type = "button";
      ren.title = "Переименовать";
      ren.textContent = "\u270e";
      ren.addEventListener("click", function (e) { e.stopPropagation(); renameProject(id, name); });
      var del = document.createElement("button");
      del.className = "ic d";
      del.type = "button";
      del.title = "Удалить проект";
      del.textContent = "\u00d7";
      del.addEventListener("click", function (e) { e.stopPropagation(); deleteProject(id, name, count); });
      el.appendChild(ren);
      el.appendChild(del);
    }
    if (desc) el.title = desc;
    el.addEventListener("click", function () { openProject(id); });
    return el;
  }

  function loadProjects() {
    return api("/api/projects").then(function (d) {
      ST.current = d.current || null;
      ST.loaded = true;
      var list = $("projList"), cnt = $("projCnt");
      if (!list) return d;
      list.innerHTML = "";
      var items = d.items || [];
      if (cnt) cnt.textContent = items.length ? items.length : "";
      list.appendChild(prow("Все разговоры", d.main_count || 0, "none", "Разговоры без проекта"));
      items.forEach(function (p) { list.appendChild(prow(p.name, p.count || 0, p.id, p.description || "")); });
      var cur = null;
      items.forEach(function (p) { if (p.id === ST.current) cur = p; });
      if ($("projCurr")) {
        $("projCurr").innerHTML = ST.current
          ? "Работаем в проекте: <b>" + esc(cur ? cur.name : "…") + "</b>"
          : "Новые разговоры — <b>без проекта</b>";
      }
      if ($("projName")) $("projName").textContent = ST.current ? "проект: " + (cur ? cur.name : "") : "";
      return d;
    }).catch(function () { return null; });
  }

  function openProject(id) {
    return api("/api/projects/open", { id: id === "none" ? "none" : id }).then(function () {
      ST.current = id === "none" ? null : id;
      if (typeof window.jarvisLoadFeed === "function") return window.jarvisLoadFeed();
      return null;
    }).then(loadProjects).catch(function (e) { alert("Не получилось: " + e.message); });
  }

  function newProject() {
    var name = prompt("Название проекта:", "");
    if (!name) return;
    var description = prompt("Короткое описание (необязательно):", "") || "";
    api("/api/projects/create", { name: name, description: description })
      .then(loadProjects)
      .catch(function (e) { alert("Не получилось: " + e.message); });
  }

  function renameProject(id, oldName) {
    var name = prompt("Новое название проекта:", oldName);
    if (!name || name === oldName) return;
    api("/api/projects/rename", { id: id, name: name })
      .then(loadProjects)
      .catch(function (e) { alert("Не получилось: " + e.message); });
  }

  function deleteProject(id, name, count) {
    var msg = "Удалить проект \u00ab" + name + "\u00bb" +
      (count ? " вместе с " + count + " разговорами? Папка уйдёт в Корзину Windows." : "?");
    if (!confirm(msg)) return;
    api("/api/projects/delete", { id: id }).then(function () {
      if (ST.current === id) {
        ST.current = null;
        if (typeof window.jarvisLoadFeed === "function") window.jarvisLoadFeed();
      }
      return loadProjects();
    }).catch(function (e) { alert("Не получилось: " + e.message); });
  }

  window.JarvisProjects.loadProjects = loadProjects;
  window.JarvisProjects.openProject = openProject;
})();
