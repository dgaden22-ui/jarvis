/* ПРОЕКТЫ И ИМПОРТ ИЗ CLAUDE: часть 3 — окно импорта экспорта Claude */
(function () {
  "use strict";
  var JP = window.JarvisProjects;
  if (!JP) return;
  var $ = JP.$, esc = JP.esc, api = JP.api;
  var chosen = null, dlg = null;

  function kb(n) {
    if (n > 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " МБ";
    if (n > 1024) return Math.round(n / 1024) + " КБ";
    return n + " Б";
  }

  function msg(text, err) {
    var m = $("impMsg");
    if (!m) return;
    m.textContent = text || "";
    m.classList.toggle("err", !!err);
  }

  function busy(on) {
    var bar = $("impBar");
    if (bar) bar.classList.toggle("on", !!on);
  }

  function pick(path, name) {
    chosen = path;
    msg("");
    var go = $("impGo");
    if (go) go.disabled = !path;
    Array.prototype.forEach.call(document.querySelectorAll("#impFiles .f"), function (f) {
      f.classList.toggle("on", f.dataset.path === path);
    });
    if (path) preview(path, name);
  }

  function showFiles(items) {
    var box = $("impFiles");
    if (!box) return;
    box.innerHTML = "";
    (items || []).forEach(function (it) {
      var d = document.createElement("div");
      d.className = "f";
      d.dataset.path = it.path;
      d.innerHTML = esc(it.name) + " <small>" + kb(it.size) + "</small>";
      d.title = it.path;
      d.addEventListener("click", function () { pick(it.path, it.name); });
      box.appendChild(d);
    });
  }

  function upload(file) {
    msg("Загружаю файл " + file.name + "…");
    busy(true);
    fetch("/api/import/claude", {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name) },
      body: file,
    }).then(function (r) {
      return r.json().then(function (j) {
        busy(false);
        if (!r.ok) throw new Error((j && j.error) || ("ошибка " + r.status));
        pick(j.path, j.name);
      });
    }).catch(function (e) { busy(false); msg("Не удалось загрузить файл: " + e.message, true); });
  }

  function preview(path, name) {
    var prev = $("impPrev");
    prev.classList.remove("on");
    msg("Проверяю файл" + (name ? " " + name : "") + "…");
    busy(true);
    api("/api/import/claude/run", { path: path, preview: true }).then(function (j) {
      busy(false);
      var p = j.preview || {};
      var html = "<div>Файл <span class='k'>" + esc(p.file || name || "") + "</span></div>" +
        "<div>Разговоров: <span class='k'>" + (p.conversations || 0) + "</span>, сообщений: <span class='k'>" +
        (p.messages || 0) + "</span></div>";
      if ((p.projects || []).length) {
        html += "<div>Проекты в экспорте: " + p.projects.map(function (x) {
          return "<span class='k'>" + esc(x.name) + "</span> (" + x.count + ")";
        }).join(", ") + "</div>";
      }
      if ((p.first || []).length) {
        html += "<ul>" + p.first.map(function (c) {
          return "<li>" + esc(c.when) + " · " + esc(c.title) + (c.project ? " · " + esc(c.project) : "") +
            " · " + c.count + " сообщ.</li>";
        }).join("") + "</ul>";
      }
      prev.innerHTML = html;
      prev.classList.add("on");
      msg((p.conversations || 0) ? "" : "В файле не нашлось разговоров — проверьте, что это conversations.json.", !p.conversations);
    }).catch(function (e) {
      busy(false);
      msg("Не получилось прочитать файл: " + e.message, true);
    });
  }

  function runImport() {
    if (!chosen) return;
    if (!confirm("Импортировать чаты из этого файла в историю Джарвиса? Уже импортированные разговоры будут пропущены.")) return;
    msg("Импортирую…");
    busy(true);
    $("impGo").disabled = true;
    api("/api/import/claude/run", { path: chosen, clear: true }).then(function (j) {
      busy(false);
      var r = j.result || {};
      var text = "Готово: добавлено " + (r.conversations || 0) + " разговоров, " + (r.messages || 0) + " сообщений";
      if ((r.projects || []).length) text += ", новых проектов: " + r.projects.join(", ");
      if (r.skipped) text += ". Пропущено (уже были): " + r.skipped;
      msg(text + ". Открываю проекты.", false);
      chosen = null;
      $("impGo").disabled = true;
      $("impPrev").classList.remove("on");
      if (window.JarvisProjects.loadProjects) window.JarvisProjects.loadProjects();
      var items = $("impFiles");
      if (items) items.innerHTML = "";
    }).catch(function (e) {
      busy(false);
      $("impGo").disabled = false;
      msg("Импорт не получился: " + e.message, true);
    });
  }

  function build() {
    dlg = document.createElement("div");
    dlg.id = "impDlg";
    dlg.innerHTML =
      '<div class="box">' +
      '<h3>Перенос истории из Claude</h3>' +
      '<p class="muted">Нужен <b>экспорт данных Claude</b>: в Claude откройте «Настройки» → «Конфиденциальность» → ' +
      '«Экспортировать данные», дождитесь письма и скачайте архив. Из архива достаточно файла ' +
      '<b>conversations.json</b> (можно выбрать и сам zip-архив).</p>' +
      '<div class="drop" id="impDrop"><b>Перетащите conversations.json или архив .zip сюда</b><br>' +
      'или нажмите, чтобы выбрать файл</div>' +
      '<input type="file" id="impFile" accept=".json,.zip,application/json,application/zip" hidden>' +
      '<div class="files" id="impFiles"></div>' +
      '<div class="prev" id="impPrev"></div>' +
      '<div class="bar" id="impBar"><i></i></div>' +
      '<div class="msg" id="impMsg"></div>' +
      '<div class="row"><button type="button" id="impCancel">Закрыть</button>' +
      '<button type="button" id="impGo" disabled>Импортировать</button></div>' +
      '</div>';
    document.body.appendChild(dlg);
    var drop = $("impDrop"), file = $("impFile");
    drop.addEventListener("click", function () { file.click(); });
    file.addEventListener("change", function () {
      if (file.files[0]) upload(file.files[0]);
      file.value = "";
    });
    ["dragenter", "dragover"].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("hot"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("hot"); });
    });
    drop.addEventListener("drop", function (e) {
      var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) upload(f);
    });
    $("impCancel").addEventListener("click", function () { dlg.classList.remove("open"); });
    $("impGo").addEventListener("click", runImport);
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.classList.remove("open"); });
  }

  function openImport() {
    if (!dlg) build();
    dlg.classList.add("open");
    msg("");
    $("impPrev").classList.remove("on");
    showFiles([]);
    api("/api/import/claude/local").then(function (j) {
      var items = j.items || [];
      if (items.length) {
        showFiles(items);
        msg("Нашёл на компьютере похожие файлы — выберите или перетащите свой.");
      }
    }).catch(function () {});
  }

  window.JarvisProjects.openImport = openImport;
})();
