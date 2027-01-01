"""Чистый запуск, как у нового человека: примеры настроек, без единого ключа ИИ.

Запуск: cd desktop && python -m unittest discover -s tests -v
Сервер работает на копии папки, ваши config.json, keys.env и data не трогаются.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # свой компьютер — мимо прокси


class Home:
    """Копия папки со свежими настройками и запущенным сервером."""
    EXAMPLE = "config.example.json"

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
        home = cls.tmp / "desktop"
        shutil.copytree(ROOT, home, ignore=shutil.ignore_patterns(
            ".venv", "__pycache__", "data", "tests", "config.json*", "keys.env", "keys.env.bak*"))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls.port = s.getsockname()[1]
        cfg = json.loads((home / cls.EXAMPLE).read_text(encoding="utf-8"))
        cfg.update(port=cls.port, open_browser=False, timezone="Europe/Moscow")
        (home / "config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        shutil.copy(home / "keys.env.example", home / "keys.env")
        cls.log = cls.tmp / "server.log"
        cls.out = cls.log.open("w", encoding="utf-8")
        cls.proc = subprocess.Popen([sys.executable, "server.py", "--no-browser"], cwd=home, stdout=cls.out,
                                    stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        end = time.time() + 90
        while time.time() < end and cls.proc.poll() is None:
            try:
                OPENER.open(f"http://127.0.0.1:{cls.port}/", timeout=5).close()
                return
            except OSError:
                time.sleep(0.5)
        text = cls.text()
        cls.tearDownClass()
        raise AssertionError("сервер не поднялся:\n" + text[-4000:])

    @classmethod
    def text(cls):
        return cls.log.read_text(encoding="utf-8", errors="replace")

    @classmethod
    def tearDownClass(cls):
        cls.proc.kill()
        cls.proc.wait(20)
        cls.out.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)


class CleanStart(Home, unittest.TestCase):
    def test_window_opens(self):
        with OPENER.open(f"http://127.0.0.1:{self.port}/", timeout=10) as r:
            self.assertEqual(r.status, 200)
            self.assertIn("<html", r.read().decode("utf-8").lower())

    def test_answers_without_ai_key(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/chat", method="POST",
                                     data=json.dumps({"text": "который час", "typed": True, "mute": True}).encode(),
                                     headers={"Content-Type": "application/json"})
        with OPENER.open(req, timeout=30) as r:
            self.assertRegex(json.load(r)["reply"], r"\d{1,2}:\d{2}")

    @unittest.skipUnless(sys.platform == "win32", "часть умений работает только в Windows")
    def test_every_plugin_loads(self):
        bad = [line for line in self.text().splitlines() if line.startswith("[плагины] Ошибка")]
        self.assertEqual(bad, [], self.text()[-4000:])


if __name__ == "__main__":
    unittest.main()
