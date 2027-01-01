"""Резервный «мозг» Джарвиса — на случай, если Claude недоступен (блокировка, лимит, сбой).

Любой сервис с OpenAI-совместимым API: YandexGPT (работает из России, оплата российской картой), GigaChat-совместимые
прокси, DeepSeek, Gemini (из России — только через VPN/прокси), локальная модель Ollama (без интернета).
Настройки — config.json → "brain": {"backups": [{...}, {...}]} (несколько резервов, по очереди),
ключи — в keys.env у каждого свой: YANDEX_AI_KEY, DEEPSEEK_API_KEY, GEMINI_API_KEY.
Подключение: «Подключить резервный ИИ.bat».
"""
from __future__ import annotations

import os
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent

PRESETS = {
    "yandexgpt": {"title": "YandexGPT (Яндекс)", "base_url": "https://llm.api.cloud.yandex.net/v1",
                  "model": "gpt://{folder_id}/yandexgpt/latest", "auth": "Api-Key"},
    "deepseek": {"title": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash",
                 "auth": "Bearer"},
    "gemini": {"title": "Gemini (Google)", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "model": "gemini-3.5-flash", "auth": "Bearer"},   # 26.11.2026: актуальная Flash (2.5 — прошлое поколение)
    "ollama": {"title": "Локальная модель (Ollama)", "base_url": "http://localhost:11434/v1", "model": "qwen2.5:7b",
               "auth": ""},
    "custom": {"title": "Другой сервис", "base_url": "", "model": "", "auth": "Bearer"},
    # ChatGPT по подписке (Codex CLI, вход аккаунтом ChatGPT) — chatgpt_sub.py, 13.12.2026. Ключа нет, «готов» = вошли
    "chatgpt_sub": {"title": "ChatGPT (подписка)", "base_url": "codex", "model": "default", "auth": ""},
}


# У каждого сервиса свой ключ в keys.env, чтобы можно было подключить несколько резервов сразу.
# BACKUP_AI_KEY — старое общее имя: берётся, только если ключ подходит этому сервису.
KEY_ENV = {"yandexgpt": "YANDEX_AI_KEY", "deepseek": "DEEPSEEK_API_KEY", "gemini": "GEMINI_API_KEY",
           "ollama": "", "custom": "CUSTOM_AI_KEY", "chatgpt_sub": ""}
SHORT_TITLE = {"yandexgpt": "Яндекс", "deepseek": "DeepSeek", "gemini": "Gemini", "ollama": "Ollama",
               "custom": "Резерв", "chatgpt_sub": "ChatGPT"}


def entries(config: dict) -> list[dict]:
    """Резервные ИИ из config.json: brain → backups (список) или старое brain → backup (один)."""
    b = config.get("brain") or {}
    raw = b.get("backups")
    if not isinstance(raw, list):
        raw = [b["backup"]] if isinstance(b.get("backup"), dict) else []
    out, seen = [], set()
    for e in raw:
        if not isinstance(e, dict) or e.get("provider") not in PRESETS:
            continue
        eid = str(e.get("id") or e["provider"])
        if eid in seen:
            continue
        seen.add(eid)
        out.append(dict(e, id=eid))
    # кнопка «ChatGPT» есть всегда (серая, пока не вошли); в «Авто» — последним резервом
    if "chatgpt_sub" not in seen and not b.get("no_chatgpt_sub"):
        out.append({"provider": "chatgpt_sub", "id": "chatgpt_sub", "timeout": 180})
    return out


def _keys() -> dict:
    try:
        from dotenv import dotenv_values
        return {k: v for k, v in dotenv_values(ROOT / "keys.env").items() if v}
    except Exception:  # noqa: BLE001
        return {}


def _fits(provider: str, key: str) -> bool:
    if provider == "yandexgpt":
        return key.startswith("AQVN")
    if provider == "deepseek":
        return key.startswith("sk-")
    return True


def find_key(provider: str, key_env: str = "") -> str:
    keys = _keys()
    for name in [key_env, KEY_ENV.get(provider, ""), "BACKUP_AI_KEY"]:
        if not name:
            continue
        k = clean_key(keys.get(name) or os.getenv(name) or "")
        if k and (name != "BACKUP_AI_KEY" or _fits(provider, k)):
            return k
    return ""


def _build(b: dict, need_key: bool = True) -> dict | None:
    prov = b["provider"]
    p = PRESETS[prov]
    out = {"id": b.get("id") or prov, "provider": prov, "title": b.get("title") or p["title"],
           "short": b.get("short") or SHORT_TITLE.get(prov, p["title"]),
           "base_url": (b.get("base_url") or p["base_url"]).rstrip("/"),
           "model": (b.get("model") or p["model"]).replace("{folder_id}", str(b.get("folder_id", ""))),
           "auth": b.get("auth", p["auth"]), "proxy": b.get("proxy") or None,
           "timeout": float(b.get("timeout", 60))}
    out["key"] = find_key(prov, b.get("key_env", "")) if out["auth"] else ""
    out["ready"] = bool(out["base_url"] and out["model"] and (not out["auth"] or out["key"]))
    if prov == "chatgpt_sub":
        try:
            import chatgpt_sub
            out["ready"] = chatgpt_sub.ready()
        except Exception:  # noqa: BLE001
            out["ready"] = False
        out["timeout"] = float(b.get("timeout", 180))
    if need_key and not out["ready"]:
        return None
    return out


def all_settings(config: dict, only_ready: bool = True) -> list[dict]:
    """Все резервные ИИ по порядку; only_ready=False — и те, у которых ещё нет ключа (для кнопок в окне)."""
    out = []
    for e in entries(config):
        s = _build(e, need_key=only_ready)
        if s:
            out.append(s)
    return out


def settings(config: dict, which: str | None = None) -> dict | None:
    """Настройки резервного ИИ (which — его id, например deepseek; без него — первый подключённый) или None."""
    for s in all_settings(config):
        if not which or s["id"] == which:
            return s
    return None


def clean_key(key: str) -> str:
    """Убрать то, что случайно попадает при вставке: пробелы, переносы, Ctrl+V-символ, кавычки, «Api-Key »."""
    import re
    key = re.sub(r"[\s\x00-\x1f\x7f\"'«»]", "", key or "")
    for pre in ("Api-Key", "Bearer", "Authorization:"):
        if key.lower().startswith(pre.lower()):
            key = key[len(pre):]
    return key


def key_problem(key: str, provider: str) -> str:
    """Почему ключ не похож на настоящий (без показа самого ключа) или пустая строка."""
    if not key:
        return "ключ пустой — вставка не сработала (в этом окне вставляйте правой кнопкой мыши)"
    if any(ord(ch) > 127 for ch in key):
        return "в ключе есть русские буквы или посторонние символы — вставьте его ещё раз"
    if provider == "yandexgpt":
        if key.startswith("aje") and len(key) <= 25:
            return "похоже, вставлен идентификатор ключа, а нужен секретный ключ (начинается на AQVN)"
        if key.startswith("t1.") or key.startswith("y0_"):
            return "это не API-ключ, а другой вид токена — нужен API-ключ сервисного аккаунта (начинается на AQVN)"
        if not key.startswith("AQVN"):
            return f"секретный API-ключ Яндекса начинается на AQVN, а вставленный — нет (длина {len(key)})"
    return ""


YANDEX_NATIVE = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"


def _folder(s: dict) -> str:
    m = s["model"]
    return m.split("/")[2] if m.startswith("gpt://") and m.count("/") >= 3 else ""


def _chat_yandex(s: dict, system: str, messages: list[dict], max_tokens: int) -> str:
    """Родной API YandexGPT (самый надёжный путь; OpenAI-совместимый у Яндекса капризен к параметрам)."""
    msgs = [{"role": "system", "text": system}]
    for m in messages:
        t = m.get("content")
        if isinstance(t, list):
            t = "".join(p.get("text", "") for p in t if isinstance(p, dict))
        t = (t or "").strip()
        if t:
            msgs.append({"role": m.get("role", "user") if m.get("role") in ("user", "assistant") else "user", "text": t})
    body = {"modelUri": s["model"], "messages": msgs,
            "completionOptions": {"stream": False, "temperature": 0.4, "maxTokens": str(max(20, max_tokens))}}
    headers = {"Content-Type": "application/json", "Authorization": f"Api-Key {s['key']}"}
    if _folder(s):
        headers["x-folder-id"] = _folder(s)
    kw = {"proxy": s["proxy"]} if s.get("proxy") else {}
    with httpx.Client(timeout=httpx.Timeout(s["timeout"], connect=10), **kw) as c:
        r = c.post(YANDEX_NATIVE, json=body, headers=headers)
    if r.status_code >= 400:
        raise RuntimeError(f"{s['title']}: код {r.status_code}: {_explain(r)}")
    alts = ((r.json().get("result") or {}).get("alternatives") or [{}])
    text = ((alts[0].get("message") or {}).get("text") or "").strip()
    if not text:
        raise RuntimeError(f"{s['title']}: пустой ответ")
    return text


def _explain(r) -> str:
    rid = ""
    try:
        rid = r.headers.get("x-request-id") or r.headers.get("x-server-trace-id") or ""
    except Exception:  # noqa: BLE001
        pass
    return _explain_body(r) + (f" (номер запроса {rid})" if rid else "")


def _explain_body(r) -> str:
    try:
        d = r.json()
        msg = d.get("message") or (d.get("error") or {}).get("message") if isinstance(d.get("error"), dict) else d.get("error") or d.get("message")
        if msg:
            return str(msg)[:300]
    except Exception:  # noqa: BLE001
        pass
    return r.text[:300]


def chat(s: dict, system: str, messages: list[dict], max_tokens: int = 900, on_text=None, effort: str = "") -> str:
    """Запрос к резервному ИИ. Обрыв связи — ещё одна попытка по пути, который сейчас отвечает (net_route.py)."""
    if effort and s["provider"] == "gemini":       # разговор голосом: Gemini думает меньше и отвечает раньше (28.12.2026)
        s = {**s, "effort": effort}
    if s["provider"] in ("chatgpt_sub", "ollama") or s.get("proxy") or "localhost" in s["base_url"] or "127.0.0.1" in s["base_url"]:
        return _chat_once(s, system, messages, max_tokens, on_text)
    import net_route
    last: Exception | None = None
    for i in range(2):
        kw = {}
        if s["provider"] != "gemini":              # путь до Google выбирает google_net
            px = net_route.best(s["base_url"])
            if px is None:
                last = httpx.ConnectError(f"{s['title']}: сервер не отвечает ни напрямую, ни через VPN")
                continue
            kw = {"proxy": px or None}
        try:
            if i and on_text:
                on_text(None)
            return _chat_once({**s, **kw}, system, messages, max_tokens, on_text)
        except httpx.TransportError as e:
            last = e
            if s["provider"] == "gemini":
                import google_net
                google_net.failed()
            else:
                net_route.forget(s["base_url"])
            print(f"[резерв] {s['title']}: обрыв ({type(e).__name__}) — пробую другим путём")
    raise last


def _chat_once(s: dict, system: str, messages: list[dict], max_tokens: int = 900, on_text=None) -> str:
    """Один запрос к резервному ИИ. Исключение — если сервис не ответил.
    on_text — отдавать текст по мере написания (кто умеет); on_text(None) — начинаем сначала."""
    if s["provider"] == "chatgpt_sub":
        import chatgpt_sub
        return chatgpt_sub.chat([{"role": "system", "content": system}] + list(messages), max_tokens=max_tokens,
                                timeout=s.get("timeout", 180), effort="low")[0]
    if s["provider"] == "yandexgpt" and s["base_url"].startswith("https://llm.api.cloud.yandex.net"):
        try:
            return _chat_yandex(s, system, messages, max_tokens)
        except RuntimeError as e:
            if " 401" in str(e) or " 403" in str(e):
                raise
            first = e                          # родной не вышел — пробуем OpenAI-совместимый
        try:
            return _chat_openai(s, system, messages, max_tokens)
        except RuntimeError as e2:
            raise RuntimeError(f"{first}; совместимый режим: {e2}") from None
    if on_text:
        try:
            return _chat_openai_stream(s, system, messages, max_tokens, on_text)
        except Exception as e:  # noqa: BLE001
            print(f"[резерв] {s['title']}: по кускам не вышло ({str(e)[:120]}) — обычный запрос")
            on_text(None)
    return _chat_openai(s, system, messages, max_tokens)


GEMINI_FALLBACK = ["gemini-3.5-flash", "gemini-3.1-flash-lite"]


def _openai_request(s: dict, system: str, messages: list[dict], max_tokens: int) -> tuple[dict, dict, dict]:
    headers = {"Content-Type": "application/json"}
    if s["provider"] == "yandexgpt" and _folder(s):
        headers["OpenAI-Project"] = _folder(s)
    if s["auth"]:
        headers["Authorization"] = f"{s['auth']} {s['key']}"
    body = {"model": s["model"], "max_tokens": max_tokens, "temperature": 0.4,
            "messages": [{"role": "system", "content": system}] + messages}
    if s.get("effort"):
        body["reasoning_effort"] = s["effort"]
    px = s.get("proxy")
    if s["provider"] == "gemini" and (not px or px == "auto"):
        import google_net                      # Gemini из России — только через прокси VPN
        px = google_net.proxy()
    return headers, body, ({"proxy": px} if px and px != "auto" else {})


def _chat_openai_stream(s: dict, system: str, messages: list[dict], max_tokens: int, on_text) -> str:
    """То же, что _chat_openai, но ответ приходит кусками (для приложения на телефоне)."""
    import json
    headers, body, kw = _openai_request(s, system, messages, max_tokens)
    body.update(stream=True, stream_options={"include_usage": True})
    out, usage, done = [], None, False
    with httpx.Client(timeout=httpx.Timeout(s["timeout"], connect=10), **kw) as c, \
            c.stream("POST", s["base_url"] + "/chat/completions", json=body, headers=headers) as r:
        if r.status_code >= 400:
            raise RuntimeError(f"код {r.status_code}")
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            line = line[5:].strip()
            if line == "[DONE]":
                done = True
                break
            d = json.loads(line)
            usage = d.get("usage") or usage
            ch = (d.get("choices") or [{}])[0]
            done = done or bool(ch.get("finish_reason"))
            t = (ch.get("delta") or {}).get("content")
            if isinstance(t, str) and t:
                out.append(t)
                on_text(t)
    text = "".join(out).strip()
    if not text or not done:                       # связь оборвалась на полуслове — спросим обычным запросом
        raise RuntimeError("ответ не дошёл до конца")
    if s["provider"] == "gemini":
        try:
            import gemini_usage
            gemini_usage.record_openai(body["model"], usage, "резервный ИИ")
        except Exception:  # noqa: BLE001
            pass
    return text


def _chat_openai(s: dict, system: str, messages: list[dict], max_tokens: int) -> str:
    headers, body, kw = _openai_request(s, system, messages, max_tokens)
    # Gemini при перегрузке (503) или лимите модели (429) — пробуем запасные модели по очереди
    models = [s["model"]] + ([m for m in GEMINI_FALLBACK if m != s["model"]] if s["provider"] == "gemini" else [])
    with httpx.Client(timeout=httpx.Timeout(s["timeout"], connect=10), **kw) as c:
        for i, model in enumerate(models):
            body["model"] = model
            r = c.post(s["base_url"] + "/chat/completions", json=body, headers=headers)
            if r.status_code == 400 and body.pop("reasoning_effort", None):   # модель не знает этой настройки
                r = c.post(s["base_url"] + "/chat/completions", json=body, headers=headers)
            if r.status_code not in (429, 503) or i == len(models) - 1:
                break
            print(f"[резерв] {s['title']}: {model} занята (код {r.status_code}) — пробую {models[i + 1]}")
    if r.status_code >= 400:
        raise RuntimeError(f"{s['title']}: код {r.status_code}: {_explain(r)}")
    d = r.json()
    if s["provider"] == "gemini":
        try:
            import gemini_usage                    # учёт расхода (у Google нет API остатка)
            gemini_usage.record_openai(body["model"], d.get("usage"), "резервный ИИ")
        except Exception:  # noqa: BLE001
            pass
    text = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if isinstance(text, list):             # некоторые сервисы отдают части
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    if not text.strip():
        raise RuntimeError(f"{s['title']}: пустой ответ")
    return text.strip()
