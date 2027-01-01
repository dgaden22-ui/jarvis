"""Один вопрос к ИИ для служебных умений (диктовка, скиллы): DeepSeek по умолчанию, по выбору — Claude.

ask(system, user, engine) → текст. engine: deepseek | claude_sub (Claude по подписке) | claude (Claude по API).
Выбор хранится в data/features.json (окно и голос меняют его через set_engine).
"""
from __future__ import annotations

import safe_io
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "features.json"
ENGINES = {"deepseek": "DeepSeek", "claude_sub": "Claude · подписка", "claude": "Claude · API",
           "chatgpt_sub": "ChatGPT · подписка"}
BRAIN = {"obj": None}          # server.py кладёт сюда BRAIN при запуске


def settings() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"engine": d.get("engine") if d.get("engine") in ENGINES else "deepseek", **{k: v for k, v in d.items() if k != "engine"}}


def set_engine(engine: str) -> bool:
    if engine not in ENGINES:
        return False
    d = settings()
    d["engine"] = engine
    FILE.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_text(FILE, json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return True


def ask(system: str, user: str, engine: str | None = None, brain=None, max_tokens: int = 3000,
        json_mode: bool = False) -> str:
    engine = engine or settings()["engine"]
    brain = brain or BRAIN["obj"]
    if engine == "deepseek":
        import agent_deepseek
        cl = agent_deepseek.client(brain)
        if not cl:
            raise RuntimeError("нет ключа DeepSeek (DEEPSEEK_API_KEY в keys.env)")
        model = agent_deepseek.model_name({"_brain_cfg": getattr(brain, "b", None) or {}})
        kw = {"response_format": {"type": "json_object"}} if json_mode else {}
        r = cl.chat.completions.create(model=model, max_tokens=max_tokens, temperature=0.2,
                                       messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                                       **kw)
        return (r.choices[0].message.content or "").strip()
    if engine == "chatgpt_sub":                       # ChatGPT по подписке (Codex CLI) — chatgpt_sub.py
        import chatgpt_sub
        return chatgpt_sub.ask(system, user, json_mode=json_mode, timeout=240, max_tokens=max_tokens)
    import agent
    claude = getattr(brain, "claude_path", None)
    if not claude:
        raise RuntimeError("Claude Code не найден на компьютере")
    if engine == "claude_sub" and not agent.sub_ready():
        raise RuntimeError("Claude по подписке не подключён («Подключить Claude по подписке.bat»)")
    cmd = [claude, "-p", "--model", "sonnet", "--output-format", "text", "--no-session-persistence",
           "--strict-mcp-config", "--tools", ""]
    prompt = system + "\n\n" + user + ("\n\nОтветь ТОЛЬКО JSON-объектом, без пояснений." if json_mode else "")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=240, env=agent.engine_env(engine, brain), creationflags=flags, cwd=str(ROOT / "data"))
    out = (p.stdout or "").strip()
    if p.returncode != 0 and not out:
        raise RuntimeError(f"Claude не ответил: {(p.stderr or '')[-200:]}")
    return out


def ask_json(system: str, user: str, engine: str | None = None, brain=None) -> dict:
    txt = ask(system, user, engine, brain, json_mode=True)
    s, e = txt.find("{"), txt.rfind("}")
    if s < 0 or e < s:
        raise ValueError("ИИ ответил не в том виде")
    return json.loads(txt[s:e + 1])
