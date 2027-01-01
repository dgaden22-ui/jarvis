"""Быстрые проверки без сети и без ключей."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fast_commands  # noqa: E402
import ru_normalize  # noqa: E402
import safe_io  # noqa: E402


class FastCommands(unittest.TestCase):
    def ask(self, text):
        self.calls = []
        return fast_commands.try_fast(text, lambda name, arg="", *a, **k: self.calls.append((name, arg)) or "готово", "сэр")

    def test_time(self):
        self.assertRegex(self.ask("который час") or "", r"\d{1,2}:\d{2}")
        self.assertEqual(self.calls, [])

    def test_unknown_goes_to_ai(self):
        self.assertIsNone(self.ask("расскажи подробно, как устроен двигатель"))
        self.assertEqual(self.calls, [])


class Speech(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(ru_normalize.cardinal(21), "двадцать один")
        self.assertEqual(ru_normalize.cardinal(2, "f"), "две")
        self.assertEqual(ru_normalize.plural(5, ("час", "часа", "часов")), "часов")


class SafeIo(unittest.TestCase):
    def test_json_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            safe_io.write_json(p, {"имя": "Джарвис"})
            safe_io.write_json(p, {"имя": "Джарвис", "n": 2})
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"имя": "Джарвис", "n": 2})
            self.assertEqual([f.name for f in Path(d).iterdir()], ["x.json"])


if __name__ == "__main__":
    unittest.main()
