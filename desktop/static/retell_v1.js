// Пересказ видео (31.12.2026): нажали на отметку времени — ролик открывается с этого места во встроенном браузере Джарвиса.
// Не вышло (окно на втором компьютере, браузер не запустился) — обычной ссылкой в новой вкладке.
document.addEventListener("click", function (ev) {
  if (ev.button || ev.ctrlKey || ev.shiftKey || ev.metaKey) return;
  const a = ev.target.closest && ev.target.closest('a[href^="https://youtu.be/"]');
  if (!a || !/^https:\/\/youtu\.be\/[\w-]{11}\?t=\d+$/.test(a.href)) return;
  if (!/^(localhost|127\.0\.0\.1)$/.test(location.hostname)) return;
  ev.preventDefault();
  fetch("/api/retell/open", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({id: a.href})})
    .then((r) => r.json()).then((r) => { if (!r.ok) throw 0; }).catch(() => window.open(a.href, "_blank", "noopener"));
}, true);
