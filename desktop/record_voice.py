"""Запись голоса для Джарвиса: слово «Джарвис» с разными интонациями, похожие слова и минута обычной речи.

Запуск: «Запустить_запись_голоса_Джарвис.bat». Нажимать ничего не нужно: после сигнала говорите, запись остановится сама.
Прервали (закрыли окно) — запустите снова, продолжит с того же места. Начать заново: record_voice.py --again
Файлы: data/voice_samples/v2/*.wav (16 кГц, моно) и список list.json. Запись остаётся на этом компьютере.
"""
from __future__ import annotations

import json
import sys
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

OUT = Path(__file__).resolve().parent / "data" / "voice_samples" / "v2"
RATE = 16000
BLOCK = 480                                     # 30 мс
WORD = "Джарвис"

# (вид, что сказать, как сказать)
NAME = [(WORD, how) for how in (
    "обычным голосом", "ещё раз обычным голосом", "спокойно, не торопясь", "быстро, на ходу", "громко", "ещё громче, как через комнату",
    "тихо, вполголоса", "почти шёпотом", "вопросительно: «Джарвис?»", "радостно", "устало, как поздно вечером", "строго, с нажимом",
    "растягивая: «Джааарвис»", "коротко и резко", "повернув голову в сторону от микрофона", "откинувшись в кресле")]
FAR = [(WORD, how) for how in (
    "обычным голосом, отойдя на два-три шага", "громче, с того же места", "вопросительно, с того же места",
    "быстро, с того же места", "отвернувшись, с того же места", "тихо, с того же места")]
NOISE = [(WORD, how) for how in ("обычным голосом", "быстро", "тихо", "громко", "вопросительно", "спокойно")]
PHRASES = ["Джарвис, какая сегодня погода", "Джарвис, включи музыку", "Джарвис, что у меня завтра", "Джарвис, сделай потише",
           "Джарвис, поставь таймер на десять минут", "Джарвис, сколько времени", "Эй, Джарвис, ты меня слышишь",
           "Слушай, Джарвис, напомни мне позвонить"]
OTHER = ["сервис", "джинсы", "Дарвин", "дервиш", "жарко", "Чарльз", "завис", "Дженнифер", "жалюзи", "Джереми", "парус", "дождись"]
READ = [
    "Сегодня я расскажу, как проходит мой обычный день. Утром я пью кофе, смотрю расписание и еду на работу.",
    "Днём много звонков, встреч и разных мелких дел, поэтому важно ничего не забыть и всё записать вовремя.",
    "Вечером мы с детьми ужинаем, обсуждаем школу и тренировки, а потом каждый занимается своим делом.",
    "Если на улице хорошая погода, мы идём гулять в парк, а если дождь, остаёмся дома и смотрим фильм.",
    "В выходные хочется выспаться, съездить за город и хотя бы ненадолго забыть про телефон и компьютер.",
    "Больше всего мне нравится, когда техника сама понимает, что нужно, и не заставляет повторять дважды.",
]


def steps() -> list[dict]:
    out = []

    def part(kind, title, items):
        for i, (say, how) in enumerate(items, 1):
            out.append({"file": f"{kind}_{i:02d}.wav", "kind": kind, "say": say, "how": how, "title": title})
    part("name", "Слово «Джарвис» с разными интонациями", NAME)
    part("far", "Теперь отойдите от микрофона на два-три шага", FAR)
    part("noise", "Вернитесь на место и включите музыку или телевизор, негромко", NOISE)
    part("phrase", "Выключите музыку. Целые фразы, обычным голосом", [(p, "") for p in PHRASES])
    part("other", "Похожие слова: чтобы Джарвис на них НЕ откликался", [(p, "") for p in OTHER])
    part("speech", "Прочитайте предложения вслух, как обычно говорите", [(p, "") for p in READ])
    return out


def level(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean((x.astype(np.float32) / 32768.0) ** 2)) + 1e-9)


def beep():
    t = np.arange(int(0.12 * RATE)) / RATE
    sd.play((0.2 * np.sin(2 * np.pi * 880 * t) * np.hanning(len(t))).astype(np.float32), RATE)
    sd.wait()
    time.sleep(0.15)                            # чтобы сигнал не попал в запись


def room(seconds: float = 2.0) -> float:
    """Громкость тишины в комнате (или музыки) — от неё считаем, где начинается речь."""
    x = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="int16")
    sd.wait()
    x = x[int(0.3 * RATE):, 0]
    return float(np.median([level(x[i:i + BLOCK]) for i in range(0, len(x) - BLOCK, BLOCK)]))


def listen(floor: float, limit: float, wait: float = 7.0, tail: float = 0.8):
    """Дождаться речи и записать её до паузы. Возвращает (звук, ошибка)."""
    gate = max(floor * 2.2, 0.0035)
    before, got, started, quiet = [], [], False, 0.0
    voiced = 0
    end = time.time() + wait
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=BLOCK) as mic:
        while True:
            block, _ = mic.read(BLOCK)
            block = block[:, 0].copy()
            loud = level(block) > gate
            if not started:
                before = (before + [block])[-17:]               # полсекунды до начала слова
                voiced = voiced + 1 if loud else 0
                if voiced >= 3:
                    started, got = True, list(before)
                elif time.time() > end:
                    return None, "Не услышал вас. Скажите чуть громче."
                continue
            got.append(block)
            voiced += loud
            quiet = 0.0 if loud else quiet + BLOCK / RATE
            if quiet >= tail or len(got) * BLOCK / RATE >= limit:
                break
    x = np.concatenate(got)
    if voiced * BLOCK / RATE < 0.2:
        return None, "Слишком коротко, похоже на стук. Ещё раз."
    if np.mean(np.abs(x.astype(np.int32)) > 32000) > 0.002:
        return None, "Слишком громко, звук искажается. Чуть дальше от микрофона."
    return x, ""


def save(path: Path, x: np.ndarray):
    tmp = path.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(x.tobytes())
    tmp.replace(path)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    again = "--again" in sys.argv
    todo_all = steps()
    todo = [s for s in todo_all if again or not (OUT / s["file"]).exists()]
    print("\n  ЗАПИСЬ ГОЛОСА ДЛЯ ДЖАРВИСА\n")
    print("  Займёт около 5 минут. После сигнала говорите, запись остановится сама.")
    print("  Сначала выключите микрофон в окне Джарвиса, чтобы он не отвечал.")
    if not todo:
        print("\n  Всё уже записано, спасибо! Можно закрыть окно.")
        return 0
    if len(todo) < len(todo_all):
        print(f"\n  Продолжаем: готово {len(todo_all) - len(todo)} из {len(todo_all)}.")
    try:
        print(f"\n  Микрофон: {sd.query_devices(kind='input')['name']}")
    except Exception:  # noqa: BLE001
        print("\n  Микрофон не найден. Подключите его и запустите запись снова.")
        return 1
    part, floor = "", 0.0
    for s in todo:
        if s["kind"] != part:
            part = s["kind"]
            print("\n" + "=" * 64 + f"\n  {s['title']}\n" + "=" * 64)
            input("  Нажмите Enter, когда будете готовы… ")
            print("  Две секунды помолчите, слушаю комнату…")
            floor = room()
        n = todo_all.index(s) + 1
        for attempt in range(4):
            print(f"\n  [{n} из {len(todo_all)}]  Скажите: {s['say']}" + (f"\n             ({s['how']})" if s["how"] else ""))
            time.sleep(0.7)
            beep()
            x, err = listen(floor, limit=14 if s["kind"] == "speech" else 6 if s["kind"] == "phrase" else 3.5)
            if x is not None:
                save(OUT / s["file"], x)
                print("  Записал.")
                break
            print("  " + err)
        else:
            print("  Пропускаю, вернёмся к этому при следующем запуске.")
    done = [s for s in todo_all if (OUT / s["file"]).exists()]
    (OUT / "list.json").write_text(json.dumps({"rate": RATE, "items": done}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + "=" * 64)
    if len(done) == len(todo_all):
        print("  Готово, всё записано. Включите микрофон Джарвиса и напишите Claude «записал».")
    else:
        print(f"  Записано {len(done)} из {len(todo_all)}. Запустите ещё раз, чтобы дописать пропущенное.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n  Остановлено. Запустите снова, продолжу с этого места.")
