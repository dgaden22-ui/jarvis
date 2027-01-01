# Contributing

Thanks for your interest! Issues and pull requests are welcome in English or Russian.

- **New skill** — the easiest way to contribute: add one file to `desktop/plugins/` based on `_template.py`.
  Mark skills that change something on the computer with `POWER = True`.
- **Bugs** — open an issue with steps to reproduce and the last lines of `desktop/data/jarvis.log`
  (remove anything private first).
- **Never commit** `keys.env`, `config.json`, `data/`, Telegram `*.session` files, signing keys or personal data.
- Desktop: `cd desktop && python -m unittest discover -s tests -v` must pass. The tests start a copy of Jarvis
  with the example settings and no AI keys; your own settings are not touched.
- Android app: `cd app && flutter analyze && flutter test` must pass; GitHub Actions builds the APK.

---

Вклад приветствуется на русском и английском. Проще всего начать с нового умения в `desktop/plugins/`.
