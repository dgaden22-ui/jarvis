"""
Исправление того, что неверно услышало распознавание речи: «ю гил», «юджил» → «YouGile».

Источники исправлений:
  1) встроенные (ниже);
  2) config.json → "speech_fixes": {"Правильно": ["как слышится", ...]};
  3) выученные голосом (умение speech_fix) → data/speech_fixes.json.
"""
from __future__ import annotations

import safe_io
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LEARNED = ROOT / "data" / "speech_fixes.json"

# Регулярные выражения для слов, которые распознавание путает чаще всего
BUILTIN = [
    # YouGile: югил, юджил, юждил, ю гил, южил, ёгил, югел, юкил, you gil, в югиле…
    (r"(?<![\w])(?:ю|ё|you|u)[\s-]?(?:гай|г|ж|дж|жд|дз|к|gi|g|j)\s?(?:и|е|ы|ай|i|ai)?[\s-]?(?:л|l)(?:ь|е|а|у|ом|ем|я|e)?(?![\w])",
     "YouGile"),
    (r"(?<![\w])(?:югайл|юдгил|югилл|юджайл|ю\s?гайл)\w{0,2}(?![\w])", "YouGile"),
]


def _variant_regex(phrase: str) -> str:
    # «ю гил» должно ловить и «югил», и «ю-гил»; падежные окончания — до двух букв
    words = phrase.lower().replace("ё", "е").split()
    if words and len(words[-1]) > 3 and words[-1][-1] in "аяоеиыуюь":
        words[-1] = words[-1][:-1]          # «стома» → «стом», чтобы ловить «стому», «стоме»
    words = [re.escape(w) for w in words]
    return r"(?<![\w])" + r"[\s-]?".join(words) + r"\w{0,3}(?![\w])"


class SpeechFixer:
    def __init__(self, config: dict):
        self.config = config
        self.reload()

    def reload(self):
        rules = [(re.compile(rx, re.I), right) for rx, right in BUILTIN]
        for right, variants in self._all_user().items():
            for v in variants:
                if v.strip():
                    rules.append((re.compile(_variant_regex(v), re.I), right))
        self.rules = rules

    def _all_user(self) -> dict[str, list[str]]:
        merged: dict[str, list[str]] = {}
        for src in (self.config.get("speech_fixes", {}), self.learned()):
            for right, variants in src.items():
                merged.setdefault(right, []).extend(variants)
        return merged

    @staticmethod
    def learned() -> dict[str, list[str]]:
        try:
            return json.loads(LEARNED.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def learn(self, heard: str, right: str):
        data = self.learned()
        lst = data.setdefault(right.strip(), [])
        if heard.strip().lower() not in (x.lower() for x in lst):
            lst.append(heard.strip().lower())
        LEARNED.parent.mkdir(exist_ok=True)
        safe_io.write_text(LEARNED, json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        self.reload()

    def forget(self, word: str) -> int:
        data, n, w = self.learned(), 0, word.strip().lower()
        for right in list(data):
            if right.lower() == w:
                n += len(data.pop(right))
                continue
            before = len(data[right])
            data[right] = [v for v in data[right] if v.lower() != w]
            n += before - len(data[right])
            if not data[right]:
                data.pop(right)
        safe_io.write_text(LEARNED, json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        self.reload()
        return n

    def fix(self, text: str) -> str:
        out = text.replace("ё", "е").replace("Ё", "Е")
        for rx, right in self.rules:
            out = rx.sub(right, out)
        return out
