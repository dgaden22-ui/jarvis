"""Gemini (Google): анализ картинок и видео, создание картинок и видео.

Запросы к Google идут через прокси VPN (google_net.py) — из России напрямую Gemini не работает.
Ключ — GEMINI_API_KEY в keys.env. Модели — config.json → gemini (можно менять без правки кода):
  text_model  — анализ (по умолчанию gemini-3.5-flash), image_model — картинки (gemini-3.1-flash-image),
  video_model — видео (gemini-omni-1.2-flash, Interactions API; Veo у ключа больше нет). «[[gemini: models]]» — какие модели доступны ключу.
Готовые файлы — data/gemini/; на телефон уходят в чат, на компьютере открываются сами.
"""
from __future__ import annotations

try:
    import safe_io
except ImportError:                                   # файл запущен отдельно, не из папки Джарвиса
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    import safe_io
import mimetypes
import os
import re
import sys
import threading
import time
from pathlib import Path

NAME = "gemini"
DESCRIPTION = (
    "Gemini от Google — для картинок и видео. Аргумент: "
    "«look | что спросить | файл» — разобрать картинку, фото, скан или ВИДЕО (файл — имя приложенного файла, путь, "
    "«камера» — снимок с камеры, «экран» — скриншот; без файла — последний приложенный файл); "
    "«draw | описание» — нарисовать картинку; «edit | что изменить | файл» — изменить картинку (без файла — "
    "последнюю созданную); «video | описание | параметры» — создать видео моделью Gemini Omni (платно, ~0,1 $ за секунду, "
    "1–3 мин, сообщит, когда готово). Параметры через « | », все необязательные: «файл» — картинка-старт ИЛИ видео "
    "пользователя («видео.mp4@5» — кадр на 5-й секунде; без @ у видео берётся последний кадр: ролик «продолжается»); "
    "«last=файл» — последний кадр (нужен старт); «ref=файл1,файл2…до 6» — образцы персонажа/предмета/стиля (картинки или "
    "кадры видео); «edit=последнее» или «edit=имя.mp4» — ПЕРЕДЕЛАТЬ видео по тексту (video-to-video: «сделай мяч синим», "
    "«убери предмет», «добавь дождь»); «extend=последнее» или «extend=имя.mp4» — продолжить видео ещё на 3–10 с; "
    "«aspect=9:16|16:9», «res=360p|720p|1080p|4k», «dur=3…15» (секунд). Видео, сделанное самим Gemini, правится и "
    "продлевается всегда (до ~сутки после создания); СВОЁ видео пользователя Google принимает только если Джарвис "
    "выходит в сеть не через Европу/Великобританию — иначе запасной вариант: продолжение с последнего кадра. "
    "«send» — прислать на телефон последний созданный файл (картинку или видео); "
    "«balance» — сколько осталось денег на Gemini (расчёт Джарвиса); «topup | сумма» — пользователь пополнил баланс "
    "(в долларах); «set | сумма» — по AI Studio сейчас осталось столько; «models» — список доступных моделей; "
    "«check» — проверить связь с Gemini. "
    "НЕ ДЛЯ МОНТАЖА: если в результате должно остаться настоящее видео или фото пользователя (склеить, обрезать, "
    "вставить его ролик в заставку, упаковку, рамку, наложить титры или музыку) — это не генерация, поручи агенту "
    "(действие agent): он смонтирует кодом из материалов пользователя.")
EXAMPLE = "[[gemini: draw | логотип стоматологии в бирюзовых тонах]]"

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "gemini"
UPLOADS = ROOT / "data" / "uploads"
DEFAULTS = {"text_model": "gemini-3.5-flash", "text_fallback": "gemini-3.1-flash-lite",
            "image_model": "gemini-3.1-flash-image", "image_fallback": "gemini-3-pro-image",
            "video_model": "gemini-omni-1.2-flash",
            "open_on_pc": True, "video_seconds": 8}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic"}
VID_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp"}
DOC_EXT = {".pdf"}
_LAST: dict = {"image": None}


def _cfg(ctx) -> dict:
    return {**DEFAULTS, **((ctx.get("config") or {}).get("gemini") or {})}


def _deliver(path: Path, ctx) -> None:
    """Готовый файл: на телефон (если просьба оттуда) и открыть на компьютере."""
    send = getattr(sys.modules.get("__main__"), "_send_file_to_phone", None)
    if send:
        try:
            send(str(path))
        except Exception:  # noqa: BLE001
            pass
    if _cfg(ctx).get("open_on_pc") and os.name == "nt":
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError:
            pass


def _find_file(spec: str) -> Path:
    s = (spec or "").strip().strip('"«»')
    low = s.lower()
    if low in ("камера", "камеру", "с камеры", "camera"):
        import camera_link
        return camera_link.snapshot()
    if low in ("экран", "скриншот", "screen"):
        from PIL import ImageGrab
        OUT.mkdir(parents=True, exist_ok=True)
        p = OUT / time.strftime("экран_%Y-%m-%d_%H-%M-%S.png")
        ImageGrab.grab(all_screens=True).save(p)
        return p
    if low in ("последняя", "последнюю", "last") and _LAST["image"]:
        return _LAST["image"]
    if s and Path(s).is_file():
        return Path(s)
    files = []
    for d in (UPLOADS, OUT):
        if d.exists():
            files += [f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in IMG_EXT | VID_EXT | DOC_EXT
                      and "to_phone" not in f.parts]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    if s:
        hit = [f for f in files if low in f.name.lower()]
        if hit:
            return hit[0]
        raise FileNotFoundError(f"не нашёл файл «{s}»")
    if files and time.time() - files[0].stat().st_mtime < 3 * 3600:
        return files[0]
    raise FileNotFoundError("нет файла: приложите картинку или видео в чат (📎) или скажите «камера» / «экран»")


def _media_part(client, path: Path):
    """Картинка — прямо в запрос; видео и большие файлы — через загрузку в Google (File API)."""
    from google.genai import types
    mime = mimetypes.guess_type(path.name)[0] or ("video/mp4" if path.suffix.lower() in VID_EXT else "image/jpeg")
    size = path.stat().st_size
    if path.suffix.lower() in IMG_EXT and size < 15 * 1024 * 1024:
        return types.Part.from_bytes(data=path.read_bytes(), mime_type=mime)
    f = client.files.upload(file=str(path), config={"mime_type": mime})
    for _ in range(120):                       # видео Google обрабатывает до пары минут
        state = str(getattr(f.state, "name", f.state) or "")
        if state == "ACTIVE":
            break
        if state == "FAILED":
            raise RuntimeError("Google не смог обработать файл")
        time.sleep(2)
        f = client.files.get(name=f.name)
    return f


def _text(client, cfg, contents) -> str:
    err = None
    for model in dict.fromkeys([cfg["text_model"], cfg["text_fallback"], "gemini-3.1-flash-lite"]):
        try:
            r = client.models.generate_content(model=model, contents=contents)
            _usage(model, r)
            return (r.text or "").strip() or "Gemini ничего не ответил."
        except Exception as e:  # noqa: BLE001
            err = e
            if not _retryable(e):
                break
            print(f"[gemini] {model}: {str(e)[:80]} — пробую другую модель")
    raise RuntimeError(_explain(err))


def _retryable(e) -> bool:
    """Модель перегружена (503), кончился её лимит (429) или её нет (404) — можно попробовать другую."""
    t = str(e)
    return any(k in t for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")) \
        or "not found" in t.lower() or "high demand" in t.lower()


def _explain(e) -> str:
    t = str(e)
    if "location" in t.lower():
        return ("Google не пускает из России, а прокси VPN не найден. Включите VPN-программу (Hiddify) в режиме "
                "прокси или впишите адрес в config.json → gemini.proxy")
    if "API_KEY_INVALID" in t or "API key not valid" in t:
        return "Google не принял ключ GEMINI_API_KEY"
    if "billing" in t.lower() or "FAILED_PRECONDITION" in t:
        return "эта функция платная — нужен ключ с включённой оплатой (Cloud Billing) в Google AI Studio"
    if "503" in t or "high demand" in t.lower():
        return "модели Google сейчас перегружены — попробуйте через пару минут"
    if "RESOURCE_EXHAUSTED" in t or "429" in t:
        return "кончился лимит запросов Google (бесплатный уровень) — подождите или включите оплату"
    return t[:300]


def _save_images(resp, prefix: str) -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    out = []
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            data = getattr(part, "inline_data", None)
            if data and data.data:
                ext = mimetypes.guess_extension(data.mime_type or "image/png") or ".png"
                p = OUT / f"{prefix}_{time.strftime('%Y-%m-%d_%H-%M-%S')}_{len(out) + 1}{ext}"
                p.write_bytes(data.data)
                out.append(p)
    return out


def _draw(client, cfg, prompt: str, src: Path | None, ctx) -> str:
    from google.genai import types
    contents = [prompt]
    if src:
        contents = [types.Part.from_bytes(data=src.read_bytes(),
                                          mime_type=mimetypes.guess_type(src.name)[0] or "image/png"), prompt]
    r, err = None, None
    for model in dict.fromkeys([cfg["image_model"], cfg["image_fallback"]]):
        try:
            r = client.models.generate_content(model=model, contents=contents,
                                               config=types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"]))
            break
        except Exception as e:  # noqa: BLE001
            err = e
            if not _retryable(e):
                break
            print(f"[gemini] {model}: {str(e)[:80]} — пробую другую модель")
    if r is None:
        raise RuntimeError(_explain(err))
    imgs = _save_images(r, "картинка")
    _usage(model, r, images=len(imgs))
    if not imgs:
        txt = (getattr(r, "text", "") or "").strip()
        raise RuntimeError("картинка не получилась" + (f": {txt[:200]}" if txt else ""))
    _LAST["image"] = imgs[0]
    for p in imgs:
        _deliver(p, ctx)
    return f"Готово: {imgs[0].name}" + (f" и ещё {len(imgs) - 1}" if len(imgs) > 1 else "") + "."


_IDX = OUT / "omni_index.json"          # видео, сделанные Gemini: имя файла -> номер запроса (по нему его можно править)
RES_PRICE = {"360p": 0.05, "720p": 0.10, "1080p": 0.15, "4k": 0.30}   # $ за секунду видео (грубо, по прайсу Google)


def _idx_load() -> dict:
    try:
        import json
        return json.loads(_IDX.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _idx_add(name: str, iid: str) -> None:
    import json
    d = _idx_load()
    d[name] = {"id": iid, "t": time.time()}
    OUT.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(_IDX, json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _ffmpeg() -> str | None:
    import shutil
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return None


def _extract_frame(video: Path, at: str = "last") -> Path:
    """Кадр из видео: at — секунды (5 или 2.5), «last» — последний, «first» — первый."""
    import subprocess
    ff = _ffmpeg()
    if not ff:
        raise RuntimeError("не нашёл ffmpeg, чтобы вырезать кадр из видео")
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"кадр_{video.stem[:30]}_{at}_{int(time.time())}.png"
    at = (at or "last").lower()
    last = at in ("last", "последний", "конец")
    pre = ["-sseof", "-0.3"] if last else ([] if at in ("first", "первый", "начало") else ["-ss", str(float(at.replace(",", ".")))])
    cmd = [ff, "-y", "-v", "error", *pre, "-i", str(video)] + (["-update", "1"] if last else ["-frames:v", "1"]) + [str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not out.exists():
        raise RuntimeError("не удалось вырезать кадр: " + (r.stderr or "")[:150])
    return out


def _split_at(spec: str) -> tuple[str, str | None]:
    spec = (spec or "").strip().strip('"«»')
    if "@" in spec:
        a, b = spec.rsplit("@", 1)
        return a.strip(), b.strip()
    return spec, None


def _image_from(spec: str) -> Path:
    """Файл-картинка или видео (с необязательным «@секунда»/«@last») -> путь к картинке."""
    name, at = _split_at(spec)
    f = _find_file(name)
    if f.suffix.lower() in VID_EXT:
        return _extract_frame(f, at or "last")
    if f.suffix.lower() not in IMG_EXT:
        raise RuntimeError(f"«{f.name}» — не картинка и не видео")
    return f


def _img_item(path: Path) -> dict:
    import base64
    if path.suffix.lower() == ".heic":
        raise RuntimeError("формат HEIC не подходит — пришлите JPG/PNG")
    return {"type": "image", "data": base64.b64encode(path.read_bytes()).decode(),
            "mime_type": mimetypes.guess_type(path.name)[0] or "image/png"}


def _parse_video_opts(parts: list[str]) -> dict:
    o: dict = {"start": None, "last": None, "ref": [], "edit": None, "extend": None,
               "aspect": None, "res": None, "dur": None}
    for x in parts:
        if not x:
            continue
        m = re.match(r"^(start|last|ref|edit|extend|aspect|res|dur)\s*=\s*(.+)$", x, re.I)
        if not m:
            if o["start"] is None:
                o["start"] = x
            continue
        k, v = m.group(1).lower(), m.group(2).strip()
        if k == "ref":
            o["ref"] = [i.strip() for i in v.split(",") if i.strip()][:6]
        else:
            o[k] = v
    return o


def _is_last(spec: str) -> bool:
    return (spec or "").strip().strip('"«»').lower() in ("", "последнее", "последний", "последнюю", "last")


def _prev_id(spec: str) -> tuple[str, str] | None:
    """Номер запроса Gemini для видео, сделанного им самим (по имени файла или «последнее»)."""
    d = _idx_load()
    items = sorted(d.items(), key=lambda kv: kv[1]["t"], reverse=True)
    if _is_last(spec):
        hit = items[:1]
    else:
        name = _split_at(spec)[0].lower()
        hit = [kv for kv in items if name in kv[0].lower()][:1]
    if hit and time.time() - hit[0][1]["t"] < 23 * 3600:
        return hit[0][1]["id"], hit[0][0]
    return None


def _upload_video(client, path: Path):
    return _media_part(client, path)


def _save_output(client, ov, path: Path) -> None:
    import base64
    data = getattr(ov, "data", None)
    if data:
        path.write_bytes(base64.b64decode(data))
        return
    uri = getattr(ov, "uri", None)
    if not uri:
        raise RuntimeError("Google не вернул видео")
    name = "files/" + uri.rstrip("/").split("/files/")[-1].split(":")[0]
    f = client.files.get(name=name)
    for _ in range(60):
        if str(getattr(f.state, "name", f.state)) == "ACTIVE":
            break
        time.sleep(3)
        f = client.files.get(name=name)
    path.write_bytes(client.files.download(file=f))


def _video_job(cfg, prompt: str, o: dict, ctx):
    t0 = time.time()
    note = ""
    try:
        mode = "edit" if o.get("edit") else "extend" if o.get("extend") else None
        own_video = bool(mode and o.get(mode) and not _prev_id(o[mode]) and not _is_last(o[mode]))
        client = _client(video_upload=own_video)     # своё видео — через прокси в стране, где Google его принимает
        rf = {"type": "video"}
        if o.get("aspect"):
            rf["aspect_ratio"] = o["aspect"]
        res = (o.get("res") or "720p").lower()
        rf["resolution"] = res
        secs = int(float(o["dur"])) if o.get("dur") else int(cfg.get("video_seconds", 8))
        secs = max(3, min(15, secs))
        rf["duration"] = f"{secs}s"
        kw = {}
        items: list = []
        text = prompt
        if mode:
            if o["start"] or o["last"] or o["ref"]:
                raise RuntimeError("правку/продление нельзя совмещать со стартовым кадром и образцами")
            spec = o[mode]
            if mode == "extend":
                text = "Continue the scene. " + prompt
            prev = _prev_id(spec)
            if prev:                               # видео сделал сам Gemini — правим по номеру запроса, без загрузки
                kw["previous_interaction_id"] = prev[0]
            else:
                if _is_last(spec):
                    raise RuntimeError("не нашёл недавнего видео, сделанного Gemini (хранится около суток) — "
                                       "приложите видео файлом или сделайте новое")
                src = _find_file(_split_at(spec)[0])
                if src.suffix.lower() not in VID_EXT:
                    raise RuntimeError(f"«{src.name}» — не видео")
                try:
                    items.append({"type": "video", "uri": _upload_video(client, src).uri})
                except Exception as e:  # noqa: BLE001
                    raise RuntimeError(_explain(e))
        else:
            hints = []
            if o["ref"]:
                if o["start"] or o["last"]:
                    raise RuntimeError("образцы (ref) нельзя совмещать со стартовым/последним кадром")
                for r in o["ref"]:
                    items.append(_img_item(_image_from(r)))
                hints.append("The attached images are subject/style references (appearance of characters, objects, "
                             "setting), not the first frame.")
            else:
                if o["last"] and not o["start"]:
                    raise RuntimeError("последний кадр (last=) работает только вместе со стартовым кадром")
                if o["start"]:
                    items.append(_img_item(_image_from(o["start"])))
                if o["last"]:
                    items.append(_img_item(_image_from(o["last"])))
                    hints.append("The first image is the first frame of the video, the second image is the last frame.")
                elif o["start"]:
                    hints.append("The image is the first frame of the video.")
            text = (" ".join(hints) + " " + prompt).strip()
        items.append({"type": "text", "text": text})
        inp = items if len(items) > 1 else items[0]["text"]

        def _call(i):
            return client.interactions.create(model=cfg["video_model"], input=i, response_format=rf, **kw)
        try:
            r = _call(inp)
        except Exception as e:  # noqa: BLE001
            if "region" in str(e).lower() and mode and not kw and o[mode]:
                # своё видео в этом регионе не принимают — запасной вариант: продолжение с последнего кадра
                if mode == "edit":
                    raise RuntimeError("Google не принимает ваше видео для правки из этого региона (Германия/ЕС: "
                                       "загруженное видео там запрещено, Сингапур Google не пускает совсем). Нужен "
                                       "прокси в США или другой стране вне ЕС — «Подключить Gemini для правки видео.bat»")
                fr = _extract_frame(_find_file(_split_at(o[mode])[0]), "last")
                note = " (Google не принял само видео из этого региона — продолжил с его последнего кадра)"
                r = _call([_img_item(fr), {"type": "text", "text": "The image is the first frame of the video. " + text}])
            else:
                raise
        ov = getattr(r, "output_video", None)
        if ov is None:
            raise RuntimeError("Google не вернул видео (возможно, сработал фильтр безопасности — перефразируйте)")
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / time.strftime("видео_%Y-%m-%d_%H-%M-%S.mp4")
        _save_output(client, ov, path)
        try:
            _idx_add(path.name, r.id)
        except Exception:  # noqa: BLE001
            pass
        try:
            import gemini_usage
            gemini_usage.record(cfg["video_model"], video_sec=secs * RES_PRICE.get(res, 0.1) / 0.15, source="видео")
        except Exception:  # noqa: BLE001
            pass
        _deliver(path, ctx)
        msg = (f"Видео готово ({int(time.time() - t0)} с): {path.name}{note}. "
               "Можно поправить («измени в видео…») или продлить; на телефон — «пришли последнее видео».")
    except Exception as e:  # noqa: BLE001
        msg = f"Видео не получилось: {_explain(e)}"
    print(f"[gemini] {msg}")
    try:
        import remote_link
        remote_link.notify(msg, "Джарвис · видео")
    except Exception:  # noqa: BLE001
        pass
    try:
        ctx["core"].events.push({"type": "status", "text": msg})
    except Exception:  # noqa: BLE001
        pass
    return msg


def _usage(model, resp, images: int = 0):
    try:
        import gemini_usage
        gemini_usage.record_google(model, resp, images=images, source="умение gemini")
    except Exception:  # noqa: BLE001
        pass


def _money_ru(v: float) -> str:
    return f"{v:.2f}".replace(".", ",") + " $"


def _client(video_upload: bool = False):
    import google_net
    return google_net.client(video_upload=video_upload)


# слова самого пользователя, при которых генерация по его файлу уместна (а не монтаж)
USER_WANTS_GEN = re.compile(r"нейросет|gemini|джемини|гемини|omni|veo|сгенерир|генерац|дорису|перерису|оживи|"
                            r"продли|продолж|анимир|в стиле|по образцу|похож", re.I)
MEDIA_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp"}


def _to_agent_if_own_material(arg: str, ctx: dict) -> str | None:
    """Защита от подмены (16.12.2026): пользователь приложил СВОЁ видео/фото к просьбе сделать видео/картинку, а мозг
    заказывает генерацию. Генерация перерисует его материал в выдуманный «похожий» (проверено: и с файлом-стартом тоже),
    поэтому такая задача — монтаж агентом (просьба дословно + вложения). Исключение — пользователь сам просит
    нейросеть дорисовать, продолжить, оживить его файл (USER_WANTS_GEN)."""
    try:
        import agent
        req = agent.current_request()
    except Exception:  # noqa: BLE001
        return None
    mine = [Path(f) for f in (req.get("paths") or []) if Path(f).suffix.lower() in MEDIA_EXT]
    if not mine:
        return None
    if USER_WANTS_GEN.search(req.get("text") or ""):
        return None                       # пользователь сам просит нейросеть дорисовать/продолжить его файл
    ok, source = agent.allowed()
    if not ok:
        return None
    config = dict(ctx.get("config") or {})
    core = ctx.get("core")
    if core is not None:
        config["_conversations"] = core.conversations
    note = ("Джарвис хотел сгенерировать это нейросетью Gemini, но в результат должен войти настоящий материал "
            "пользователя из вложений. Сделай монтажом из его файлов. Черновик промпта Джарвиса: " + (arg or ""))
    try:
        agent.start(agent.full_task(note), ctx.get("brain"), config, source=source or "окно", queue=True)
    except Exception as e:  # noqa: BLE001
        return f"Генерацию не запускал: тут нужен монтаж из вашего файла, а агент не запустился: {e}."
    print("[gemini] своё видео/фото пользователя не передано в генерацию — задача ушла агенту")
    return ("Генерацию не запускаю: нейросеть нарисовала бы выдуманный кадр вместо вашего. Это монтаж из вашего "
            "файла, поручил агенту. Ход виден в окне, о результате сообщу.")


# 16.12.2026 (пункт 10): та же просьба о платной генерации повторно — не платим дважды. Пользователь переслал то же
# сообщение или мозг заказал ролик ещё раз, пока первый делается. Повтор — только если сам просит «заново/ещё вариант».
_RECENT: dict[str, dict] = {}
DUP_MIN = 20
REPEAT_OK = re.compile(r"заново|ещ[её] раз|повтор|ещ[её] (?:один |одну )?вариант|друг(?:ой|ую|ие|ое) вариант|снова|"
                       r"перезапус|запусти|переделай|не приш(?:ло|ёл|ел)", re.I)


def _norm(t: str) -> str:
    return " ".join(re.findall(r"\w+", (t or "").lower().replace("ё", "е")))[:400]


def _dup_keys(cmd: str, arg: str) -> tuple[list[str], str]:
    try:
        import agent
        req = agent.current_request()
    except Exception:  # noqa: BLE001
        req = {}
    text = req.get("text") or ""
    keys = [f"arg:{cmd}:{_norm(arg)}"]
    if _norm(text) and len(_norm(text)) > 25:
        keys.append(f"req:{cmd}:{_norm(text)}|{','.join(sorted(Path(p).name for p in req.get('paths') or []))}")
    return keys, text


def _duplicate(cmd: str, arg: str) -> tuple[str | None, list[str]]:
    keys, text = _dup_keys(cmd, arg)
    now = time.time()
    for k in list(_RECENT):
        if now - _RECENT[k]["t"] > DUP_MIN * 60:
            _RECENT.pop(k, None)
    if REPEAT_OK.search(text):
        return None, keys
    for k in keys:
        r = _RECENT.get(k)
        if r:
            when = time.strftime("%H:%M", time.localtime(r["t"]))
            what = "ролик" if cmd == "video" else "картинку"
            state = "он ещё делается" if r.get("running") else "он уже готов и отправлен" if cmd == "video" else "она уже готова"
            return (f"Эту же {what} я уже заказывал в {when}, {state}. Повторно не запускаю, чтобы не платить дважды. "
                    "Если нужен ещё один вариант, скажите «сделай ещё вариант».").replace("Эту же ролик", "Этот же ролик"), keys
    return None, keys


def _mark(keys: list[str], running: bool, failed: bool = False):
    """running=True — генерация пошла; потом running=False (готово) или failed=True (не вышло — повтор разрешён)."""
    for k in keys:
        if failed:
            _RECENT.pop(k, None)
        else:
            _RECENT[k] = {"t": _RECENT.get(k, {}).get("t", time.time()) if not running else time.time(), "running": running}


def run(arg: str, ctx: dict):
    parts = [x.strip() for x in (arg or "").split("|")]
    cmd = parts[0].lower() if parts else ""
    if cmd not in ("look", "draw", "edit", "video", "models", "check", "send", "topup", "set", "balance"):
        parts = ["look", arg or ""]
        cmd = "look"
    cfg = _cfg(ctx)
    if cmd in ("video", "draw"):
        moved = _to_agent_if_own_material(arg, ctx)
        if moved:
            return moved
    dup_keys: list[str] = []
    if cmd in ("video", "draw", "edit"):
        dup, dup_keys = _duplicate(cmd, arg)
        if dup:
            print(f"[gemini] повтор той же генерации — не запускаю: {arg[:120]}")
            return dup
    try:
        if cmd == "check":
            import google_net
            st = google_net.status()
            if not st["ok"]:
                return f"До Gemini не достучался: {st['why']}."
            return "Gemini на связи" + (f" через прокси {st['proxy']}." if st["proxy"] else " напрямую.")
        if cmd in ("topup", "set", "balance"):
            import gemini_usage
            if cmd != "balance":
                num = re.search(r"\d+(?:[.,]\d+)?", parts[1] if len(parts) > 1 else "")
                if not num:
                    return "Сколько долларов?" if cmd == "topup" else "Сколько осталось по AI Studio?"
                val = float(num.group().replace(",", "."))
                st = gemini_usage.topup(val) if cmd == "topup" else gemini_usage.set_balance(val)
            else:
                st = gemini_usage.summary()
            return (f"Gemini: осталось примерно {_money_ru(st['left'])} из {_money_ru(st['paid'])}, "
                    f"за этот месяц потрачено {_money_ru(st['month'])}. Это расчёт Джарвиса — точная цифра в AI Studio.")
        if cmd == "send":
            files = sorted((f for f in OUT.glob("*") if f.is_file() and not f.name.startswith("экран_")),
                           key=lambda f: f.stat().st_mtime, reverse=True) if OUT.exists() else []
            want = (parts[1] if len(parts) > 1 else "").lower()
            if "видео" in want or "video" in want:
                files = [f for f in files if f.suffix.lower() in VID_EXT]
            elif "картин" in want or "image" in want:
                files = [f for f in files if f.suffix.lower() in IMG_EXT]
            if not files:
                return "Созданных Gemini файлов пока нет."
            send = getattr(sys.modules.get("__main__"), "_send_file_to_phone", None)
            return send(str(files[0])) if send else f"Файл: {files[0]}"
        client = _client()
        if cmd == "models":
            names = [m.name.split("/")[-1] for m in client.models.list()]
            pick = [n for n in names if any(w in n for w in ("image", "veo", "flash", "pro", "omni"))]
            return "Модели Gemini по вашему ключу: " + ", ".join(sorted(pick)[:40])
        if cmd == "look":
            question = parts[1] if len(parts) > 1 and parts[1] else "Опиши подробно, что здесь."
            path = _find_file(parts[2] if len(parts) > 2 else "")
            media = _media_part(client, path)
            answer = _text(client, cfg, [media, question + "\nОтвечай по-русски."])
            return {"followup": f"Gemini посмотрел файл «{path.name}». Его ответ:\n{answer}"}
        if cmd == "draw":
            if len(parts) < 2 or not parts[1]:
                return "Что нарисовать?"
            _mark(dup_keys, True)
            try:
                out = _draw(client, cfg, parts[1], None, ctx)
            except Exception:
                _mark(dup_keys, False, failed=True)
                raise
            _mark(dup_keys, False)
            return out
        if cmd == "edit":
            if len(parts) < 2 or not parts[1]:
                return "Что изменить в картинке?"
            src = _find_file(parts[2] if len(parts) > 2 and parts[2] else "последняя")
            _mark(dup_keys, True)
            try:
                out = _draw(client, cfg, parts[1], src, ctx)
            except Exception:
                _mark(dup_keys, False, failed=True)
                raise
            _mark(dup_keys, False)
            return out
        if cmd == "video":
            o = _parse_video_opts(parts[2:])
            if len(parts) < 2 or not parts[1]:
                return "Что снять в видео?"
            # заранее проверим файлы, чтобы ошибка пришла сразу, а не через минуту
            for spec in [o["start"], o["last"], *o["ref"]]:
                if spec:
                    _find_file(_split_at(spec)[0])
            for k in ("edit", "extend"):
                if o[k] and not _is_last(o[k]) and not _prev_id(o[k]):
                    _find_file(_split_at(o[k])[0])
            _mark(dup_keys, True)

            def job(keys=list(dup_keys)):
                msg = ""
                try:
                    msg = _video_job(cfg, parts[1], o, ctx) or ""
                finally:
                    _mark(keys, False, failed=not str(msg).startswith("Видео готово"))
            threading.Thread(target=job, daemon=True).start()
            return "Начал делать видео — это займёт 1–3 минуты, пришлю, когда будет готово."
    except FileNotFoundError as e:
        return f"Gemini: {e}."
    except Exception as e:  # noqa: BLE001
        return f"Gemini: {_explain(e)}."
    return None
