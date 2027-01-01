"""Схемы работы нескольких агентов (16.12.2026, пользователь выбрал схемы 1–4).

Схемы (переключатель «Схема» в окне рядом с мозгом и агентом, data/agent_schemes.json):
  • single   — «Один»: как раньше, один агент (движок и модель — переключатель «Агент»);
  • review   — «С проверкой»: Исполнитель делает, Проверяющий смотрит на результат глазами заказчика и возвращает
               замечания; Исполнитель дорабатывает (до review_rounds кругов, по умолчанию 2);
  • plan     — «План + исполнение»: Планировщик (сильная модель) пишет план, Исполнитель (дешевле) делает по нему,
               в конце Планировщик принимает итог по плану (замечания — до 2 кругов доработки);
  • parts    — «По частям»: Бригадир делит задачу на независимые части, Работники делают их одновременно
               (до 3), Бригадир собирает итог;
  • variants — «Два варианта»: Вариант А и Вариант Б делают одно и то же независимо, пользователь выбирает лучший;
  • auto     — «Авто»: схему выбирает Джарвис по задаче и говорит, какую выбрал.
У каждой роли свой движок: claude_sub:opus, claude_sub:sonnet, chatgpt_sub, deepseek, gemini, claude:sonnet (API, платно).
На одну задачу можно сказать словами: «с проверкой», «сначала план», «по частям», «два варианта», «один агент»,
«проверяет DeepSeek», «исполняет ChatGPT», «план пишет Opus» — см. parse_override().
Все шаги — обычные задачи agent.start(inner=True); снаружи схема выглядит как одна задача агента (метка в JOBS).
"""
from __future__ import annotations

import safe_io
import json
import re
import threading
import time
from pathlib import Path

import agent

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "agent_schemes.json"

SCHEMES = {"auto": "Авто", "single": "Один", "review": "С проверкой", "plan": "План + исполнение",
           "parts": "По частям", "variants": "Два варианта"}
ROLES = {
    "review": [("doer", "Исполнитель"), ("checker", "Проверяющий")],
    "plan": [("planner", "Планировщик"), ("worker", "Исполнитель")],
    "parts": [("lead", "Бригадир"), ("workers", "Работники")],
    "variants": [("a", "Вариант А"), ("b", "Вариант Б")],
}
DEFAULT_ROLES = {
    "review": {"doer": "claude_sub:opus", "checker": "chatgpt_sub"},
    "plan": {"planner": "claude_sub:opus", "worker": "claude_sub:sonnet"},
    "parts": {"lead": "claude_sub:opus", "workers": "claude_sub:sonnet"},
    "variants": {"a": "claude_sub:opus", "b": "chatgpt_sub"},
}
ENGINE_CHOICES = {
    "claude_sub:opus": "Claude Opus · подписка", "claude_sub:sonnet": "Claude Sonnet · подписка",
    "chatgpt_sub": "ChatGPT · подписка", "deepseek": "DeepSeek", "gemini": "Gemini", "claude:sonnet": "Claude · API (платно)",
}
WORDS = {   # как роль называют голосом → движок
    "opus": "claude_sub:opus", "опус": "claude_sub:opus", "sonnet": "claude_sub:sonnet", "сонет": "claude_sub:sonnet",
    "claude": "claude_sub:opus", "клод": "claude_sub:opus", "chatgpt": "chatgpt_sub", "чатгпт": "chatgpt_sub",
    "чат gpt": "chatgpt_sub", "gpt": "chatgpt_sub", "codex": "chatgpt_sub", "кодекс": "chatgpt_sub",
    "deepseek": "deepseek", "дипсик": "deepseek", "gemini": "gemini", "джемини": "gemini", "гемини": "gemini",
}
STEP_MIN = {"planner": 10, "checker": 12, "lead": 10}     # короткие роли — меньше минут


# ------------------------------------------------------------------ настройки
def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    scheme = d.get("scheme") if d.get("scheme") in SCHEMES else "single"
    roles = {k: dict(v) for k, v in DEFAULT_ROLES.items()}
    for k, v in (d.get("roles") or {}).items():
        if k in roles and isinstance(v, dict):
            roles[k].update({r: e for r, e in v.items() if e in ENGINE_CHOICES and r in roles[k]})
    return {"scheme": scheme, "roles": roles, "review_rounds": int(d.get("review_rounds") or 2)}


def save(d: dict):
    FILE.parent.mkdir(exist_ok=True)
    safe_io.write_text(FILE, json.dumps({"scheme": d["scheme"], "roles": d["roles"], "review_rounds": d["review_rounds"]},
                               ensure_ascii=False, indent=1), encoding="utf-8")


def state() -> dict:
    d = load()
    return {**d, "schemes": SCHEMES, "role_names": {k: dict(v) for k, v in ROLES.items()}, "engines": ENGINE_CHOICES}


def set_scheme(name: str) -> bool:
    if name not in SCHEMES:
        return False
    d = load()
    d["scheme"] = name
    save(d)
    return True


def set_role(arg: str) -> bool:
    """«review.checker=deepseek»"""
    m = re.fullmatch(r"(\w+)\.(\w+)=([\w:]+)", (arg or "").strip())
    if not m or m.group(1) not in ROLES or m.group(3) not in ENGINE_CHOICES:
        return False
    if m.group(2) not in dict(ROLES[m.group(1)]):
        return False
    d = load()
    d["roles"][m.group(1)][m.group(2)] = m.group(3)
    save(d)
    return True


# ------------------------------------------------------------------ выбор схемы на одну задачу
SCHEME_WORDS = [
    ("single", r"одн(?:им|ого) агент|без проверки|просто сделай сам"),
    ("variants", r"дв[ау]х? вариант|на выбор|несколько вариантов|оба варианта"),
    ("parts", r"по частям|параллельн|раздели (?:на части|задачу)|бригад"),
    ("plan", r"сначала (?:составь )?план|план и (?:потом )?исполн|план \+ исполн|по плану"),
    ("review", r"с проверк|проверь (?:результат|потом)|пусть (?:кто-то )?провер|с проверяющ"),
]
ROLE_WORDS = [  # (схема, роль, регэксп перед названием движка)
    ("review", "checker", r"(?:проверя(?:ет|ющ\w*)|провер(?:ит|ка))"),
    ("review", "doer", r"(?:исполня(?:ет|ющ\w*)|дела(?:ет|ющ\w*)|исполнитель)"),
    ("plan", "planner", r"(?:план (?:пишет|составляет|делает)|планир\w*)"),
    ("plan", "worker", r"(?:исполня(?:ет|ющ\w*)|исполнитель|дела(?:ет)?)"),
    ("parts", "lead", r"(?:бригадир\w*)"),
    ("parts", "workers", r"(?:работник\w*|части делают)"),
    ("variants", "a", r"(?:вариант а|первый вариант)"),
    ("variants", "b", r"(?:вариант б|второй вариант)"),
]


def _engine_word(text: str) -> str | None:
    """Движок сразу после названия роли; 22.12: можно через 1–3 слова («работником тоже будет opus»)."""
    t = text.lower()
    for w, e in sorted(WORDS.items(), key=lambda x: -len(x[0])):
        if re.match(r"\s*[:—-]?\s*(?:[а-я]+\s+){0,3}?" + re.escape(w) + r"\b", t):
            return e
    return None


# ------------------------------------------------------------------ 22.12: «пусть работником будет opus» — сразу, не в очередь
_LIVE: list = []          # [(схема, roles)] — схемы, которые идут или ждут в очереди; их roles можно поменять на ходу
_AGENT_RE = re.compile(r"\bагент\w*")


def settings_request(text: str) -> dict | None:
    """Короткая реплика — указание, какая модель/агент в какой роли, а не новая задача.
    → {"roles": {схема: {роль: движок}}} или {"agent": движок} или None."""
    t = re.sub(r"\s+", " ", (text or "").lower().replace("ё", "е")).strip(" .!")
    if not t or len(t) > 110 or len(t.split()) > 14 or "?" in t or PRODUCT_RE.search(t):
        return None
    roles: dict = {}
    for sch, role, pat in ROLE_WORDS:
        for m in re.finditer(pat, t):
            e = _engine_word(t[m.end():m.end() + 30])
            if not e:                                   # «opus пусть будет работником»
                for w, ee in WORDS.items():
                    if re.search(r"\b" + re.escape(w) + r"\b", t[:m.start()]):
                        e = ee
                        break
            if e:
                roles.setdefault(sch, {})[role] = e
                break
    if roles:
        return {"roles": roles}
    m = _AGENT_RE.search(t)
    if m:
        e = _engine_word(t[m.end():m.end() + 30])
        if e:
            return {"agent": e}
    return None


def apply_settings(req: dict, config: dict, brain=None) -> str:
    """Применить сразу: в настройках, в идущей схеме (следующие шаги) и в схемах из очереди. → что сказать."""
    out = []
    if req.get("roles"):
        d = load()
        for sch, rr in req["roles"].items():
            for role, eng in rr.items():
                d["roles"][sch][role] = eng
                for name, live_roles in _LIVE:
                    if name == sch:
                        live_roles[role] = eng
                out.append(f"{dict(ROLES[sch])[role].lower()} в схеме «{SCHEMES[sch]}» — {_title(eng)}")
        save(d)
        running = [j for j in agent.JOBS.values() if j.get("status") == "running" and j.get("parent")]
        tail = (" Уже запущенные шаги доделают на прежней модели, все следующие — на новой (и в задачах из очереди)."
                if running else "")
        return "Готово, переключил: " + "; ".join(out) + "." + tail
    if req.get("agent"):
        eng, model = _split_engine(req["agent"])
        if not agent.set_settings(config, engine=eng, model=model, brain=brain):
            return f"Не смог переключить основного агента на {_title(req['agent'])}: он не подключён."
        return (f"Готово: основной агент теперь {_title(req['agent'])}. "
                + ("Текущая задача доделается на прежнем, следующие — на новом." if agent.busy() else ""))
    return ""


def parse_override(text: str) -> tuple[str | None, dict]:
    """Из просьбы пользователя: схема на эту задачу и роли («проверяет DeepSeek»)."""
    t = (text or "").lower().replace("ё", "е")
    scheme = None
    for name, pat in SCHEME_WORDS:
        if re.search(pat, t):
            scheme = name
            break
    roles: dict = {}
    for sch, role, pat in ROLE_WORDS:
        for m in re.finditer(pat, t):
            e = _engine_word(t[m.end():m.end() + 20])
            if e:
                roles.setdefault(sch, {})[role] = e
                if scheme is None:
                    scheme = sch
                break
    return scheme, roles


PRODUCT_RE = re.compile(r"видео|ролик|монтаж|картин|фото|презентац|документ|отч[её]т|таблиц|сайт|страниц|код|скрипт|"
                        r"программ|умени|письм|текст|пост|макет|дизайн|pdf|excel|word", re.I)
QUICK_RE = re.compile(r"^(?:посмотри|проверь|узнай|скажи|прочитай|открой|нажми|включи|выключи|перезапусти)", re.I)


def auto_pick(request: str, task: str) -> tuple[str, str]:
    """«Авто»: простое — один агент; готовый результат (файл, видео, текст) — с проверкой; длинное — план."""
    t = (request or task or "").strip()
    if QUICK_RE.search(t) or len(t) < 25:
        return "single", "задача короткая"
    if len(t) > 900 or re.search(r"\bэтап|\bшаг(?:и|ов)\b|сложн|больш(?:ая|ую) задач", t, re.I):
        return "plan", "задача длинная — сначала план"
    if PRODUCT_RE.search(t) and len(t) > 300:     # 19.12: проверяющий — только для больших задач, не для каждого PDF
        return "review", "большой готовый результат — пусть его проверят"
    return "single", "обычная задача"


# ------------------------------------------------------------------ запуск
def _split_engine(spec: str) -> tuple[str, str | None]:
    eng, _, model = spec.partition(":")
    return eng, (model or None)


def _title(spec: str) -> str:
    return ENGINE_CHOICES.get(spec, spec)


def launch(task: str, brain, config: dict, source: str = "окно", queue: bool = True) -> dict:
    """Запустить задачу по схеме. Возвращает {"status": "started"|"queued", "scheme", "scheme_title", "why", ...}."""
    req = agent.current_request().get("text", "")
    d = load()
    over, over_roles = parse_override(req)
    scheme, why = (over, "так вы сказали") if over else (d["scheme"], "выбрано в окне")
    if scheme == "auto":
        scheme, why = auto_pick(req, task)
        why = "Авто: " + why
    roles = dict(d["roles"].get(scheme, {}))
    roles.update(over_roles.get(scheme, {}))
    if scheme == "single":
        job = agent.start(task, brain, config, source=source, queue=queue)
        return {**job, "scheme": "single", "scheme_title": SCHEMES["single"], "why": why, "wait": job.get("why", "")}
    _LIVE.append((scheme, roles))                  # 22.12: роли можно поменять, пока схема идёт или ждёт
    import agent_threads
    tags = agent._tags(req or task, scheme=scheme)
    with agent._lock:
        wait = agent.blocked(tags, config)
        if wait and (not queue or len(agent.PENDING) >= agent.QUEUE_MAX):
            _LIVE.remove((scheme, roles))
            raise RuntimeError("агент сейчас занят: " + wait)
        tid = agent_threads.create(req or task, source)
        agent_threads.keep_task(tid, task)
        tags["thread"] = tid

        def run():                                 # задача видна как работающая сразу, место занято (23.12)
            marker = _marker(scheme, task, req, source, tid, tags)
            threading.Thread(target=_orchestrate, args=(scheme, roles, task, req, brain, config, source,
                                                        d["review_rounds"], marker), daemon=True, name=f"scheme-{scheme}").start()
        if wait:
            agent.PENDING.append({"task": task, "request": req, "t": time.time(), "runner": run, "brain": brain,
                                  "config": config, "kw": {"source": source}, "thread": tid, "tags": tags, "why": wait})
            return {"status": "queued", "position": len(agent.PENDING), "scheme": scheme, "thread": tid,
                    "scheme_title": SCHEMES[scheme], "why": why, "wait": wait, "roles": roles}
        run()
    return {"status": "started", "scheme": scheme, "scheme_title": SCHEMES[scheme], "why": why, "roles": roles,
            "thread": tid}


def describe_roles(scheme: str, roles: dict) -> str:
    return ", ".join(f"{dict(ROLES[scheme])[r].lower()} — {_title(e)}" for r, e in roles.items() if r in dict(ROLES[scheme]))


# ------------------------------------------------------------------ бригадир схемы
class _Stop(Exception):
    pass


def _marker(scheme, task, req, source, tid, tags) -> dict:
    """Запись о задаче-схеме в списке работающих."""
    import agent_threads
    marker = {"id": f"s{int(time.time() * 1000)}", "task": task, "request": req, "status": "running", "steps": [], "result": "",
              "source": source, "started": time.time(), "finished": 0.0, "proc": None, "ok": True, "stopped": False,
              "engine": "схема", "scheme": scheme, "_children": [], "_stop_event": threading.Event(), "notes": [],
              "workdir": "", "thread": tid, "_tags": tags, "_workdirs": []}
    with agent._lock:
        agent.JOBS[marker["id"]] = marker
        agent_threads.started(marker)
    return marker


def _orchestrate(scheme, roles, task, req, brain, config, source, rounds, marker):
    log: list[str] = []
    on_step = agent.HOOKS.get("on_step")

    def say(text):
        marker["steps"].append(text)
        if on_step:
            try:
                on_step("▸ " + text)
            except Exception:  # noqa: BLE001
                pass

    def step(role_title, spec, sub_task, workdir=None, minutes=None, wait=True, short=False):
        """short — этот шаг пишет отчёт для пользователя: нужна и краткая версия для чата."""
        if marker["stopped"]:
            raise _Stop()
        eng, model = _split_engine(spec)
        if short:
            import agent_quality
            sub_task += agent_quality.SHORT_ASK
        cfg = dict(config)
        if minutes:
            cfg["agent"] = {**(config.get("agent") or {}), "max_minutes": minutes}
        done = threading.Event()
        say(f"{role_title} ({_title(spec)}) начал")
        job = agent.start(sub_task, brain, cfg, on_done=lambda j: done.set(), source=source, engine=eng, model=model,
                          workdir=workdir, inner=True, parent=marker["id"], request=req)
        job["role_title"] = role_title                   # 20.12: панель «Работа агента» — кто какой этап схемы делает
        marker["_children"].append(job["id"])
        job["_done_event"], job["_for_user"] = done, short
        if wait:
            _wait(job)
        return job

    def _wait(job):
        job["_done_event"].wait()
        wd = job.get("workdir", "")                      # папка известна, когда шаг уже поработал
        if wd:
            marker["workdir"] = marker["workdir"] or wd
            if wd not in marker["_workdirs"]:
                marker["_workdirs"].append(wd)
        if marker["stopped"] or job.get("stopped"):
            raise _Stop()

    def result(job, role_title, spec):
        import agent_quality
        r, brief = agent_quality.split_short(str(job.get("result") or "").strip())
        job["result"] = r
        if job.get("_for_user"):
            marker["short"] = brief                      # в чат — от последнего, кто отчитывался (см. _agent_done)
        log.append(f"**{role_title}** ({_title(spec)}): {'готово' if job.get('ok', True) and job.get('status') != 'error' else 'не вышло'}")
        return r

    def approve(plan: str) -> str:
        """29.12: план — пользователю до начала работы. → добавка к задаче исполнителя (пусто — не спрашивали)."""
        import agent_quality
        if source == "расписание" or marker.get("quiet") or agent_quality.no_plan(req):
            return ""
        items = agent_quality.plan_items(plan.split("ПОДРОБНО", 1)[0])
        if not items:
            return ""
        how, said = agent.ask_plan(marker, items)
        if how == "cancel":
            marker["_cancelled"] = True
            raise _Stop()
        if marker["stopped"]:
            raise _Stop()
        return agent.plan_note(items, how, said)

    final, ok = "", True
    try:
        say(f"Схема «{SCHEMES[scheme]}»: {describe_roles(scheme, roles)}")
        if scheme == "review":
            final, ok = _review(roles, task, req, step, result, rounds, say)
        elif scheme == "plan":
            final, ok = _plan(roles, task, step, result, rounds, say, approve)
        elif scheme == "parts":
            final, ok = _parts(roles, task, step, result, _wait, say)
        elif scheme == "variants":
            final, ok = _variants(roles, task, step, result, _wait)
    except _Stop:
        final, ok = ("Не начинал: вы отменили задачу, когда увидели план." if marker.get("_cancelled")
                     else "Агент остановлен по вашей команде."), False
        marker["stopped"] = True
    except Exception as e:  # noqa: BLE001
        final, ok = f"Агент не справился: схема «{SCHEMES[scheme]}» прервалась ({e}).", False
    head = f"Схема «{SCHEMES[scheme]}». Кто что делал: " + "; ".join(x.replace("**", "") for x in log) + "."
    if not ok:
        marker["short"] = ""                             # сбой или остановка — слова шага уже неверны
    marker.update(result=head + "\n\n" + final, ok=ok, status="done" if ok else "error", finished=time.time())
    for x in list(_LIVE):
        if x[1] is roles:
            _LIVE.remove(x)
    agent._journal(marker)
    agent._screen_release(marker)
    agent._thread_done(marker)
    cb = agent.HOOKS.get("on_done")
    if cb:
        try:
            cb(marker)
        except Exception as e:  # noqa: BLE001
            print(f"[схема] {e}")
    threading.Thread(target=agent._start_next, daemon=True).start()


CHECK_TASK = """Ты — ПРОВЕРЯЮЩИЙ. Другой агент выполнил задачу пользователя. Посмотри на результат глазами заказчика.
Ничего не переделывай и не меняй файлы — только смотри, открывай, запускай для проверки.

=== ЗАДАЧА ПОЛЬЗОВАТЕЛЯ ===
{task}

=== ОТЧЁТ ИСПОЛНИТЕЛЯ ===
{report}

=== ГДЕ РЕЗУЛЬТАТ ===
Рабочая папка исполнителя: {workdir} (готовое — в подпапке result).

Проверь: сделано ли именно то, что просили; вошли ли материалы пользователя (его видео, фото, файлы), а не похожие;
открывается ли файл, нет ли брака (обрезано, пусто, не тот формат, нет звука, ошибки в тексте); правдив ли отчёт.
Ответ — строго в таком виде:
ВЕРДИКТ: ОК
или
ВЕРДИКТ: ЗАМЕЧАНИЯ
1. … (конкретно: что не так и как исправить)"""

FIX_TASK = """Проверяющий (или планировщик при приёмке) нашёл замечания к твоей работе. Доработай результат в той же рабочей папке ({workdir}).

=== ЗАДАЧА ПОЛЬЗОВАТЕЛЯ ===
{task}

=== ЗАМЕЧАНИЯ ПРОВЕРЯЮЩЕГО ===
{remarks}

Исправь всё по замечаниям (если с каким-то не согласен — объясни в отчёте почему) и дай новый итоговый отчёт целиком."""


def _review(roles, task, req, step, result, rounds, say):
    doer, checker = roles["doer"], roles["checker"]
    job = step("Исполнитель", doer, task, short=True)
    report = result(job, "Исполнитель", doer)
    wd = job.get("workdir", "")
    if not (job.get("ok", True) and job.get("status") != "error"):
        return report, False
    verdict = ""
    for n in range(1, max(1, rounds) + 1):
        cj = step("Проверяющий", checker, CHECK_TASK.format(task=task, report=report[:6000], workdir=wd),
                  minutes=STEP_MIN["checker"])
        verdict = result(cj, "Проверяющий", checker)
        if not (cj.get("ok", True) and cj.get("status") != "error"):
            return report + "\n\n(Проверка не состоялась: " + verdict[:300] + ")", True
        if re.search(r"ВЕРДИКТ:\s*ОК", verdict, re.I) or not re.search(r"ЗАМЕЧАНИ", verdict, re.I):
            return report + f"\n\n**Проверка ({_title(checker)}):** замечаний нет.", True
        if n >= rounds:
            break
        say(f"Проверяющий вернул замечания (круг {n}) — Исполнитель дорабатывает")
        job = step("Исполнитель", doer, FIX_TASK.format(task=task, remarks=verdict[:4000], workdir=wd), workdir=wd, short=True)
        report = result(job, "Исполнитель (доработка)", doer)
    rem = re.sub(r"^.*?ВЕРДИКТ:\s*ЗАМЕЧАНИЯ\s*", "", verdict, flags=re.S | re.I).strip()
    return report + f"\n\n**Проверка ({_title(checker)}):** остались замечания:\n{rem[:1500]}", True


PLAN_TASK = """Ты — ПЛАНИРОВЩИК. Ничего не делай и не меняй на компьютере: можно только посмотреть файлы и папки, чтобы
план был точным. Составь подробный пошаговый план выполнения задачи для другого агента-исполнителя:
какие файлы взять (точные пути), какие программы и команды, что проверить в конце, где сохранить результат.
Сначала раздел «КОРОТКО:» — 3–5 пунктов нумерованным списком для пользователя: что он получит на каждом шаге, простыми
словами, без команд и путей. Затем раздел «ПОДРОБНО:» — сам план для исполнителя, нумерованный список, без воды. Задача:

{task}"""

DO_PLAN_TASK = """{task}

=== ПЛАН (составил планировщик; следуй ему, отступай только если шаг явно не работает — и напиши об этом) ===
{plan}"""


ACCEPT_TASK = """Ты — ПЛАНИРОВЩИК и составил план, по которому другой агент выполнил задачу. Теперь ПРИМИ работу:
коротко проверь итог по критериям своего плана (открой результат, посмотри кадры/файлы/текст). Ничего не переделывай
и не меняй файлы — только смотри.

=== ЗАДАЧА ПОЛЬЗОВАТЕЛЯ ===
{task}

=== ТВОЙ ПЛАН ===
{plan}

=== ОТЧЁТ ИСПОЛНИТЕЛЯ ===
{report}

Рабочая папка исполнителя: {workdir} (готовое — в подпапке result).
Ответ — строго в таком виде:
ВЕРДИКТ: ОК
или
ВЕРДИКТ: ЗАМЕЧАНИЯ
1. … (конкретно: какой шаг плана не выполнен или сделан с браком и как исправить)"""


def _plan(roles, task, step, result, rounds=2, say=lambda *_: None, approve=lambda _plan: ""):
    planner, worker = roles["planner"], roles["worker"]
    pj = step("Планировщик", planner, PLAN_TASK.format(task=task), minutes=STEP_MIN["planner"])
    plan = result(pj, "Планировщик", planner)
    planned = (pj.get("ok", True) and pj.get("status") != "error") and len(plan) >= 40
    if not planned:
        plan = "(план не получился — действуй сам)"
    agreed = approve(plan) if planned else ""
    if agreed:
        task += agreed                                 # и исполнитель, и приёмка знают, что решил пользователь
    wj = step("Исполнитель", worker, DO_PLAN_TASK.format(task=task, plan=plan[:8000]), short=True)
    rep = result(wj, "Исполнитель", worker)
    ok = bool(wj.get("ok", True)) and wj.get("status") != "error"
    tail = "\n\n**План, по которому работал исполнитель:**\n" + plan[:3000]
    if not ok or not planned:
        return rep + tail, ok
    wd = wj.get("workdir", "")
    rounds = max(1, min(int(rounds or 2), 2))          # приёмка: не больше 2 кругов
    verdict = ""
    for n in range(1, rounds + 1):
        aj = step("Планировщик (приёмка)", planner,
                  ACCEPT_TASK.format(task=task, plan=plan[:5000], report=rep[:6000], workdir=wd),
                  minutes=STEP_MIN["checker"])
        verdict = result(aj, "Планировщик (приёмка)", planner)
        if not (aj.get("ok", True) and aj.get("status") != "error"):
            return rep + "\n\n(Приёмка не состоялась: " + verdict[:300] + ")" + tail, True
        if re.search(r"ВЕРДИКТ:\s*ОК", verdict, re.I) or not re.search(r"ЗАМЕЧАНИ", verdict, re.I):
            return rep + f"\n\n**Приёмка ({_title(planner)}):** принято, замечаний нет." + tail, True
        if n >= rounds:
            break
        say(f"Планировщик вернул замечания (круг {n}) — Исполнитель дорабатывает")
        wj = step("Исполнитель", worker, FIX_TASK.format(task=task, remarks=verdict[:4000], workdir=wd), workdir=wd, short=True)
        rep = result(wj, "Исполнитель (доработка)", worker)
    rem = re.sub(r"^.*?ВЕРДИКТ:\s*ЗАМЕЧАНИЯ\s*", "", verdict, flags=re.S | re.I).strip()
    return rep + f"\n\n**Приёмка ({_title(planner)}):** остались замечания:\n{rem[:1500]}" + tail, True


SPLIT_TASK = """Ты — БРИГАДИР. Ничего не делай на компьютере (только посмотри файлы, если нужно). Раздели задачу на 2–3
НЕЗАВИСИМЫЕ части, которые разные агенты могут делать одновременно, не мешая друг другу (не трогая одни и те же файлы).
Если делить нечего — одна часть. Ответ — только JSON без пояснений:
{{"parts": ["полная самостоятельная формулировка части 1 (что сделать, какие файлы взять, куда положить)", "..."],
  "assemble": "как потом собрать итог из частей"}}

Задача:
{task}"""

ASSEMBLE_TASK = """Ты — БРИГАДИР. Работники сделали части задачи. Собери из их результатов готовый итог для пользователя
и проверь его.

=== ЗАДАЧА ПОЛЬЗОВАТЕЛЯ ===
{task}

=== КАК СОБРАТЬ ===
{how}

=== ЧАСТИ ===
{parts}"""


def _parts(roles, task, step, result, wait, say):
    lj = step("Бригадир", roles["lead"], SPLIT_TASK.format(task=task), minutes=STEP_MIN["lead"])
    raw = result(lj, "Бригадир (разбивка)", roles["lead"])
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        plan = json.loads(m.group(0)) if m else {}
    except ValueError:
        plan = {}
    parts = [str(p) for p in (plan.get("parts") or []) if str(p).strip()][:3]
    if len(parts) < 2:
        say("Делить нечего — делает один Исполнитель")
        wj = step("Работник", roles["workers"], task, short=True)
        return result(wj, "Работник", roles["workers"]), bool(wj.get("ok", True)) and wj.get("status") != "error"
    jobs = [step(f"Работник {i}", roles["workers"], f"{p}\n\n(Это часть {i} из {len(parts)} общей задачи: {task[:1500]}. "
                 "Делай только свою часть.)", wait=False) for i, p in enumerate(parts, 1)]
    for j in jobs:
        wait(j)
    lines = []
    for i, j in enumerate(jobs, 1):
        r = result(j, f"Работник {i}", roles["workers"])
        lines.append(f"--- Часть {i}: {parts[i - 1][:300]}\nПапка: {j.get('workdir')}\nОтчёт: {r[:3000]}")
    aj = step("Бригадир", roles["lead"], ASSEMBLE_TASK.format(task=task, how=plan.get("assemble") or "сам реши",
                                                               parts="\n\n".join(lines)), short=True)
    return result(aj, "Бригадир (сборка)", roles["lead"]), bool(aj.get("ok", True)) and aj.get("status") != "error"


def _variants(roles, task, step, result, wait):
    note = "\n\n(Сделай свой вариант. Параллельно другой агент делает свой — работай только в своей рабочей папке.)"
    ja = step("Вариант А", roles["a"], task + note, wait=False)
    jb = step("Вариант Б", roles["b"], task + note, wait=False)
    wait(ja)
    wait(jb)
    ra, rb = result(ja, "Вариант А", roles["a"]), result(jb, "Вариант Б", roles["b"])
    ok = any(bool(j.get("ok", True)) and j.get("status") != "error" for j in (ja, jb))
    return (f"**Вариант А ({_title(roles['a'])})** — папка {ja.get('workdir')}\n{ra[:3500]}\n\n"
            f"**Вариант Б ({_title(roles['b'])})** — папка {jb.get('workdir')}\n{rb[:3500]}\n\n"
            "Скажите, какой вариант лучше, — или что взять из каждого."), ok
