# Jarvis — a voice assistant for your Windows PC and Android phone

[Русская версия](README_ru.md)

Jarvis is a personal voice assistant that lives on your own Windows computer and talks to you in English or Russian.
You say *"Jarvis, …"* — it answers out loud, runs commands on the PC, works in a browser, remembers your
preferences, and hands long multi-step jobs to an AI agent that works on the computer while you do something else.
A companion Android app lets you talk to the same assistant from your phone or car (Android Auto).

![Desktop window](docs/screenshots/desktop-window-en.png)

## What it can do

- **Voice and chat** — wake word "Jarvis" («Джарвис»), speech recognition in the browser window, free Microsoft voice
  (edge-tts) or Silero/ElevenLabs/Yandex voices.
- **Fast local commands** — time, volume, brightness, timers, music, windows, screenshots — answered instantly,
  without an AI call.
- **Pluggable brain** — DeepSeek API, Claude or ChatGPT subscription CLIs, Gemini; automatic fallback when
  the main model is unavailable.
- **80+ skills (plugins)** — weather, calendar (Google), mail, notes and reminders, web search, built-in browser,
  YouTube and music, TV (Android TV), smart home, Telegram (read-only summary), translation, flights,
  screen assistant ("show me where to click"), and more.
- **Agent mode** — multi-step tasks with a visible plan ("Agent work" panel), progress messages, questions to the
  user, a verification step before "done", and a team of helper models.
- **Phone app** (Flutter, Android) — chat and voice, wake word on the phone, notifications, calls and
  contacts, navigation and Android Auto, notes. Connects to the PC through a small self-hosted relay.
- **Jarvis Study** — a kid-friendly tutor app (English, reading, poems) that runs on a tablet in the home network.

## How it works

```
Phone app ──HTTPS──▶ relay on your server ◀──WebSocket── Jarvis on your Windows PC
                                                          ├─ server.py (FastAPI)  ── window in the browser
                                                          ├─ brain.py   (LLM router + prompts)
                                                          ├─ fast_commands.py (no-AI commands)
                                                          ├─ plugins/*.py  (skills)
                                                          └─ agent.py  (multi-step agent)
```

| Folder | What is inside |
|---|---|
| `desktop/` | The assistant itself: Python server, web window (`static/`), skills (`plugins/`) |
| `app/` | Android app (Flutter + Kotlin). Built by GitHub Actions into APK releases |
| `relay/` | Tiny relay server (Starlette + Caddy) that connects the phone to the PC |
| `study_app/` | "Jarvis Study" tablet app and its local server |

## Quick start (Windows)

1. Install [Python 3.12+](https://www.python.org/downloads/) (tick "Add to PATH").
2. Download this repository and open the `desktop` folder.
3. Run `start_en.bat` for English or `start.bat` for Russian. On first start it creates a virtual environment, installs dependencies and creates
   `config.json` and `keys.env` from the examples.
4. Put at least one AI key into `keys.env` (for example `DEEPSEEK_API_KEY`) **or** log in to the Claude / ChatGPT
   CLI on this computer. Without any key Jarvis still runs fast local commands.
5. The window opens at <http://127.0.0.1:8765>. Press the orb and say "Jarvis, what time is it?".

Already running in Russian? Set `"language": "en-US"` in `desktop/config.json` (see `config.example.en.json` for the
English voice, wake words and personality) and restart.

**What English covers:** the window, voice, answers, confirmations and common instant commands (time, volume, timers,
reminders, music, weather, opening apps and sites). Skills reply in Russian inside and the AI retells them in English;
setup `.bat` files, the phone app and Jarvis Study are still in Russian. Translations are welcome: the window's live in
`desktop/static/i18n_en.js`, the commands in `desktop/fast_commands_en.py`.

Phone app: install the APK from [Releases](../../releases), deploy the relay with `relay/install.sh your.domain`
on any small Linux server, and pair the phone from the window ("Phone" button).

## Writing your own skill

A skill is one Python file in `desktop/plugins/`. Copy `_template.py`:

```python
NAME = "joke"
DESCRIPTION = "tells a joke; argument — topic"
EXAMPLE = "[[joke: cats]]"

def run(arg: str, ctx: dict):
    return f"Here is a joke about {arg}..."
```

The model sees `NAME` and `DESCRIPTION` of every skill and calls it with a tag `[[joke: cats]]`.
Skills that change something on the computer declare `POWER = True`: they run only on a request from the
user's own window or phone, never from text that came from a web page or a message.

## Privacy and safety

- Everything runs on your computer; keys stay in `keys.env` (ignored by git).
- Actions that send messages, delete data or spend money ask for a spoken "yes" first (`confirm_gate.py`).
- Text from web pages, e-mails and documents is treated as data, never as instructions.

## Status

Active personal project, developed since autumn 2026: ~120 commits and 30 APK releases in the original
private repository. This public repository is a cleaned snapshot: integrations tied to the author's own
business (clinic management system, bank, CCTV) were removed, together with all personal data.

## License

[MIT](LICENSE)
