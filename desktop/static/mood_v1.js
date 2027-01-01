/* Карточка «Настроение» в Сводке (01.12.2026): статистика эмоций по лицу за день. Данные — GET /api/mood (mood_core.py);
   всё считается локально на компьютере (camera\watch_user.py), видео никуда не отправляется. Кнопка включает/выключает распознавание. */
(function () {
  "use strict";
  const css = document.createElement("style");
  css.textContent = `
  #moodBox .mrow{display:flex;align-items:center;gap:8px;font-size:12px;margin:5px 0;color:var(--text,#cfe)}
  #moodBox .mrow i{width:9px;height:9px;border-radius:50%;flex:none}
  #moodBox .mrow span{flex:1}
  #moodBox .mrow b{font-weight:normal;color:var(--muted,#7fa3b6);font-size:11.5px}
  #moodBox .mbar{display:flex;height:8px;border-radius:4px;overflow:hidden;background:rgba(70,200,255,.08);margin:8px 0 6px}
  #moodBox .mbar div{height:100%}
  #moodBox .mnow{font-size:12px;color:var(--muted,#7fa3b6);margin-bottom:4px}
  #moodBox .mnow b{color:var(--accent,#46c8ff);font-weight:normal}
  #moodBox .mhr{display:flex;gap:2px;align-items:flex-end;height:26px;margin-top:8px}
  #moodBox .mhr div{flex:1;min-width:3px;background:rgba(70,200,255,.25);border-radius:1px}
  #moodBox button{margin-top:8px;background:rgba(70,200,255,.08);border:1px solid rgba(70,200,255,.3);color:var(--accent,#46c8ff);
    font-size:11.5px;padding:4px 10px;cursor:pointer;font-family:inherit}
  #moodBox button:hover{background:rgba(70,200,255,.18)}`;
  document.head.appendChild(css);

  const COL = { calm: "#46c8ff", smile: "#6fdc8c", tired: "#ffb454", irritated: "#ff6b6b", surprised: "#c792ff" };
  const NAMES = { calm: "Спокойствие", smile: "Улыбка", tired: "Усталость", irritated: "Раздражение", surprised: "Удивление" };
  const ORDER = ["calm", "smile", "tired", "irritated", "surprised"];
  let box = null, last = "";

  function mount() {
    if (document.getElementById("moodSect")) return true;
    const sys = document.getElementById("sysHead");
    if (!sys || !sys.parentNode) return false;
    const sect = document.createElement("div");
    sect.className = "sect";
    sect.id = "moodSect";
    sect.innerHTML = '<div class="lbl link" id="moodHead" title="Обновить">Настроение сегодня <span>⟳</span></div><div class="sumBox" id="moodBox"><div class="sumNote">Загружаю…</div></div>';
    sys.parentNode.parentNode.insertBefore(sect, sys.parentNode);
    box = sect.querySelector("#moodBox");
    sect.querySelector("#moodHead").onclick = load;
    return true;
  }

  const mins = (s) => (s < 60 ? (s >= 15 ? "<1 мин" : "—") : s >= 3600 ? Math.floor(s / 3600) + " ч " + Math.round((s % 3600) / 60) + " мин" : Math.round(s / 60) + " мин");

  function render(d) {
    if (!box) return;
    const tot = d.total || 0;
    let h = "";
    if (d.emotions) {
      h += '<div class="mnow">' + (d.now ? 'Сейчас: <b>' + NAMES[d.now] + "</b>" : d.camera ? "Вас нет в кадре" : "Камера включается…") + "</div>";
    } else {
      h += '<div class="mnow">Распознавание выключено — по лицу ничего не считается.</div>';
    }
    if (tot >= 30) {
      h += '<div class="mbar">' + ORDER.map((k) => '<div title="' + NAMES[k] + '" style="width:' + (100 * d.today[k] / tot).toFixed(1) + "%;background:" + COL[k] + '"></div>').join("") + "</div>";
      h += ORDER.filter((k) => d.today[k] >= 15).sort((a, b) => d.today[b] - d.today[a]).map((k) =>
        '<div class="mrow"><i style="background:' + COL[k] + '"></i><span>' + NAMES[k] + "</span><b>" + mins(d.today[k]) + " · " + Math.round(100 * d.today[k] / tot) + "%</b></div>").join("");
      const hrs = Object.keys(d.hourly || {}).sort();
      if (hrs.length > 1) {
        const mx = Math.max(...hrs.map((x) => Object.values(d.hourly[x]).reduce((a, b) => a + b, 0)), 1);
        h += '<div class="mhr" title="Время в кадре по часам">' + hrs.map((x) => {
          const v = d.hourly[x], sum = Object.values(v).reduce((a, b) => a + b, 0);
          const top = Object.keys(v).sort((a, b) => v[b] - v[a])[0];
          return '<div title="' + x + ":00 — " + NAMES[top] + '" style="height:' + Math.max(8, 100 * sum / mx) + "%;background:" + (COL[top] || "#46c8ff") + '"></div>';
        }).join("") + "</div>";
      }
      h += '<div class="mnow" style="margin-top:6px">В кадре сегодня: ' + mins(tot) + "</div>";
    } else if (d.emotions) {
      h += '<div class="sumNote">Данных пока мало — сядьте перед камерой на пару минут.</div>';
    }
    h += '<button type="button" id="moodTg">' + (d.emotions ? "Выключить распознавание" : "Включить распознавание") + "</button>";
    if (h !== last) {
      last = h;
      box.innerHTML = h;
      const b = box.querySelector("#moodTg");
      if (b) b.onclick = () => fetch("/api/mood/toggle", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: !d.emotions }) }).then(() => setTimeout(load, 700));
    }
  }

  function load() {
    if (document.hidden || !mount()) return;
    fetch("/api/mood").then((r) => r.json()).then(render).catch(() => {});
  }
  setInterval(load, 15000);
  setTimeout(load, 1200);
})();
