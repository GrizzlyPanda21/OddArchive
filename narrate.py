"""Narrate the story with the Kokoro voice model, one slide at a time.

Usage:
  python narrate.py out/story.json out/voice.wav     # narrate today's story
  python narrate.py --samples samples/               # voice samples to compare

Each slide is voiced on its own, so we know exactly when it starts and ends.
The start/end times (and an estimate for every word) are written back into
story.json, which lets render.py sync the captions to the voice.

Env: KOKORO_MODEL, KOKORO_VOICES (file paths), VOICE (default af_bella),
     VOICE_SPEED (default 1.08)
"""
import json
import os
import re
import subprocess
import sys

import numpy as np

MODEL = os.environ.get("KOKORO_MODEL", "voices/kokoro-v1.0.onnx")
VOICES = os.environ.get("KOKORO_VOICES", "voices/voices-v1.0.bin")
VOICE = os.environ.get("VOICE", "af_bella")
SPEED = float(os.environ.get("VOICE_SPEED", "1.08"))
GAP = 0.28          # silence between slides, seconds
LEAD = 0.15         # silence before the first word

SAMPLE_TEXT = ("On December 23rd, 1972, a football bounced off a player's helmet. "
               "What happened next became the most argued-about play in NFL history.")
SAMPLE_VOICES = ["af_bella", "af_heart", "am_puck", "am_michael"]


def tts():
    from kokoro_onnx import Kokoro
    return Kokoro(MODEL, VOICES)


def speak(k, text, voice=VOICE, speed=SPEED):
    samples, sr = k.create(text, voice=voice, speed=speed, lang="en-us")
    samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    # trim leading/trailing near-silence so slide timings are tight
    loud = np.flatnonzero(np.abs(samples) > 0.01)
    if loud.size:
        a = max(0, loud[0] - int(0.03 * sr))
        b = min(samples.size, loud[-1] + int(0.08 * sr))
        samples = samples[a:b]
    return samples, sr


def word_times(text, start, end):
    """Estimate when each word is spoken inside [start, end].

    Weight = letters + a pause after punctuation. Good enough to light up the
    current word in the caption."""
    words = text.split()
    w = []
    for wd in words:
        core = re.sub(r"[^\w]", "", wd)
        weight = max(2, len(core)) + (3 if re.search(r"[,;:]$", wd) else 0) + (4 if re.search(r"[.!?]$", wd) else 0)
        if re.fullmatch(r"\d[\d,]*", core or "x"):
            weight += 4 * len(core)  # numbers take longer to say
        w.append(weight)
    total = sum(w) or 1
    t, out = start, []
    for wd, weight in zip(words, w):
        d = (end - start) * weight / total
        out.append({"w": wd, "t0": round(t, 3), "t1": round(t + d, 3)})
        t += d
    return out


def write_wav(path, samples, sr):
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    tmp = path + ".raw"
    open(tmp, "wb").write(pcm)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1",
                    "-i", tmp, path], check=True)
    os.remove(tmp)


def narrate(story_path, wav_path):
    story = json.load(open(story_path))
    k = tts()
    parts, t, sr = [], 0.0, 24000
    for i, s in enumerate(story["slides"]):
        audio, sr = speak(k, s["text"])
        if i == 0:
            parts.append(np.zeros(int(LEAD * sr), np.float32))
            t = LEAD
        start = t
        parts.append(audio)
        t += audio.size / sr
        s["start"], s["end"] = round(start, 3), round(t, 3)
        s["words"] = word_times(s["text"], start, t)
        parts.append(np.zeros(int(GAP * sr), np.float32))
        t += GAP
    write_wav(wav_path, np.concatenate(parts), sr)
    story["voice"] = VOICE
    json.dump(story, open(story_path, "w"), indent=2)
    print(f"Narrated {len(story['slides'])} slides with {VOICE}: {t:.1f}s")


def samples(folder):
    os.makedirs(folder, exist_ok=True)
    k = tts()
    for v in SAMPLE_VOICES:
        audio, sr = speak(k, SAMPLE_TEXT, voice=v)
        wav = os.path.join(folder, f"{v}.wav")
        write_wav(wav, audio, sr)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k",
                        os.path.join(folder, f"{v}.mp3")], check=True)
        os.remove(wav)
        print("sample:", v)


if __name__ == "__main__":
    if sys.argv[1] == "--samples":
        samples(sys.argv[2])
    else:
        narrate(sys.argv[1], sys.argv[2])
