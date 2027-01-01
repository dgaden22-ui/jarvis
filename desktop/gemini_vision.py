"""Глаза для текстовых ИИ: картинки и PDF из чата смотрит Gemini, а DeepSeek/YandexGPT получают его описание.

DeepSeek картинки не принимает — раньше приложенное фото молча терялось. Теперь brain.py перед запросом к DeepSeek
(и к резервным ИИ) отдаёт блоки картинок/PDF сюда. Gemini отвечает на вопрос пользователя по вложениям и описывает
их; если Gemini не подключён или недоступен — возвращается "" и работает старый путь (распознавание текста Яндексом).
"""
from __future__ import annotations

import base64
import time

MODELS = ("gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.1-flash-lite")
_CACHE: dict = {}


def available() -> bool:
    try:
        import backup_ai
        return bool(backup_ai.find_key("gemini"))
    except Exception:  # noqa: BLE001
        return False


def describe(blocks: list, question: str) -> str:
    """blocks — блоки Claude ({type: image|document, source: {media_type, data}}). '' — не получилось."""
    media = [b for b in blocks or [] if isinstance(b, dict) and b.get("type") in ("image", "document")
             and (b.get("source") or {}).get("data")]
    if not media or not available():
        return ""
    key = (len(media), sum(len(b["source"]["data"]) for b in media), question[:200])
    if key in _CACHE:
        return _CACHE[key]
    t0 = time.time()
    try:
        import google_net
        from google.genai import types
        client = google_net.client()
        parts = []
        for b in media:
            src = b["source"]
            parts.append(types.Part.from_bytes(data=base64.b64decode(src["data"]),
                                               mime_type=src.get("media_type") or "image/jpeg"))
        prompt = ("Пользователь приложил эти файлы и написал: «" + question.strip()[:1500] + "».\n"
                  "Опиши подробно, что на каждом файле (по порядку), перепиши важный текст дословно, "
                  "и ответь на вопрос пользователя, если он про эти файлы. По-русски.")
        err = None
        for model in MODELS:
            try:
                r = client.models.generate_content(model=model, contents=parts + [prompt])
                try:
                    import gemini_usage
                    gemini_usage.record_google(model, r, source="зрение")
                except Exception:  # noqa: BLE001
                    pass
                text = (r.text or "").strip()
                if text:
                    print(f"[gemini-зрение] {len(media)} влож. → {model}, {time.time() - t0:.1f} с")
                    out = ("\n\n[Вложения посмотрел Gemini (ты сам их не видишь). Его описание:]\n<<<\n"
                           + text[:20000] + "\n>>>\nОтвечай пользователю, опираясь на это описание.")
                    _CACHE[key] = out
                    return out
            except Exception as e:  # noqa: BLE001
                err = e
                t = str(e)
                if not any(k in t for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND")):
                    break
        print(f"[gemini-зрение] не получилось: {str(err)[:200]}")
    except Exception as e:  # noqa: BLE001
        print(f"[gemini-зрение] не получилось: {str(e)[:200]}")
    return ""
