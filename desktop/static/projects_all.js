/* Проекты и импорт: точка сборки — подключается из index.html, грузит части по порядку. */
(function () {
  "use strict";
  var parts = ["projects.js", "projects_2.js", "projects_3.js", "projects_4.js"];
  var i = 0;
  function next() {
    if (i >= parts.length) return;
    var s = document.createElement("script");
    s.src = "/static/" + parts[i] + "?v=" + Date.now();
    s.async = false;
    s.onload = function () { i += 1; next(); };
    s.onerror = function () { i += 1; next(); };
    document.head.appendChild(s);
  }
  next();
})();
