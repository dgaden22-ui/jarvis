"""Джарвис · Учёба — узнавание голоса ребёнка (07.12.2026).

Каждый ребёнок один раз записывает 20–30 секунд своего голоса (на планшете: «⋯» → «Запомнить мой голос»).
Потом в живом разговоре Учёба на компьютере слушает каждую фразу: голос того, кто сейчас занимается, идёт в Gemini,
чужие голоса (брат, телевизор, взрослые) — нет. Исключение: взрослый говорит «Джарвис, …» — такую фразу пропускаем.

- Отпечаток голоса — модель CAM++ (3D-Speaker, 16 кГц, 192 числа) через sherpa-onnx; работает на процессоре, ~30 мс на фразу.
- «Джарвис» в чужой фразе ищет Vosk (та же маленькая русская модель, что у планшета, — она уже скачана в study/data).
- Библиотеки ставятся сами, один раз, в study/data/pylib (pip --target: окружение Джарвиса не трогаем), модель —
  в study/data/voiceid. Пока ставится — разговор идёт как раньше, без фильтра.
- Запись голоса хранится как PCM (data/voiceid/<id>.pcm) — отпечаток пересчитывается, если модель поменяется.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
LIB = DATA / "pylib"
VDIR = DATA / "voiceid"
MODEL = VDIR / "campplus.onnx"
MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
             "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx")
VOSK_ZIP = DATA / "vosk-model-small-ru-0.22.zip"
VOSK_DIR = DATA / "vosk-ru"
RATE = 16000
ENROLL_SEC = 25          # сколько секунд речи записываем
ENROLL_MIN = 8           # секунд чистого голоса (без пауз между словами); меньше — отпечаток ненадёжный
WAKE = re.compile(r"(^|\s)(д?ж[аеи]р?в[иы]с\w*|джарвиз|джарви)(\s|$)")   # как WakeWord на планшете

_ST = {"state": "", "msg": "", "ex": None, "np": None, "vosk": None, "vosk_model": None}
_LOCK = threading.Lock()
_EMB: dict = {}          # ребёнок → (время файла, отпечаток)


def _log(msg: str):
    try:
        with open(DATA / "study.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "[голос] " + msg + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- установка (один раз, в фоне)

def _python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def _pip(args: list) -> tuple[bool, str]:
    flags = 0x08000000 if sys.platform == "win32" else 0          # без окна
    r = subprocess.run([_python(), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                        "--target", str(LIB)] + args, capture_output=True, text=True, timeout=1800, creationflags=flags)
    return r.returncode == 0, (r.stdout + r.stderr)[-800:]


def _import() -> bool:
    if str(LIB) not in sys.path:
        sys.path.insert(0, str(LIB))
    try:
        import numpy  # noqa: F401
        import sherpa_onnx  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _install():
    try:
        VDIR.mkdir(parents=True, exist_ok=True)
        LIB.mkdir(parents=True, exist_ok=True)
        if not _import():
            _ST["msg"] = "ставлю sherpa-onnx…"
            ok, out = _pip(["--upgrade", "sherpa-onnx", "numpy"])
            if not ok:
                raise RuntimeError("pip sherpa-onnx: " + out)
        if not (LIB / "vosk").exists():
            _ST["msg"] = "ставлю vosk…"
            ok, out = _pip(["cffi", "requests", "tqdm"])
            ok2, out2 = _pip(["--no-deps", "vosk"])
            if not (ok and ok2):
                _log("vosk не поставился (фразы «Джарвис, …» от взрослых не узнаются): " + (out + out2)[-300:])
        if not (LIB / "srt.py").exists() and not (LIB / "srt").exists():
            (LIB / "srt.py").write_text("# заглушка: vosk импортирует srt только ради субтитров\n", encoding="utf-8")
        if not MODEL.exists() or MODEL.stat().st_size < 1_000_000:
            _ST["msg"] = "скачиваю модель голоса (28 МБ)…"
            tmp = MODEL.with_suffix(".part")
            with urllib.request.urlopen(MODEL_URL, timeout=60) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 16)
                    if not b:
                        break
                    f.write(b)
            tmp.replace(MODEL)
        if not _import():
            raise RuntimeError("sherpa-onnx не импортируется")
        import numpy as np
        import sherpa_onnx
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(MODEL), num_threads=2)
        _ST["ex"], _ST["np"] = sherpa_onnx.SpeakerEmbeddingExtractor(cfg), np
        _load_vosk()
        _ST["state"], _ST["msg"] = "ready", ""
        _log("узнавание голоса готово" + ("" if _ST["vosk_model"] else " (без Vosk)"))
    except Exception as e:  # noqa: BLE001
        _ST["state"], _ST["msg"] = "error", str(e)[:400]
        _log(f"не получилось подготовить узнавание голоса: {e}"[:600])


def _load_vosk():
    try:
        if not VOSK_DIR.exists() and VOSK_ZIP.exists():
            with zipfile.ZipFile(VOSK_ZIP) as z:
                z.extractall(VOSK_DIR)
        sub = next((p for p in VOSK_DIR.iterdir() if p.is_dir()), None) if VOSK_DIR.exists() else None
        if not sub:
            return
        import vosk
        vosk.SetLogLevel(-1)
        _ST["vosk"], _ST["vosk_model"] = vosk, vosk.Model(str(sub))
    except Exception as e:  # noqa: BLE001
        _log(f"Vosk не загрузился: {e}"[:300])


def start():
    """Подготовить всё в фоне (зовётся при запуске Учёбы)."""
    with _LOCK:
        if _ST["state"] in ("installing", "ready"):
            return
        _ST["state"] = "installing"
    threading.Thread(target=_install, daemon=True, name="voiceid-install").start()


def ready() -> bool:
    return _ST["state"] == "ready"


def status() -> str:
    return {"ready": "готово", "installing": "готовлю: " + (_ST["msg"] or "…"), "error": "ошибка: " + _ST["msg"]}.get(
        _ST["state"], "не запущено")


# ---------------------------------------------------------------- отпечатки

def _voiced(pcm: bytes) -> bytes:
    """Оставить только кадры с голосом (по 50 мс): тишина и паузы портят отпечаток."""
    np = _ST["np"]
    a = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16)
    n = 800
    if len(a) < n:
        return a.tobytes()
    fr = a[: len(a) // n * n].reshape(-1, n).astype(np.float32)
    rms = np.sqrt((fr ** 2).mean(axis=1))
    thr = max(np.percentile(rms, 90) * 0.15, 200.0)
    keep = fr[rms >= thr]
    return keep.astype(np.int16).tobytes() if len(keep) else b""


def voiced_sec(pcm: bytes) -> float:
    if not ready():
        return len(pcm) / 2 / RATE
    return len(_voiced(pcm)) / 2 / RATE


def embed(pcm: bytes, voiced: bool = True):
    np, ex = _ST["np"], _ST["ex"]
    if ex is None:
        return None
    if voiced:
        pcm = _voiced(pcm)
    if len(pcm) < RATE * 2 * 0.25:
        return None
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    s = ex.create_stream()
    s.accept_waveform(RATE, a)
    s.input_finished()
    if not ex.is_ready(s):
        return None
    e = np.array(ex.compute(s), dtype=np.float32)
    nrm = float(np.linalg.norm(e))
    return e / nrm if nrm else None


def _pcm_path(cid: str) -> Path:
    return VDIR / f"{cid}.pcm"


def enrolled(cid: str) -> dict:
    p = _pcm_path(str(cid))
    if not p.exists():
        return {}
    try:
        meta = json.loads((VDIR / f"{cid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    return {"sec": meta.get("sec") or round(p.stat().st_size / 2 / RATE), "date": meta.get("date", "")}


def save_enroll(cid: str, pcm: bytes) -> dict:
    VDIR.mkdir(parents=True, exist_ok=True)
    sec = round(voiced_sec(pcm), 1)
    _pcm_path(cid).write_bytes(pcm)
    meta = {"sec": sec, "date": time.strftime("%d.%m.%Y %H:%M"), "bytes": len(pcm)}
    if ready():
        e = embed(pcm)
        if e is not None:
            # «самопохожесть»: кусочки по 1,5 с против всего отпечатка — по ней видно, насколько чистая запись
            v = _voiced(pcm)
            step = int(RATE * 2 * 1.5)
            scores = [float(x @ e) for x in (embed(v[i:i + step], False) for i in range(0, len(v) - step, step)) if x is not None]
            if scores:
                meta["self_min"], meta["self_avg"] = round(min(scores), 3), round(sum(scores) / len(scores), 3)
    (VDIR / f"{cid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    _EMB.pop(cid, None)
    return meta


def forget(cid: str):
    for p in (_pcm_path(cid), VDIR / f"{cid}.json"):
        try:
            p.unlink()
        except OSError:
            pass
    _EMB.pop(cid, None)


def print_of(cid: str):
    p = _pcm_path(str(cid))
    if not ready() or not p.exists():
        return None
    mt = p.stat().st_mtime
    got = _EMB.get(cid)
    if got and got[0] == mt:
        return got[1]
    e = embed(p.read_bytes())
    _EMB[cid] = (mt, e)
    return e


# ---------------------------------------------------------------- фильтр фраз в живом разговоре

class Gate:
    """Фраза за фразой (планшет шлёт звук только когда говорят; конец фразы — mic_off).

    Первые ~1,2 с фразы держим у себя и сравниваем с отпечатком ребёнка. Похож (и не больше похож на брата) — фраза идёт
    в Gemini целиком. Не похож — не идёт, но Vosk слушает: прозвучало «Джарвис» — пропускаем (взрослый обратился).
    В длинной фразе каждые 1,5 с перепроверяем: если голос сменился — дальше не пропускаем.
    """
    DECIDE = 1.2           # секунд голоса для решения
    WINDOW = 1.5

    def __init__(self, cid: str, others: list, thr: float, log=None):
        self.cid, self.thr, self.log = str(cid), thr, log or (lambda *a: None)
        self.me = print_of(self.cid)
        self.others = {o: e for o in others if (e := print_of(o)) is not None}
        self.on = self.me is not None
        self._reset()

    def _reset(self):
        self.state, self.buf, self.sent, self.win, self.bad = "deciding", [], False, b"", 0
        self.rec, self.wake_buf = None, b""

    def _score(self, pcm: bytes) -> tuple[float, float, str]:
        e = embed(pcm)
        if e is None:
            return -1.0, -1.0, ""
        own = float(e @ self.me)
        oth = max(((float(e @ v), k) for k, v in self.others.items()), default=(-1.0, ""))
        return own, oth[0], oth[1]

    def _decide(self, final: bool) -> list:
        pcm = b"".join(self.buf)
        if voiced_sec(pcm) < 0.3:                       # «да», «ага» — слишком коротко, чтобы узнать: пропускаем
            ok, own, oth = True, 0.0, -1.0
        else:
            own, oth, _ = self._score(pcm)
            thr = self.thr if voiced_sec(pcm) >= 0.8 else self.thr - 0.08
            ok = own >= thr and own >= oth - 0.02
        if ok:
            self.state, out, self.buf = "pass", self.buf, []
            self.sent = True
            return out
        self.state = "block"
        self.log(f"чужой голос: похоже на ребёнка {own:.2f}" + (f", на другого {oth:.2f}" if oth > -1 else "") + " — не слушаю")
        self._vosk(pcm)
        if self.state == "pass":                       # в начале фразы было «Джарвис»
            out, self.buf = self.buf, []
            self.sent = True
            return out
        return []

    def _vosk(self, pcm: bytes):
        vk, model = _ST["vosk"], _ST["vosk_model"]
        if not vk or not model:
            return
        if self.rec is None:
            self.rec = vk.KaldiRecognizer(model, RATE)
        self.rec.AcceptWaveform(pcm)
        try:
            txt = json.loads(self.rec.PartialResult()).get("partial", "")
        except ValueError:
            txt = ""
        if WAKE.search(" " + txt.lower().replace("ё", "е") + " "):
            self.state = "pass"
            self.log("чужой голос сказал «Джарвис» — слушаю")

    def feed(self, data: bytes) -> list:
        """Кусочек звука → что отправить в Gemini (список кусочков, возможно пустой)."""
        if not self.on:
            return [data]
        if self.state == "pass":
            self.win += data
            if len(self.win) >= RATE * 2 * self.WINDOW:
                own, oth, _ = self._score(self.win)
                self.win = b""
                if own >= 0 and (own < self.thr - 0.12 or own < oth - 0.05):
                    self.bad += 1
                    sure = own < self.thr - 0.15 and (oth > own + 0.15 or own < 0.15)
                    if self.bad >= 2 or sure:
                        self.state, self.buf = "block", []
                        self.log(f"голос сменился посреди фразы ({own:.2f}) — дальше не слушаю")
                        return []
                else:
                    self.bad = 0
            return [data]
        if self.state == "block":
            if len(self.wake_buf) < RATE * 2 * 5:       # «Джарвис» ищем в первых 5 с чужой фразы
                self.wake_buf += data
                self.buf.append(data)
                self._vosk(data)
                if self.state == "pass":
                    out, self.buf = self.buf, []
                    self.sent = True
                    return out
            return []
        self.buf.append(data)
        if voiced_sec(b"".join(self.buf)) >= self.DECIDE or sum(map(len, self.buf)) >= RATE * 2 * 3:
            return self._decide(False)
        return []

    def end(self) -> tuple[list, bool]:
        """Конец фразы (mic_off): (что ещё отправить, слать ли mic_off в Gemini)."""
        if not self.on:
            return [], True
        out = self._decide(True) if self.state == "deciding" and self.buf else []
        sent = self.sent or bool(out)
        self._reset()
        return out, sent
