"""Процесс-озвучка Silero. Запускает Джарвис (silero_tts.py) в отдельном Python с PyTorch.

Протокол: по строке JSON на входе и на выходе.
  вход:  {"id": 1, "text": "...", "speaker": "eugene", "rate": "medium", "sr": 48000, "out": "C:/.../1.wav"}
  выход: {"id": 1, "ok": true, "sec": 0.31}  или  {"id": 1, "ok": false, "error": "..."}
Первая строка после загрузки модели: {"ready": true, "speakers": [...], "version": "v5_ru"}.
"""
import json
import os
import re
import sys
import time
import wave


def say(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    model_path = sys.argv[1]
    import torch
    torch.set_num_threads(max(1, min(4, os.cpu_count() or 2)))
    imp = torch.package.PackageImporter(model_path)
    model = imp.load_pickle("tts_models", "model")
    model.to(torch.device("cpu"))
    speakers = [s for s in getattr(model, "speakers", []) if s != "random"]
    extra = {"put_accent": True, "put_yo": True, "put_stress_homo": True, "put_yo_homo": True}

    def tts(text, speaker, sr, rate):
        kw = dict(extra)
        if rate == "ssml":                         # готовый SSML от Джарвиса: паузы, медленнее/быстрее, тон (05.12.2026)
            kw["ssml_text"] = text
        elif rate and rate != "medium":
            esc = text.replace("&", " и ").replace("<", " ").replace(">", " ")
            kw["ssml_text"] = f'<speak><prosody rate="{rate}">{esc}</prosody></speak>'
        else:
            kw["text"] = text
        while True:
            try:
                return model.apply_tts(speaker=speaker, sample_rate=sr, **kw)
            except (TypeError, RuntimeError) as e:   # старая модель не знает каких-то параметров
                bad = [k for k in ("put_yo_homo", "put_stress_homo", "put_yo", "put_accent") if k in kw and k in str(e)]
                if not bad:
                    raise
                for k in bad:
                    kw.pop(k)
                    extra.pop(k, None)             # запоминаем, чтобы не спотыкаться каждый раз

    def pieces(text, limit=400):
        parts = re.findall(r"[^.!?…]+[.!?…]*", text) or [text]
        small = []
        for p in parts:
            while len(p) > limit:                 # очень длинное предложение режем по запятым
                cut = p.rfind(",", 0, limit)
                cut = cut if cut > 50 else limit
                small.append(p[:cut + 1])
                p = p[cut + 1:]
            small.append(p)
        out, cur = [], ""
        for p in small:
            if cur and len(cur) + len(p) > limit:
                out.append(cur)
                cur = ""
            cur += p
        if cur.strip():
            out.append(cur)
        return [x.strip() for x in out if re.search(r"[а-яёА-ЯЁ0-9]", x)]

    # разогрев — первая фраза потом звучит быстрее
    try:
        tts("Готов.", speakers[0] if speakers else "xenia", 24000, "medium")
    except Exception:  # noqa: BLE001
        pass
    say({"ready": True, "speakers": speakers, "version": os.path.basename(model_path).split(".")[0]})

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            continue
        rid = req.get("id")
        t0 = time.time()
        try:
            sr = int(req.get("sr") or 48000)
            speaker = req.get("speaker") or "eugene"
            if speakers and speaker not in speakers:
                speaker = speakers[0]
            chunks = []
            gap = torch.zeros(int(sr * 0.12))
            rate = req.get("rate") or "medium"
            if rate == "ssml":                      # SSML не режем на куски — теги разорвутся
                chunks = [tts(req.get("text") or "", speaker, sr, rate), gap]
            else:
                for p in pieces(req.get("text") or ""):
                    chunks += [tts(p, speaker, sr, rate), gap]
            if not chunks:
                raise ValueError("нечего озвучивать")
            audio = torch.cat(chunks[:-1])
            ints = (audio.clamp(-1, 1) * 32767).to(torch.int16)
            try:
                pcm = ints.numpy().tobytes()
            except Exception:  # noqa: BLE001  — без numpy
                import array
                pcm = array.array("h", ints.tolist()).tobytes()
            with wave.open(req["out"], "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(pcm)
            say({"id": rid, "ok": True, "sec": round(time.time() - t0, 3)})
        except Exception as e:  # noqa: BLE001
            say({"id": rid, "ok": False, "error": f"{type(e).__name__}: {e}"[:300]})


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        say({"ready": False, "error": f"{type(e).__name__}: {e}"[:500]})
        sys.exit(1)
