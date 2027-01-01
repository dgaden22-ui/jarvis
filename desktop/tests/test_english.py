"""English mode: a clean start with config.example.en.json, commands, confirmations, the window.

Run: cd desktop && python -m unittest discover -s tests -v
"""
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import confirm_gate  # noqa: E402
import fast_commands_en as en  # noqa: E402
import lang  # noqa: E402
from test_boot import OPENER, Home  # noqa: E402

import urllib.request  # noqa: E402


class EnglishStart(Home, unittest.TestCase):
    EXAMPLE = "config.example.en.json"

    def ask(self, text):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/chat", method="POST",
                                     data=json.dumps({"text": text, "typed": True, "mute": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        with OPENER.open(req, timeout=60) as r:
            return json.load(r)["reply"]

    def test_window_is_english(self):
        with OPENER.open(f"http://127.0.0.1:{self.port}/", timeout=10) as r:
            html = r.read().decode("utf-8")
        self.assertIn('<html lang="en">', html)
        self.assertLess(html.index("i18n_en.js"), html.index("<body"))

    def test_answers(self):
        self.assertRegex(self.ask("Jarvis, what time is it?"), r"^It's \d{1,2}:\d{2} [AP]M, sir\.$")
        self.assertRegex(self.ask("set a timer for five minutes"), r"^Timer set for 5 minutes\.$")
        self.assertIn("keys.env", self.ask("tell me about Saturn"))       # no key yet: says what to do


class Commands(unittest.TestCase):
    def run_fast(self, text, answer=None):
        calls = []
        reply = en.try_fast(text, lambda n, a="": calls.append((n, a)) or answer)
        return reply, calls

    def test_actions(self):
        for text, call in {
            "volume 30": ("volume", "30"), "Set the volume to fifty percent.": ("volume", "50"), "louder": ("volume", "up"),
            "pause the music": ("media", "pause"), "next track": ("media", "next"),
            "remind me in 10 minutes to call Mum": ("remind", "+600 | call mum"),
            "remind me to stretch in half an hour": ("remind", "+1800 | stretch"),
            "set a 2 hour timer": ("remind", "+7200 | your 2-hour timer is up"),
            "open youtube": ("open_site", "youtube.com"), "open example.com": ("open_site", "example.com"),
            "open notepad": ("open_app", "notepad"), "take a screenshot please": ("screenshot", ""),
            "what's the weather in New York tomorrow": ("weather", "New York | завтра"),
            "hey Jarvis, could you lock my computer?": ("lock_pc", ""),
        }.items():
            with self.subTest(text):
                reply, calls = self.run_fast(text)
                self.assertEqual(calls, [call])
                self.assertFalse(lang.russian(reply), reply)

    def test_left_to_the_brain(self):
        for text in ("open the report about sales", "what is the time complexity of quicksort", "volume of a sphere",
                     "set the volume to 300", "start writing a poem and then send it", "stop"):
            with self.subTest(text):
                self.assertEqual(self.run_fast(text), (None, []))

    def test_russian_result_goes_to_the_brain(self):
        self.assertIsNone(self.run_fast("open foobar", "Не нашёл такую программу.")[0])


class Confirm(unittest.TestCase):
    ACTIONS = [("calendar", "add | 2027-03-01 15:00 | Dentist"), ("calendar", "move | Dentist | 2027-03-02 10:00"),
               ("yougile", "add | Report | 2027-03-02"), ("personal", "del | Milk"), ("forget", "all"), ("forget", "tea"),
               ("reminders", "cancel all"), ("reminders", "cancel 2"), ("expenses", "undo"), ("routines", "delete | Morning"),
               ("scene", "remove | movie"), ("calendar", "today"), ("volume", "30"), ("reminders", "list")]

    def test_same_actions_are_confirmed(self):
        for name, arg in self.ACTIONS:
            with self.subTest(f"{name}: {arg}"):
                with mock.patch.object(lang, "EN", False):
                    ru = confirm_gate.question(name, arg)
                with mock.patch.object(lang, "EN", True):
                    eng = confirm_gate.question(name, arg)
                self.assertEqual(bool(ru), bool(eng))
                self.assertFalse(lang.russian(eng), eng)

    def test_yes_and_no(self):
        for text, want in {"yes": "yes", "Yes, please.": "yes", "go ahead": "yes", "no": "no", "No, thanks": "no", "cancel": "no",
                           "Don't": "no", "yes but at five": "other", "what?": "other", "да": "yes", "не надо": "no"}.items():
            self.assertEqual(confirm_gate.answer(text), want, text)


class Phrases(unittest.TestCase):
    def test_server_phrases(self):
        with mock.patch.object(lang, "EN", True):
            for ru, eng in {"Готово, sir.": "Done, sir.", "Хорошо, sir, не делаю.": "Very well, sir, I won't.",
                            "Ответ на экране, sir.": "The answer is on the screen, sir."}.items():
                self.assertEqual(lang.tr(ru), eng)
            self.assertTrue(lang.for_brain("Записал в календарь: Dentist."))
            self.assertFalse(lang.for_brain("Готово."))
            self.assertEqual((lang.voice("Hello", "ru"), lang.voice("Привет", "ru"), lang.voice("Hallo", "de")), ("en", "ru", "de"))
        with mock.patch.object(lang, "EN", False):
            self.assertEqual((lang.tr("Готово."), lang.voice("OK", "ru")), ("Готово.", "ru"))


class Window(unittest.TestCase):
    def test_translations_exist_in_the_window(self):
        """A key that no page contains any more is a dead translation."""
        js = (ROOT / "static" / "i18n_en.js").read_text(encoding="utf-8")
        keys = re.findall(r'"((?:[^"\\]|\\.)*[А-Яа-яЁё](?:[^"\\]|\\.)*)":', js)
        self.assertGreater(len(keys), 300)
        self.assertEqual(sorted({k for k in keys if keys.count(k) > 1}), [])


if __name__ == "__main__":
    unittest.main()
