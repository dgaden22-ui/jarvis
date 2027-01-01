"""Свой часовой пояс Джарвиса, не трогая часовой пояс компьютера.

config.json → "timezone": "Asia/Yekaterinburg" (имя пояса IANA). Пусто — время компьютера.
• Python (сервер, умения, напоминания, поручения, календарь): при запуске переключаем часы C-библиотеки процесса
  (TZ + _tzset в ucrtbase) — datetime.now() и time.localtime() начинают показывать время этого пояса.
• Окно Джарвиса: /tz.js (подключён первым в index.html) — даты в окне считаются в этом поясе.
• Фоновый Edge: timezone_id в browser_core.
"""
from __future__ import annotations

import ctypes
import os
import time
from datetime import datetime

NAME = ""          # применённый пояс
OFFSET_MIN = 0     # его смещение от UTC в минутах (Екатеринбург: 300)


def _offset(name: str) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime.now(ZoneInfo(name)).utcoffset().total_seconds() // 60)


def _set(value: str) -> bool:
    os.environ["TZ"] = value
    if os.name != "nt":
        time.tzset()
        return True
    for lib in ("ucrtbase", "msvcrt"):
        try:
            getattr(ctypes.cdll, lib)._tzset()
            return True
        except Exception:  # noqa: BLE001
            continue
    return False


def apply(config: dict) -> str:
    """Вернёт строку для журнала. Вызывать как можно раньше при запуске."""
    global NAME, OFFSET_MIN
    name = str(config.get("timezone") or "").strip()
    if not name:
        return ""
    try:
        off = _offset(name)
    except Exception as e:  # noqa: BLE001
        return f"[время] не знаю пояс «{name}»: {e} — работаю по времени компьютера"
    sign = "-" if off >= 0 else "+"                 # в формате TZ знак наоборот: UTC+5 → «-5»
    h, m = divmod(abs(off), 60)
    value = f"JTZ{sign}{h}" + (f":{m:02d}" if m else "")
    from zoneinfo import ZoneInfo

    def drift() -> float:
        return abs((datetime.now() - datetime.now(ZoneInfo(name)).replace(tzinfo=None)).total_seconds())

    # 31.12.2026: C-библиотека Windows при ПЕРВОМ обращении к местному времени сама перечитывает пояс. Раньше TZ
    # убирали до этого обращения, и пояс сбрасывался на пояс компьютера. Поэтому спрашиваем время, пока TZ на месте.
    time.localtime()
    ok = _set(value)
    time.localtime()
    # дочерним программам (Claude Code, Edge) этот служебный TZ не передаём — у них своя настройка
    os.environ.pop("TZ", None)
    if ok and drift() >= 90:                        # без TZ пояс не держится — оставляем переменную
        ok = _set(value)
    drift = drift()
    if ok and drift < 90:
        NAME, OFFSET_MIN = name, off
        return f"[время] пояс Джарвиса: {name} (UTC{'+' if off >= 0 else '-'}{h}{':%02d' % m if m else ''}), сейчас {datetime.now():%H:%M}"
    return f"[время] не получилось переключить пояс на {name} (расхождение {int(drift // 60)} мин) — работаю по времени компьютера"


SHIM = r"""// Часовой пояс Джарвиса в окне (jarvis_tz.py): даты считаются в поясе %NAME%, а не в поясе компьютера.
(function () {
  var NAME = "%NAME%", OFF = %OFF%;
  if (!NAME) return;
  var D = Date;
  if (-new D().getTimezoneOffset() === OFF) return;          // браузер и так в нужном поясе
  var M = 60000;
  function sh(t) { return new D(t + OFF * M); }              // UTC-поля этой даты = местное время пояса
  var LOCAL = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?$/;
  function parseLocal(s) {
    var m = LOCAL.exec(String(s).trim());
    if (!m) return D.parse(s);
    return D.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0), +((m[7] || "0") + "00").slice(0, 3)) - OFF * M;
  }
  function J() {
    var a = arguments, t;
    if (!new.target) return new J().toString();
    if (a.length === 0) t = D.now();
    else if (a.length === 1) {
      var v = a[0];
      t = typeof v === "string" ? parseLocal(v) : (v instanceof D ? D.prototype.getTime.call(v) : +new D(v));
    } else {
      t = D.UTC(a[0], a[1], a.length > 2 ? a[2] : 1, a[3] || 0, a[4] || 0, a[5] || 0, a[6] || 0) - OFF * M;
    }
    return Reflect.construct(D, [t], new.target);
  }
  J.prototype = Object.create(D.prototype);
  J.prototype.constructor = J;
  J.now = D.now; J.UTC = D.UTC; J.parse = parseLocal;
  var P = J.prototype, B = D.prototype;
  ["FullYear", "Month", "Date", "Day", "Hours", "Minutes", "Seconds", "Milliseconds"].forEach(function (k) {
    P["get" + k] = function () { return sh(B.getTime.call(this))["getUTC" + k](); };
    if (k !== "Day") P["set" + k] = function () {
      var s = sh(B.getTime.call(this));
      s["setUTC" + k].apply(s, arguments);
      return B.setTime.call(this, s.getTime() - OFF * M);
    };
  });
  P.getYear = function () { return this.getFullYear() - 1900; };
  P.getTimezoneOffset = function () { return -OFF; };
  ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"].forEach(function (k) {
    P[k] = function (loc, opt) { return B[k].call(this, loc, Object.assign({ timeZone: NAME }, opt || {})); };
  });
  P.toString = function () { return B.toLocaleString.call(this, "ru-RU", { timeZone: NAME }) + " (" + NAME + ")"; };
  window.Date = J;
  var F = Intl.DateTimeFormat;
  function F2(loc, opt) { return new F(loc, Object.assign({ timeZone: NAME }, opt || {})); }
  F2.prototype = F.prototype; F2.supportedLocalesOf = F.supportedLocalesOf;
  Intl.DateTimeFormat = F2;
})();
"""


def shim_js() -> str:
    return SHIM.replace("%NAME%", NAME).replace("%OFF%", str(OFFSET_MIN if NAME else 0))
