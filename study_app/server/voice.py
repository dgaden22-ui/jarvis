"""Голос Silero для планшета — тот же, что у основного Джарвиса (silero_tts.py из папки Джарвиса, своя копия процесса).

Учёба держит свой процесс Silero (голос в памяти, фраза за доли секунды) и пишет файлы в study/data/silero_out,
чтобы не мешать основному Джарвису. Если Silero у Джарвиса не установлен — планшет говорит своим голосом Android.
synth(text, rate, speaker) → WAV; rate: 0.5–1.5 (как у планшета) → x-slow/slow/medium/fast.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
from collections import OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
JARVIS = HERE.parent
_ST = {"mod": None, "norm": None, "err": "", "starting": False}
_CACHE: OrderedDict = OrderedDict()
_LOCK = threading.Lock()


def _mod():
    if _ST["mod"] is None:
        if str(JARVIS) not in sys.path:
            sys.path.insert(0, str(JARVIS))
        try:
            import silero_tts
            silero_tts.OUT = HERE / "data" / "silero_out"     # свои файлы — не пересекаемся с основным Джарвисом
            _ST["mod"] = silero_tts
        except Exception as e:  # noqa: BLE001
            _ST["err"] = f"нет silero_tts: {e}"
            _ST["mod"] = False
        try:
            from ru_normalize import normalize
            _ST["norm"] = normalize
        except Exception:  # noqa: BLE001
            _ST["norm"] = lambda t: t
    return _ST["mod"] or None


def installed() -> bool:
    m = _mod()
    try:
        return bool(m and m.installed())
    except Exception:  # noqa: BLE001
        return False


def ready() -> bool:
    m = _mod()
    return bool(m and m.ready())


def start():
    """Загрузить голос в память (в фоне, ~10–30 с). Только если Silero уже установлен у Джарвиса."""
    if not installed() or ready() or _ST["starting"]:
        return
    _ST["starting"] = True

    def run():
        try:
            _mod().start_worker()
        except Exception as e:  # noqa: BLE001
            _ST["err"] = str(e)
        _ST["starting"] = False
    threading.Thread(target=run, daemon=True, name="study-silero").start()


def speakers() -> dict:
    m = _mod()
    return dict(m.SPEAKERS) if m else {}


def default_speaker() -> str:
    try:
        cfg = json.loads((JARVIS / "config.json").read_text(encoding="utf-8"))
        v = (cfg.get("voice") or {}).get("silero_voice") or "eugene"
    except (OSError, ValueError):
        v = "eugene"
    return v


_MATH = [(r"(?<=\d)\s*[×xх*·]\s*(?=\d)", " умножить на "), (r"(?<=\d)\s*[:÷]\s*(?=\d)", " разделить на "),
         (r"(?<=[\dxх)])\s*−\s*(?=[\dxх(])", " минус "), (r"(?<=\d) - (?=\d)", " минус "), (r"(?<=[\d)])\s*\+\s*(?=[\d(])", " плюс "),
         (r"\s*=\s*", " равно "), (r"(?<=\d)\s*%", " процентов")]


def prepare(text: str) -> str:
    t = re.sub(r"[*_#`~<>\[\]{}|\\]", " ", text or "")
    for a, b in _MATH:
        t = re.sub(a, b, t)
    t = re.sub(r"\s+", " ", t).strip()
    try:
        t = _ST["norm"](t) if _ST["norm"] else t
    except Exception:  # noqa: BLE001
        pass
    return stress_names(t)[:1500]


# Ударения в именах детей (07.12.2026): Silero понимает «+» перед ударной гласной. ru_normalize превращает «+» в «плюс»,
# поэтому ставим ударения уже после нормализации.
NAMES: dict[str, str] = {}   # пример: {"Алёна": "Ал+ёна"}


def stress_names(t: str) -> str:
    for name, said in NAMES.items():
        t = re.sub(r"(?<![А-Яа-яЁё+])" + name + r"(?![А-Яа-яЁё])", said, t)
        t = re.sub(r"(?<![А-Яа-яЁё+])" + name.upper() + r"(?![А-Яа-яЁё])", said, t)
    return t


def _rate(r: float) -> str:
    return "x-slow" if r <= 0.7 else "slow" if r <= 0.88 else "medium" if r <= 1.1 else "fast"


def synth(text: str, rate: float = 1.0, speaker: str = "") -> bytes | None:
    m = _mod()
    if not m or not m.ready():
        start()
        return None
    said = prepare(text)
    if not re.search(r"[а-яё]", said, re.I):
        return None
    sp = speaker if speaker in m.SPEAKERS else default_speaker()
    key = hashlib.sha1(f"{sp}|{_rate(rate)}|{said}".encode()).hexdigest()
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    data = m.synth(said, sp, _rate(rate), 24000)
    with _LOCK:
        _CACHE[key] = data
        while len(_CACHE) > 60:
            _CACHE.popitem(last=False)
    return data


def status() -> str:
    if ready():
        return "Silero готов"
    if not installed():
        return "Silero не установлен у Джарвиса — говорит голос планшета"
    return "Silero загружается…" if _ST["starting"] else ("Silero: " + (_ST["err"] or "не запущен"))
