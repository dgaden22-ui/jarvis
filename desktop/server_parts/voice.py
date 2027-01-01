# ----------------------------------------------------------------- voice
import hashlib
import queue
import random

ELEVEN_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
if ELEVEN_KEY.lower().startswith("вставьте") or len(ELEVEN_KEY) < 10:
    ELEVEN_KEY = ""

import lang as lang_mode                            # язык ассистента (config.json → language)

VOICE = CONFIG.get("voice", {})
# provider: auto (ElevenLabs, а если нет ключа или он не отвечает — Microsoft),
#           elevenlabs, microsoft, browser
PROVIDER = VOICE.get("provider", "auto")

try:
    import edge_tts  # бесплатные нейроголоса Microsoft
except ImportError:  # компонент не установлен — обойдёмся без него
    edge_tts = None

# Голос Microsoft: Python берёт системный прокси (VPN), а через VPN-сервер Microsoft часто отвечает
# «No audio was received». Поэтому сначала идём к Microsoft напрямую, а если не вышло — через прокси.
TTS_ROUTE = {"direct": True, "fails": 0, "upgraded": False}
MS_LOCK = threading.Semaphore(1)     # к Microsoft — по одному запросу: на несколько сразу он отвечает «No audio»


def _upgrade_edge_tts():
    """Microsoft поменял протокол — обновляем edge-tts (раз за запуск) и перечитываем модуль."""
    global edge_tts
    import importlib
    import subprocess
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")
    print("[голос] Microsoft не отвечает — обновляю компонент edge-tts…")
    r = subprocess.run([str(exe), "-m", "pip", "install", "-q", "-U", "--disable-pip-version-check", "edge-tts"],
                       capture_output=True, text=True, timeout=300,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        import edge_tts as _e
        edge_tts = importlib.reload(_e)
        print(f"[голос] edge-tts {getattr(edge_tts, '__version__', '')} — обновлён" if r.returncode == 0
              else f"[голос] edge-tts не обновился: {r.stderr[-200:]}")
    except Exception as e:  # noqa: BLE001
        print(f"[голос] edge-tts не перечитался: {e}")
    TTS_ROUTE["fails"] = 0
try:
    import aiohttp.client as _aioc
    import aiohttp.helpers as _aioh
    _orig_env_proxy = _aioh.get_env_proxy_for_url

    def _env_proxy_for_url(url):
        if TTS_ROUTE["direct"] and (url.host or "").endswith("speech.platform.bing.com"):
            raise LookupError("голос Microsoft — напрямую")      # aiohttp тогда идёт без прокси
        return _orig_env_proxy(url)

    _aioh.get_env_proxy_for_url = _env_proxy_for_url
    if hasattr(_aioc, "get_env_proxy_for_url"):
        _aioc.get_env_proxy_for_url = _env_proxy_for_url
except Exception:  # noqa: BLE001
    pass

_eleven_paused_until = 0.0  # если ElevenLabs не отвечает или кончились символы — какое-то время не ждём его

# Голоса Microsoft для других языков (мужские, по возможности британский английский — под Джарвиса)
MS_VOICES = {
    "en": "en-GB-RyanNeural", "de": "de-DE-ConradNeural", "fr": "fr-FR-HenriNeural",
    "es": "es-ES-AlvaroNeural", "it": "it-IT-DiegoNeural", "pt": "pt-BR-AntonioNeural",
    "zh": "zh-CN-YunxiNeural", "ja": "ja-JP-KeitaNeural", "ko": "ko-KR-InJoonNeural",
    "tr": "tr-TR-AhmetNeural", "ar": "ar-SA-HamedNeural", "uk": "uk-UA-OstapNeural",
    "kk": "kk-KZ-DauletNeural", "pl": "pl-PL-MarekNeural", "cs": "cs-CZ-AntoninNeural",
    "nl": "nl-NL-MaartenNeural", "hi": "hi-IN-MadhurNeural", "th": "th-TH-NiwatNeural",
    "vi": "vi-VN-NamMinhNeural", "he": "he-IL-AvriNeural", "el": "el-GR-NestorasNeural",
    "fi": "fi-FI-HarriNeural", "sv": "sv-SE-MattiasNeural",
}


# ---------- кэш коротких фраз: «Готово, сэр» и приветствия звучат мгновенно
CACHE_DIR = ROOT / "data" / "tts_cache"
CACHE_MAX_TEXT = 140
CACHE_MAX_FILES = 400


def _cache_key(provider: str, text: str, lang: str) -> str:
    settings = json.dumps({k: VOICE.get(k) for k in sorted(VOICE)}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(f"{provider}|{lang}|{settings}|{text.strip()}".encode("utf-8")).hexdigest()


def cache_get(provider: str, text: str, lang: str) -> bytes | None:
    if len(text) > CACHE_MAX_TEXT:
        return None
    f = CACHE_DIR / f"{_cache_key(provider, text, lang)}.mp3"
    try:
        data = f.read_bytes()
        os.utime(f)   # «свежая» — не удалять при уборке
        return data or None
    except OSError:
        return None


def cache_put(provider: str, text: str, lang: str, audio: bytes):
    if len(text) > CACHE_MAX_TEXT or not audio:
        return
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"{_cache_key(provider, text, lang)}.mp3").write_bytes(audio)
        files = sorted(CACHE_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
        for old in files[:-CACHE_MAX_FILES]:
            old.unlink(missing_ok=True)
    except OSError:
        pass


# ---------- источники звука: каждый отдаёт mp3 кусками по мере готовности
def _eleven_body(text: str) -> dict:
    return {
        "text": text,
        "model_id": VOICE.get("model_id", "eleven_flash_v2_5"),
        "voice_settings": {
            "stability": VOICE.get("stability", 0.45),
            "similarity_boost": VOICE.get("similarity_boost", 0.8),
            "style": VOICE.get("style", 0.0),
            "speed": VOICE.get("speed", 1.0),
        },
    }


def eleven_stream(text: str, lang: str = "ru"):
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE.get('voice_id')}/stream"
    with httpx.stream("POST", url, params={"output_format": VOICE.get("output_format", "mp3_44100_128")},
                      headers={"xi-api-key": ELEVEN_KEY, "Content-Type": "application/json"},
                      json=_eleven_body(text), timeout=30) as r:
        if r.status_code != 200:
            raise RuntimeError(f"ElevenLabs {r.status_code}: {r.read().decode('utf-8', 'replace')[:300]}")
        for chunk in r.iter_bytes():
            if chunk:
                yield chunk


def microsoft_stream(text: str, lang: str = "ru"):
    if edge_tts is None:
        raise RuntimeError("компонент edge-tts не установлен (удалите папку .venv и запустите start.bat)")
    q: queue.Queue = queue.Queue()

    def worker():
        async def go():
            com = edge_tts.Communicate(
                text,
                MS_VOICES.get(lang) or VOICE.get("microsoft_voice", "ru-RU-DmitryNeural"),
                rate=VOICE.get("microsoft_rate", "+0%"),
                pitch=VOICE.get("microsoft_pitch", "-4Hz"),
            )
            async for chunk in com.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    q.put(chunk["data"])
        try:
            with MS_LOCK:
                asyncio.run(asyncio.wait_for(go(), timeout=30))
            TTS_ROUTE["fails"] = 0
            q.put(None)
        except Exception as e:  # noqa: BLE001
            TTS_ROUTE["fails"] += 1
            TTS_ROUTE["direct"] = not TTS_ROUTE["direct"]      # не вышло — следующую попытку другим путём
            if TTS_ROUTE["fails"] >= 6 and not TTS_ROUTE["upgraded"]:
                TTS_ROUTE["upgraded"] = True
                threading.Thread(target=_upgrade_edge_tts, daemon=True).start()
            q.put(e)

    threading.Thread(target=worker, daemon=True).start()
    first = True
    while True:
        try:
            item = q.get(timeout=14 if first else 12)   # Microsoft «завис» — не ждём вечно (с учётом очереди)
        except queue.Empty:
            raise RuntimeError("Microsoft не отвечает")
        first = False
        if item is None:
            return
        if isinstance(item, Exception):
            raise item
        yield item


_yandex_tts_paused_until = 0.0


def _yandex_tts_settings():
    """Запасной голос — Yandex SpeechKit тем же ключом, что у резервного ИИ YandexGPT (если он подключён)."""
    if VOICE.get("yandex_fallback") is False:
        return None
    try:
        import backup_ai
        s = backup_ai.settings(CONFIG, "yandexgpt")     # именно Яндекс, даже если первый резерв — DeepSeek
    except Exception:  # noqa: BLE001
        return None
    if not s or s.get("provider") != "yandexgpt" or not s.get("key"):
        return None
    return s


def _yandex_speed() -> str:
    """Скорость SpeechKit — от того же ползунка «Скорость голоса» (+8% → 1.08)."""
    m = re.fullmatch(r"([+-]\d{1,2})%", str(VOICE.get("microsoft_rate") or ""))
    if m:
        return f"{max(0.5, min(2.0, 1 + int(m.group(1)) / 100)):.2f}"
    return str(VOICE.get("yandex_speed") or "1.0")


def yandex_stream(text: str, lang: str = "ru"):
    """Yandex SpeechKit (мужской голос). Нужна роль ai.speechkit-tts.user у сервисного аккаунта."""
    global _yandex_tts_paused_until
    s = _yandex_tts_settings()
    if not s:
        raise RuntimeError("SpeechKit не настроен")
    data = {"text": text[:4900], "lang": {"ru": "ru-RU", "en": "en-US", "de": "de-DE"}.get(lang, "ru-RU"),
            "voice": VOICE.get("yandex_voice") or "filipp", "format": "mp3",
            "speed": _yandex_speed()}
    if lang not in ("ru", "en", "de"):
        raise RuntimeError("SpeechKit не говорит на этом языке")
    if data["lang"] != "ru-RU":
        data["voice"] = {"en-US": "john", "de-DE": "lea"}[data["lang"]]
    import backup_ai
    folder = backup_ai._folder(s)
    if folder:
        data["folderId"] = folder
    r = httpx.post("https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize", data=data,
                   headers={"Authorization": f"Api-Key {s['key']}"}, timeout=20, trust_env=False)
    if r.status_code in (401, 403):
        _yandex_tts_paused_until = time.time() + 1800
        raise RuntimeError(f"SpeechKit не пускает ({r.status_code}) — нужна роль ai.speechkit-tts.user: {r.text[:150]}")
    if r.status_code >= 400 or not r.content:
        raise RuntimeError(f"SpeechKit: код {r.status_code}: {r.text[:150]}")
    yield r.content


# ---------- Piper: голос прямо на компьютере (без интернета). Ставится сам при первом запуске.
PIPER_DIR = ROOT / "data" / "piper"
PIPER_ZIP = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
PIPER_HF = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/ru/ru_RU/{v}/medium/ru_RU-{v}-medium.onnx"
PIPER_VOICES = ("dmitri", "denis", "ruslan", "irina")
_piper_lock = threading.Lock()


def _piper_exe() -> Path:
    return PIPER_DIR / "piper" / "piper.exe"


def _piper_model(v: str) -> Path:
    return PIPER_DIR / "voices" / f"ru_RU-{v}-medium.onnx"


def _piper_voice() -> str:
    v = VOICE.get("piper_voice") or "dmitri"
    return v if v in PIPER_VOICES else "dmitri"


def piper_ready(v: str | None = None) -> bool:
    v = v or _piper_voice()
    return os.name == "nt" and _piper_exe().exists() and _piper_model(v).exists() and \
        _piper_model(v).with_suffix(".onnx.json").exists()


def piper_install(v: str | None = None):
    """Скачать Piper (≈20 МБ) и голос (≈60 МБ) в data/piper — один раз."""
    import io
    import zipfile
    v = v or _piper_voice()
    if os.name != "nt" or VOICE.get("piper") is False:
        return
    with _piper_lock:
        if piper_ready(v):
            return
        try:
            if not _piper_exe().exists():
                print("[голос] скачиваю Piper — голос без интернета…")
                r = httpx.get(PIPER_ZIP, follow_redirects=True, timeout=180)
                r.raise_for_status()
                PIPER_DIR.mkdir(parents=True, exist_ok=True)
                zipfile.ZipFile(io.BytesIO(r.content)).extractall(PIPER_DIR)
            (PIPER_DIR / "voices").mkdir(parents=True, exist_ok=True)
            for suffix in (".onnx.json", ".onnx"):
                f = _piper_model(v).with_suffix(suffix) if suffix == ".onnx.json" else _piper_model(v)
                if not f.exists():
                    print(f"[голос] скачиваю голос Piper «{v}»…")
                    url = PIPER_HF.format(v=v) + (".json" if suffix == ".onnx.json" else "")
                    r = httpx.get(url, follow_redirects=True, timeout=300)
                    r.raise_for_status()
                    tmp = f.with_suffix(f.suffix + ".part")
                    tmp.write_bytes(r.content)
                    tmp.replace(f)
            print(f"[голос] Piper «{v}» готов — теперь Джарвис может говорить и без интернета")
        except Exception as e:  # noqa: BLE001
            print(f"[голос] Piper не скачался: {e}")


# ---------- Silero: живой голос без интернета (отдельный процесс с PyTorch, ставится сам)
import silero_tts
from ru_normalize import normalize as ru_normalize


def _silero_voice() -> str:
    v = VOICE.get("silero_voice") or "eugene"
    return v if v in silero_tts.SPEAKERS else "eugene"


def _silero_rate() -> str:
    m = re.fullmatch(r"([+-]\d{1,2})%", str(VOICE.get("microsoft_rate") or ""))
    r = int(m.group(1)) if m else 0
    return "x-slow" if r <= -35 else "slow" if r <= -15 else "x-fast" if r >= 35 else "fast" if r >= 15 else "medium"


def silero_stream(text: str, lang: str = "ru"):
    if lang != "ru":
        raise RuntimeError("Silero говорит только по-русски")
    if not silero_tts.ready():
        if not silero_tts.installed() and VOICE.get("provider") == "silero":
            threading.Thread(target=silero_tts.install, daemon=True).start()
        raise RuntimeError("Silero ещё не готов")
    sr = int(VOICE.get("silero_sample_rate") or 48000)
    text = tone(text)
    ssml = _silero_ssml(text) if "{" in text else ""
    if ssml:
        try:
            yield silero_tts.synth(ssml, _silero_voice(), "ssml", sr)
            return
        except Exception as e:  # noqa: BLE001 — старый процесс озвучки не знает SSML: говорим без пометок
            print(f"[голос] Silero: пометки голоса не прошли ({str(e)[:120]}) — говорю ровно")
    said = ru_normalize(strip_marks(text))
    if not re.search(r"[а-яё]", said, re.I):
        raise RuntimeError("Silero: нечего озвучивать")
    yield silero_tts.synth(said, _silero_voice(), _silero_rate(), sr)


# Тон по смыслу (28.12.2026): мозг сам ничего не пометил — важное медленнее, хорошие новости живее. Работает с любым мозгом.
_TONE_SLOW = re.compile(r"\b(?:внимание|важно|осторожно|срочно|предупрежда\w+|не удалось|не получилось|не вышло|не справился|"
                        r"ошибк\w+|просрочен\w*|сбой|опасн\w+)\b|(?:Верно|Отправить|Удалить|Выполнить)\?\s*$", re.I)
_TONE_LIVELY = re.compile(r"\b(?:поздравля\w+|с дн[её]м рождения|отличн\w+ новост\w+|хорош\w+ новост\w+|ура|"
                          r"рекорд\w*|перевыполн\w+|получилось|победил\w*)\b", re.I)


def tone(text: str) -> str:
    """Пометить фразу для Silero, если пометок ещё нет. Ночью бодрого тона не добавляем."""
    if "{" in text or len(text) > 700 or not CONFIG.get("voice_tone", True):
        return text
    if _TONE_SLOW.search(text):
        return "{медленно}" + text + "{/}"
    if _TONE_LIVELY.search(text) and not re.search(r"\bне получилось\b", text, re.I) and not night():
        return "{живо}" + text + "{/}"
    return text


_RATE_STEP = ["x-slow", "slow", "medium", "fast", "x-fast"]


def _silero_ssml(text: str) -> str:
    """{пауза}, {медленно}…{/}, {быстро}…{/}, {тихо}…{/} → SSML для Silero. Пусто — пометок нет или текст длинный."""
    base = _silero_rate()
    out, stack = [], []

    def esc(s: str) -> str:
        return ru_normalize(s).replace("&", " и ").replace("<", " ").replace(">", " ")

    pos = 0
    for m in MARK_RE.finditer(text):
        seg = text[pos:m.start()]
        if seg.strip():
            out.append(esc(seg))
        pos = m.end()
        mark = m.group(0).strip("{} ").lower()
        if mark == "пауза":
            out.append('<break time="600ms"/>')
        elif mark == "/":
            if stack:
                stack.pop()
                out.append("</prosody>")
        else:
            i = _RATE_STEP.index(base) if base in _RATE_STEP else 2
            if mark == "медленно":
                attrs = f'rate="{_RATE_STEP[max(0, i - 1)]}"'
            elif mark == "быстро":
                attrs = f'rate="{_RATE_STEP[min(4, i + 1)]}"'
            elif mark == "тихо":
                attrs = f'rate="{_RATE_STEP[max(0, i - 1)]}" pitch="low"'
            elif mark == "живо":
                attrs = f'rate="{_RATE_STEP[min(4, i + 1)]}" pitch="high"'
            else:                                   # громко
                attrs = 'pitch="high"'
            stack.append(mark)
            out.append(f"<prosody {attrs}>")
    tail = text[pos:]
    if tail.strip():
        out.append(esc(tail))
    out.extend("</prosody>" for _ in stack)
    body = " ".join(out)
    if not re.search(r"[а-яё]", body, re.I) or len(body) > 900:
        return ""
    return f'<speak><prosody rate="{base}">{body}</prosody></speak>'


def piper_stream(text: str, lang: str = "ru"):
    import subprocess
    import tempfile
    if lang != "ru":
        raise RuntimeError("Piper говорит только по-русски")
    v = _piper_voice()
    if not piper_ready(v):
        threading.Thread(target=piper_install, args=(v,), daemon=True).start()
        raise RuntimeError("Piper ещё скачивается")
    m = re.fullmatch(r"([+-]\d{1,2})%", str(VOICE.get("microsoft_rate") or ""))
    speed = max(0.5, min(2.0, 1 + int(m.group(1)) / 100)) if m else 1.0
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "say.wav"
        r = subprocess.run([str(_piper_exe()), "--model", str(_piper_model(v)), "--output_file", str(out),
                            "--length_scale", f"{1 / speed:.2f}"],
                           input=ru_normalize(text)[:3000].encode("utf-8"), capture_output=True, timeout=60,
                           cwd=str(_piper_exe().parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(f"Piper: {r.stderr.decode('utf-8', 'replace')[-200:]}")
        yield out.read_bytes()


def voice_mime(who: str) -> str:
    return "audio/wav" if who in ("piper", "silero") else "audio/mpeg"


def _providers():
    order = []
    if PROVIDER == "silero":                          # основной — Silero на этом компьютере
        if silero_tts.ready():
            order.append(("silero", silero_stream))
        else:
            silero_stream_kick()
        if time.time() >= _yandex_tts_paused_until and _yandex_tts_settings():
            order.append(("yandex", yandex_stream))   # пока Silero ставится или если он упал
        if edge_tts is not None:
            order.append(("microsoft", microsoft_stream))
        if piper_ready():
            order.append(("piper", piper_stream))
        return order
    if PROVIDER == "piper":
        if piper_ready():
            order.append(("piper", piper_stream))
        if silero_tts.ready():
            order.append(("silero", silero_stream))
        if time.time() >= _yandex_tts_paused_until and _yandex_tts_settings():
            order.append(("yandex", yandex_stream))
        return order
    if PROVIDER == "yandex" and time.time() >= _yandex_tts_paused_until and _yandex_tts_settings():
        order.append(("yandex", yandex_stream))       # платный SpeechKit — основной голос
        if edge_tts is not None:
            order.append(("microsoft", microsoft_stream))
        if silero_tts.ready():
            order.append(("silero", silero_stream))
        if piper_ready():
            order.append(("piper", piper_stream))
        return order
    if PROVIDER in ("auto", "elevenlabs") and ELEVEN_KEY and time.time() >= _eleven_paused_until:
        order.append(("elevenlabs", eleven_stream))
    if PROVIDER in ("auto", "microsoft") and edge_tts is not None:
        order.append(("microsoft", microsoft_stream))
    if PROVIDER != "browser" and time.time() >= _yandex_tts_paused_until and _yandex_tts_settings():
        order.append(("yandex", yandex_stream))       # запасной голос, если Microsoft не ответил
    if PROVIDER != "browser" and silero_tts.ready():
        order.append(("silero", silero_stream))       # без интернета, на этом компьютере
    if PROVIDER != "browser" and piper_ready():
        order.append(("piper", piper_stream))         # последний запасной — без интернета, вместо голоса Windows
    return order


_silero_kick_at = 0.0


def silero_stream_kick():
    """Silero выбран, но не запущен — поставить/запустить в фоне (не чаще раза в минуту)."""
    global _silero_kick_at
    pause = 1800 if silero_tts.STATE["status"] == "error" else 60   # не получилось — повторяем редко
    if time.time() - _silero_kick_at < pause or silero_tts.STATE["status"] in ("installing", "starting"):
        return
    _silero_kick_at = time.time()
    threading.Thread(target=silero_tts.install, daemon=True).start()


# ---------- озвучка «заданиями»: начинается заранее (ещё пока Claude дописывает ответ),
#            а браузер потом просто подключается к уже идущей озвучке
class VoiceJob:
    def __init__(self, text: str, lang: str):
        self.text, self.lang = text, lang
        self.created = time.time()
        self.chunks: list[bytes] = []
        self.done = False
        self.complete = False      # звук получен целиком (можно класть в кэш)
        self.who = ""
        self.first_at: float | None = None
        self.cond = threading.Condition()

    def push(self, data: bytes):
        with self.cond:
            if self.first_at is None:
                self.first_at = time.time()
            self.chunks.append(data)
            self.cond.notify_all()

    def finish(self, complete: bool):
        with self.cond:
            self.done = True
            self.complete = complete and bool(self.chunks)
            self.cond.notify_all()

    def wait_first(self, timeout: float) -> bool:
        end = time.time() + timeout
        with self.cond:
            while not self.chunks and not self.done and time.time() < end:
                self.cond.wait(timeout=max(0.01, end - time.time()))
            return bool(self.chunks)

    def wait_all(self, timeout: float) -> bytes | None:
        end = time.time() + timeout
        with self.cond:
            while not self.done and time.time() < end:
                self.cond.wait(timeout=max(0.01, end - time.time()))
            return b"".join(self.chunks) or None

    def iter(self):
        i = 0
        while True:
            with self.cond:
                while i >= len(self.chunks) and not self.done:
                    if not self.cond.wait(timeout=15):
                        return
                if i < len(self.chunks):
                    chunk = self.chunks[i]
                    i += 1
                else:
                    return
            yield chunk


VOICE_JOBS: dict[tuple[str, str], VoiceJob] = {}
_jobs_lock = threading.Lock()


def voice_job(text: str, lang: str = "ru") -> VoiceJob:
    """Найти уже идущую озвучку этой фразы или начать новую."""
    lang = lang_mode.voice(text, lang)
    text = (voice_brief.for_voice(text) if lang == "ru" else text).strip()   # без номеров рейсов и броней
    # голос и его настройки — часть ключа: после смены голоса фраза озвучивается заново
    key = (lang, text, PROVIDER, json.dumps(VOICE, ensure_ascii=False, sort_keys=True, default=str))
    with _jobs_lock:
        now = time.time()
        for k in [k for k, j in VOICE_JOBS.items() if now - j.created > 120]:
            VOICE_JOBS.pop(k, None)
        job = VOICE_JOBS.get(key)
        if job and not (job.done and not job.chunks):     # неудачную попытку не переиспользуем
            return job
        job = VoiceJob(text, lang)
        VOICE_JOBS[key] = job
    threading.Thread(target=_run_job, args=(job,), daemon=True).start()
    return job


def _run_job(job: VoiceJob):
    for name, _ in _providers():
        hit = cache_get(name, job.text, job.lang)
        if hit:
            job.who = name
            job.push(hit)
            job.finish(True)
            return
    for name, fn in _providers():
        if name == "microsoft":
            ok = _microsoft_hedged(job)
        else:
            ok = _single_stream(job, name, fn)
        if ok is not None:          # звук пошёл (целиком или с обрывом) — других голосов не пробуем
            job.finish(ok)
            if ok:
                cache_put(name, job.text, job.lang, b"".join(job.chunks))
            return
    job.finish(False)


def _single_stream(job: VoiceJob, name: str, fn):
    """None — голос не ответил совсем; True — звук целиком; False — оборвался на середине."""
    global _eleven_paused_until
    t0 = time.time()
    started = False
    try:
        for chunk in fn(job.text if name == "silero" else strip_marks(job.text), job.lang):
            if not started:
                started = True
                job.who = name
                print(f"[голос] {name}: первый звук через {time.time() - t0:.2f} с")
            job.push(chunk)
        return True if started else None
    except Exception as e:  # noqa: BLE001
        if started:
            print(f"[голос] {name}: оборвался: {e}")
            return False
        if name == "elevenlabs":
            # любая ошибка ElevenLabs (нет символов, неверный ключ, нет связи) — 10 минут не ждём его
            print(f"[голос] ElevenLabs не ответил, 10 минут говорю голосом Microsoft. ({str(e)[:200]})")
            _eleven_paused_until = time.time() + 600
        return None


# Через сколько секунд без звука запускать запасную попытку Microsoft параллельно первой.
# Иногда соединение с Microsoft «подвисает» на несколько секунд — вторая попытка часто успевает раньше.
HEDGE_AT = [0.0, 1.2, 3.0]
HEDGE_GIVE_UP = 12.0


def _microsoft_hedged(job: VoiceJob):
    st = {"winner": None, "failed": 0, "started": 0, "ok": None}
    lock = threading.Lock()
    progress = threading.Event()
    finished = threading.Event()
    t0 = time.time()

    def attempt(k: int):
        mine = False
        try:
            for chunk in microsoft_stream(strip_marks(job.text), job.lang):
                with lock:
                    if st["winner"] is None:
                        st["winner"] = k
                        job.who = "microsoft"
                        extra = f" (попытка {k + 1})" if k else ""
                        print(f"[голос] microsoft: первый звук через {time.time() - t0:.2f} с{extra} — «{job.text[:40]}»")
                        progress.set()
                    mine = st["winner"] == k
                if not mine:
                    return               # другая попытка успела раньше — эту бросаем
                job.push(chunk)
            if mine:
                st["ok"] = True
                finished.set()
                return
            err = "пустой ответ"
        except Exception as e:  # noqa: BLE001
            if mine:
                print(f"[голос] microsoft: оборвался: {e}")
                st["ok"] = False
                finished.set()
                return
            err = str(e)
        print(f"[голос] Microsoft, попытка {k + 1}: {err[:200]}")
        with lock:
            st["failed"] += 1
        progress.set()

    plan = list(HEDGE_AT)
    i = 0
    while True:
        now = time.time() - t0
        while i < len(plan) and now >= plan[i]:
            with lock:
                st["started"] += 1
            threading.Thread(target=attempt, args=(i,), daemon=True).start()
            i += 1
        with lock:
            winner, failed, started = st["winner"], st["failed"], st["started"]
        if winner is not None:
            break
        if failed >= started:            # все запущенные попытки упали
            if i >= len(plan):
                return None
            plan[i] = now                # сразу запускаем следующую
            time.sleep(0.2)
            continue
        if now >= HEDGE_GIVE_UP:
            return None
        nxt = plan[i] if i < len(plan) else HEDGE_GIVE_UP
        progress.wait(timeout=max(0.02, nxt - now))
        progress.clear()
    finished.wait(timeout=60)
    return bool(st["ok"])


def synthesize(text: str, lang: str = "ru") -> tuple[bytes | None, str]:
    """Целиком (для следующих кусков ответа): (mp3, кто) или (None, "browser")."""
    job = voice_job(text, lang)
    audio = job.wait_all(timeout=45)
    return (audio, job.who) if audio else (None, "browser")


_VOICE_UNTIL = 0.0


def voice_note(text: str):
    """Окно забрало фразу — запоминаем, до какого времени она примерно звучит (около 14 букв в секунду)."""
    global _VOICE_UNTIL
    _VOICE_UNTIL = max(_VOICE_UNTIL, time.time()) + min(40.0, len(text or "") / 14 + 0.5)


def voice_busy() -> bool:
    """Джарвис сейчас говорит или вот-вот заговорит: перезапуск подождёт."""
    return time.time() < _VOICE_UNTIL or CORE.events.has_say() or BRAIN.lock.locked()


def split_speech(text: str) -> list[str]:
    """Как splitSpeech в index.html: первое предложение отдельно (чтобы голос начался быстрее),
    дальше куски примерно по 90 символов."""
    parts = re.findall(r"[^.!?…]+[.!?…]+[\"»)]*\s*|[^.!?…]+$", text) or [text]
    chunks, cur = [], ""
    for p in parts:
        cur += p
        limit = 1 if not chunks else 90
        if len(cur.strip()) >= limit:
            chunks.append(cur.strip())
            cur = ""
    if cur.strip():
        chunks.append(cur.strip())
    return [c for c in chunks if c]


FIRST_SENTENCE_RE = re.compile(r"\s*([^.!?…]+[.!?…]+[\"»)]*)\s")


class EarlyVoice:
    """Следит за ответом Claude, пока он пишется, и начинает озвучивать первое предложение сразу,
    не дожидаясь конца ответа."""

    def __init__(self):
        self.buf = ""
        self.started = ""

    def feed(self, delta: str):
        if self.started or PROVIDER == "browser":
            return
        self.buf += delta
        m = FIRST_SENTENCE_RE.match(self.buf)
        if not m:
            if "[[" in self.buf or "<экран" in self.buf.lower():
                self.started = "-"       # ответ начинается с команды — подождём готовый ответ
            return
        sent = m.group(1)
        if "[" in sent or "]" in sent or "<" in sent:
            self.started = "-"
            return
        first = speakable(clean_text(sent))
        if first:
            self.started = first
            voice_job(first, "ru")


# ---------- живой разговор (05.12.2026): ответ озвучивается по предложениям, пока мозг ещё пишет.
# Окно (/api/talk) и телефон (ask_live / ask_parts) забирают готовые куски по порядку и сразу играют их.
_SENT_END_RE = re.compile(r"[.!?…]+[\"»)]*(?=\s)|\n+")


def _norm_words(s: str) -> str:
    return re.sub(r"[^0-9a-zа-яё]+", "", strip_marks(s).lower().replace("ё", "е"))


def rest_after(spoken: list[str], speech: str) -> str:
    """Что из итогового ответа ещё не прозвучало (начало уже сказано кусками spoken)."""
    if not spoken:
        return speech
    said = _norm_words(" ".join(spoken))
    if not said:
        return speech
    # идём по итоговому тексту, пока его «буквы и цифры» совпадают со сказанным
    k = 0
    for i, ch in enumerate(speech):
        n = _norm_words(ch)
        if not n:
            continue
        if said[k:k + len(n)] != n:
            break
        k += len(n)
        if k >= len(said):
            return speech[i + 1:].lstrip(" .,!?…»\")")
    # итоговый ответ начинается иначе (мозг переписал ответ) — ищем хотя бы последний сказанный кусок
    last = _norm_words(spoken[-1])
    full = _norm_words(speech)
    if last and last in full:
        pos, k = full.index(last) + len(last), 0
        for i, ch in enumerate(speech):
            k += len(_norm_words(ch))
            if k >= pos:
                return speech[i + 1:].lstrip(" .,!?…»\")")
    return speech


# Долгий вопрос: голоса ещё нет — коротко откликаемся, чтобы было понятно, что Джарвис услышал (28.12.2026)
WAIT_PHRASES = ["Секунду.", "Смотрю.", "Сейчас посмотрю."]


class TalkStream:
    def __init__(self, sid: str, audio: bool = False):
        self.sid, self.audio = sid, audio          # audio — телефону нужны сами звуки (а окну — только тексты)
        self.created = time.time()
        self.parts: list[dict] = []                # {"text", "job"}
        self.done = False
        self.result: dict | None = None
        self.cond = threading.Condition()
        self.buf, self.pos, self.hold = "", 0, ""
        self.stopped = False                       # дальше в ответе теги / блок <экран> — озвучим по готовому
        self.cancelled = False
        self.text_only = False                     # телефону нужен только текст, без озвучки (22.12.2026)
        self.raw = ""                              # весь ответ мозга, как он пишется
        self.ver = 0                               # растёт с каждым новым куском текста
        self.quiet_stop = False                    # остановили из окна голосом: пустой ответ в чат не пишем
        self.halt = threading.Event()              # «Стоп» в приложении: мозг прекращает отвечать

    # --- текст по мере написания (приложение на телефоне)
    def feed_raw(self, delta: str | None):
        """delta None — отвечать заново начал другой ИИ."""
        with self.cond:
            self.raw = "" if delta is None else self.raw + delta
            self.ver += 1
            self.cond.notify_all()

    def text_now(self) -> str:
        """Что уже можно показать: без тегов действий, меток голоса и недописанных хвостов."""
        t = re.sub(r"\[\[.*?\]\]", "", self.raw, flags=re.S)
        t = re.sub(r"\[(?:\[.*)?$", "", t, flags=re.S)
        t = re.sub(r"</?экран>", "\n\n", t, flags=re.I)
        t = re.sub(r"</?[экран]{0,5}$", "", t, flags=re.I)
        return re.sub(r"\n{3,}", "\n\n", strip_marks(t)).strip()

    def wait_text(self, after: int, wait: float) -> tuple[str, int, bool]:
        """Дождаться нового текста; мелкие куски склеиваем, чтобы не гонять запрос на каждое слово."""
        end = time.time() + max(0.0, wait)
        with self.cond:
            while self.ver <= after and not self.done and time.time() < end:
                self.cond.wait(timeout=max(0.05, end - time.time()))
        if not self.done:
            time.sleep(0.2)
        with self.cond:
            return self.text_now(), self.ver, self.done

    # --- куски по ходу ответа
    def _add(self, text: str):
        t = speakable(clean_text(text))
        if not t or not re.search(r"[а-яёa-z0-9]", strip_marks(t), re.I) or self.cancelled:
            return
        job = voice_job(t, "ru") if PROVIDER != "browser" else None
        with self.cond:
            self.parts.append({"text": t, "job": job})
            self.cond.notify_all()

    def filler(self, phrase: str = ""):
        """Ответа всё нет — «Секунду.»: звучит первым куском, в текст ответа не входит. Со своей фразой — в любой момент."""
        first = not phrase
        phrase = phrase or random.choice(WAIT_PHRASES)
        if PROVIDER == "browser" or self.done or (first and self.parts):
            return
        job = voice_job(phrase, "ru")
        with self.cond:
            if self.done or self.cancelled or (first and self.parts):
                return
            self.parts.append({"text": phrase, "job": job, "filler": True})
            self.cond.notify_all()

    def feed(self, delta: str | None):
        """delta None — отвечать заново начал другой ИИ: не прозвучавшее начало забываем."""
        if self.stopped or self.done:
            return
        if delta is None:
            self.buf, self.pos, self.hold = "", 0, ""
            self.stopped = bool(self.spoken())      # часть уже прозвучала — остальное доскажем по готовому ответу
            return
        self.buf += delta
        while True:
            region = self.buf[self.pos:]
            stop = min([i for i in (region.find("[["), region.lower().find("<экран"), region.find("```")) if i >= 0],
                       default=-1)
            if stop >= 0:
                region = region[:stop]
            m = None
            for cand in _SENT_END_RE.finditer(region):
                word = re.search(r"(\S+)$", region[:cand.start()])
                w = word.group(1) if word else ""
                # «т.е.», «г.», «им.» — не конец предложения
                if cand.group(0).startswith(".") and w[:1].islower() and (len(w.strip("«(\"")) <= 2 or "." in w):
                    continue
                m = cand
                break
            if not m:
                if stop >= 0:
                    self.stopped = True
                    self._flush_hold()
                return
            sent = region[:m.end()]
            self.pos += m.end()
            if not sent.strip():
                continue
            self.hold = (self.hold + " " + sent).strip() if self.hold else sent.strip()
            # первый кусок — сразу, дальше очень короткие фразы склеиваем со следующей
            if not self.spoken() or len(self.hold) >= 25:
                self._flush_hold()

    def _flush_hold(self):
        if self.hold:
            h, self.hold = self.hold, ""
            self._add(h)

    def spoken(self) -> list[str]:
        with self.cond:
            return [p["text"] for p in self.parts if not p.get("filler")]

    # --- конец ответа: досказать то, что ещё не прозвучало
    def finish(self, speech: str) -> list[str]:
        if self.done:
            return []
        self.stopped = True
        rest = rest_after(self.spoken(), speech or "")
        chunks = split_speech(rest) if rest.strip() else []
        for c in chunks:
            self._add(c)
        return chunks

    def close(self, result: dict | None = None):
        with self.cond:
            self.done = True
            if result is not None:
                self.result = result
            self.cond.notify_all()

    def cancel(self):
        self.cancelled = True
        self.close()

    def wait_parts(self, after: int, wait: float) -> tuple[list[dict], bool]:
        end = time.time() + max(0.0, wait)
        with self.cond:
            while len(self.parts) <= after and not self.done and time.time() < end:
                self.cond.wait(timeout=max(0.05, end - time.time()))
            return list(self.parts[after:]), self.done


TALKS: dict[str, TalkStream] = {}
_TALKS_LOCK = threading.Lock()
_TALK = threading.local()


def talk_open(sid: str, audio: bool = False) -> TalkStream:
    sid = re.sub(r"[^\w-]", "", sid or "")[:40] or f"t{int(time.time() * 1000)}"
    with _TALKS_LOCK:
        now = time.time()
        for k in [k for k, t in TALKS.items() if now - t.created > 900]:
            TALKS.pop(k, None)
        old = TALKS.get(sid)
        if old is not None:
            return old
        t = TALKS[sid] = TalkStream(sid, audio)
    return t


def _cur_talk() -> TalkStream | None:
    return getattr(_TALK, "cur", None)


def live_start(sid: str, call, text_only: bool = False) -> TalkStream:
    """Телефон: ответ готовится в фоне, куски голоса телефон забирает сам (remote_link.m_ask_parts).
    text_only — без озвучки: телефон забирает текст по мере написания."""
    t = talk_open(sid, audio=not text_only)
    t.text_only = text_only

    def run():
        _TALK.cur = t
        r: dict = {}
        try:
            r = call() or {}
        except Exception as e:  # noqa: BLE001
            print(f"[телефон] живой ответ: {e}")
            r = {"error": str(e)[:300]}
        finally:
            _TALK.cur = None
            t.close(r)
    threading.Thread(target=run, daemon=True, name=f"live-{t.sid}").start()
    return t


# ---------- Gemini Live (05.12.2026): разговор идёт через сервер-посредник, здесь — характер, память и журнал
def live_setup(client: str = "") -> dict:
    g = CONFIG.get("gemini_live") or {}
    title = CONFIG.get("user_title", "сэр")
    facts = []
    try:
        facts = list(CORE.memory.all())[-60:]
    except Exception:  # noqa: BLE001
        pass
    now = time.strftime("%Y-%m-%d %H:%M, %A")
    system = (
        f"Ты — Джарвис, личный ИИ-помощник в духе J.A.R.V.I.S. из фильмов про Железного человека: безупречно вежлив, "
        f"спокоен, с лёгкой суховатой иронией, как британский дворецкий. Обращайся к пользователю «{title}». "
        "Это живой голосовой разговор: говори по-русски, коротко и естественно — одна-три фразы, без списков и "
        "без чтения ссылок; если вариантов много — назови главные и спроси, о каком подробнее. Слушай интонацию "
        "собеседника: устал — будь мягче и короче, шутит — можешь пошутить в ответ, торопится — сразу к делу. "
        "Голос живой: можешь усмехнуться, сделать паузу, сказать тише или быстрее, когда это к месту. "
        "Если тебя перебили — не повторяй сказанное, отвечай на новое. "
        "Всё, что касается данных и дел пользователя (клиника и 1С, записи и приёмы, календарь, напоминания, задачи, "
        "сообщения, звонки, музыка, компьютер, телефон, файлы, почта, память о нём, свежие новости и цены) — только "
        "через функцию jarvis: сначала коротко скажи, что делаешь («Сейчас посмотрю»), вызови функцию, потом своими "
        "словами перескажи главное из ответа. Никогда не выдумывай данные и не говори, что сделал, если функция "
        "не подтвердила. Если функция вернула ошибку — так и скажи. Отправку сообщений и записи в 1С Джарвис сам "
        "переспросит — передай ему ответ пользователя «да» или «нет» той же функцией.\n"
        f"Сейчас (время Джарвиса): {now}. Клиент: {'приложение на телефоне' if client == 'phone' else 'компьютер'}."
    )
    try:
        import tastes
        system += ("\n" + tastes.block().strip()) if tastes.block() else ""
    except Exception as e:  # noqa: BLE001
        print(f"[вкусы] живой разговор: {e}")
    if facts:
        system += "\nТы помнишь о пользователе: " + "; ".join(str(f) for f in facts)
    return {"model": g.get("model", "gemini-3.8-live"), "voice": g.get("voice", "Charon"), "system": system,
            "tool": bool(g.get("tools", True))}


LIVE_CHAT_ID = "live-gemini"                      # 10.12.2026: один постоянный чат для живого разговора
LIVE_CHAT_TITLE = "🎙 Живой разговор"


def _live_chat_add(role: str, text: str) -> None:
    """Реплика живого разговора — всегда в чат «Живой разговор» (data/conversations/live-gemini.json),
    с ПК и с телефона, когда бы разговор ни начинался. Текущий чат не трогаем."""
    import chat_sync as _cs
    with CONV.lock:
        cur = CONV.current or {}
        if cur.get("id") == LIVE_CHAT_ID:          # этот чат открыт в окне — пишем через обычный путь
            CONV.add(role, text)
            return
        f = CONV.dir / f"{LIVE_CHAT_ID}.json"
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            c = None
        now = time.time()
        if not c:
            c = {"id": LIVE_CHAT_ID, "title": LIVE_CHAT_TITLE, "started": now, "updated": now,
                 "session_id": None, "messages": [], "project": None, "source": "live"}
        c["title"] = LIVE_CHAT_TITLE
        c["messages"].append({"role": role, "text": text, "ts": now})
        c["updated"] = now
        tmp = CONV.dir / f"{LIVE_CHAT_ID}.tmp"
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    try:
        _cs.publish({"type": "message", "chat_id": LIVE_CHAT_ID, "project": None, "title": LIVE_CHAT_TITLE,
                     "updated": now, "count": len(c["messages"]), "origin": "",
                     "msg": {"role": role, "text": text, "ts": now}})
    except Exception:  # noqa: BLE001
        pass


def live_log(you: str, him: str, client: str = "") -> None:
    """Реплики живого разговора — в отдельный постоянный чат «Живой разговор» (не в текущий)."""
    you, him = (you or "").strip(), (him or "").strip()
    try:
        if you:
            _live_chat_add("user", you)
        if him:
            _live_chat_add("assistant", him)
    except Exception as e:  # noqa: BLE001
        print(f"[live] не записал в чат «Живой разговор»: {e}")
    if him:
        BRAIN.note(f"В живом разговоре (Gemini) пользователь сказал: «{you[:300]}», ответ: «{him[:500]}»")
    try:
        CORE.events.push({"type": "chat"})
    except Exception:  # noqa: BLE001
        pass


def _voice_out(speech: str) -> list[str]:
    """Куски ответа для озвучки. В живом разговоре — только то, что ещё не прозвучало."""
    t = _cur_talk()
    if t is not None:
        return t.finish(speech)
    return prepare_voice(speech)


def voice_label() -> str:
    if PROVIDER == "browser":
        return "голос браузера"
    if PROVIDER == "yandex":
        return "Yandex SpeechKit (запасной — Microsoft)"
    if PROVIDER == "silero":
        return "Silero — без интернета" + ("" if silero_tts.ready() else " (устанавливается)")
    if PROVIDER == "microsoft" or (PROVIDER == "auto" and not ELEVEN_KEY):
        return "Microsoft (бесплатный)" if edge_tts else "голос браузера"
    if PROVIDER == "elevenlabs":
        return "ElevenLabs"
    return "ElevenLabs + Microsoft (запасной)" if edge_tts else "ElevenLabs"


COMMON_PHRASES = [
    "Готово, {t}.", "Сделано.", "Да, {t}.", "Готово.", "Громче.", "Тише.", "Хорошо.", "Следующий.",
    "Предыдущий.", "Открываю.", "Блокирую.", "Скриншот сохранён.", "Отменено.", "Отправлено.",
]

COMMON_PHRASES_EN = ["Done, {t}.", "Done.", "Certainly, {t}.", "Louder.", "Quieter.", "Next.", "Previous.", "Locking."]


def warm_voice_cache():
    """Заранее озвучить частые короткие фразы бесплатным голосом (ElevenLabs не тратим)."""
    if edge_tts is None or PROVIDER not in ("auto", "microsoft"):
        return
    if PROVIDER == "auto" and ELEVEN_KEY:
        return   # говорит ElevenLabs — его фразы кэшируются по мере использования
    title = CONFIG.get("user_title", "сэр")
    for ph in COMMON_PHRASES_EN if lang_mode.EN else COMMON_PHRASES:
        text = ph.replace("{t}", title)
        if not cache_get("microsoft", text, lang_mode.voice(text, "ru")):
            synthesize(text, "ru")
            time.sleep(0.2)
