"""Оригинал фон мусиқаси (муаллифлик ҳуқуқи бизники): юмшоқ пад аккордлар + пианино нота + юрак уриши.
Ишлатиш: python tools/make_music.py  → assets/music/*.mp3"""
import subprocess
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "music"
NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def hz(name, octave):
    return 440.0 * 2 ** ((NOTE[name] + 12 * (octave + 1) - 69) / 12)


def chord(root, kind):
    iv = {"maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10], "add9": [0, 4, 7, 14], "m9": [0, 3, 7, 14], "sus2": [0, 2, 7, 12]}[kind]
    base = NOTE[root] + 12 * 4
    return [440.0 * 2 ** ((base + i - 69) / 12) for i in iv]


def pad(freqs, dur):
    t = np.arange(int(SR * dur)) / SR
    sig = np.zeros_like(t)
    for f in freqs:
        for det in (-0.6, 0.0, 0.6):  # кенг, иссиқ товуш учун енгил детюн
            ff = f * 2 ** (det / 1200)
            sig += np.sin(2 * np.pi * ff * t) * 0.6 + np.sin(2 * np.pi * 2 * ff * t) * 0.12
    att, rel = int(SR * 1.2), int(SR * 1.5)
    env = np.ones_like(t)
    env[:att] = np.linspace(0, 1, att)
    env[-rel:] = np.linspace(1, 0, rel)
    lfo = 0.85 + 0.15 * np.sin(2 * np.pi * 0.12 * t)
    return sig * env * lfo / (len(freqs) * 3)


def pluck(f, dur=1.6):
    t = np.arange(int(SR * dur)) / SR
    env = np.exp(-t * 3.2) * np.minimum(1, t * 400)
    return (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t) + 0.1 * np.sin(2 * np.pi * 3 * f * t)) * env * 0.35


def heartbeat(dur=0.45):
    """Телефон динамигида ҳам эшитиладиган «тук»: 110–160 Гц тана + юмшоқ клик + паст суб-бас."""
    t = np.arange(int(SR * dur)) / SR
    body_f = 150 * np.exp(-t * 9) + 70
    body = np.sin(2 * np.pi * np.cumsum(body_f) / SR) * np.exp(-t * 14)
    sub = np.sin(2 * np.pi * 55 * t) * np.exp(-t * 10) * 0.6
    click = np.random.default_rng(1).standard_normal(len(t)) * np.exp(-t * 180) * 0.25
    return (body + sub + click) * 0.9


def reverb(x, seconds=2.2, mix=0.28):
    n = int(SR * seconds)
    rng = np.random.default_rng(7)
    ir = rng.standard_normal(n) * np.exp(-np.linspace(0, 6, n))
    ir /= np.abs(ir).sum() / 40
    wet = np.fft.irfft(np.fft.rfft(x, len(x) + n) * np.fft.rfft(ir, len(x) + n))[: len(x)]
    return (1 - mix) * x + mix * wet / (np.abs(wet).max() + 1e-9) * np.abs(x).max()


def track(prog, bpm, seconds, seed, melody_oct=5):
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = beat * 4
    total = np.zeros(int(SR * (seconds + 3)))
    t0, i = 0.0, 0
    while t0 < seconds:
        root, kind = prog[i % len(prog)]
        fr = chord(root, kind)
        p = pad(fr, bar * 2 + 1.5)
        s = int(t0 * SR)
        total[s:s + len(p)] += p[: len(total) - s]
        scale = [f * 2 for f in fr] + [f * 4 for f in fr[:2]]
        for b in range(8):  # ҳар 2 тактда 8 та юмшоқ пианино нота
            if rng.random() < 0.55:
                pl = pluck(float(rng.choice(scale)) * (2 ** (melody_oct - 5)))
                ss = int((t0 + b * beat + rng.choice([0, beat / 2])) * SR)
                total[ss:ss + len(pl)] += pl[: max(0, len(total) - ss)]
        for b in range(8):  # юрак уриши: ҳар зарбда «лаб-даб»
            for k, off in enumerate((0.0, 0.22)):
                hb = heartbeat() * (1.0 if k == 0 else 0.6)
                ss = int((t0 + b * beat + off) * SR)
                total[ss:ss + len(hb)] += hb[: max(0, len(total) - ss)] * 0.8
        t0 += bar * 2
        i += 1
    total = total[: int(SR * seconds)]
    total = reverb(total)
    fade = int(SR * 2.5)
    total[:fade] *= np.linspace(0, 1, fade)
    total[-fade:] *= np.linspace(1, 0, fade)
    total /= np.abs(total).max() + 1e-9
    return (total * 0.8).astype(np.float32)


TRACKS = [
    ("calm_pulse_Dmaj", [("D", "maj7"), ("B", "m7"), ("G", "maj7"), ("A", "sus2")], 66, 11),
    ("warm_hope_Fmaj", [("F", "add9"), ("D", "m7"), ("A#", "maj7"), ("C", "sus2")], 70, 22),
    ("clinic_light_Gmaj", [("G", "maj7"), ("E", "m9"), ("C", "maj7"), ("D", "sus2")], 72, 33),
    ("gentle_focus_Am", [("A", "m9"), ("F", "maj7"), ("C", "add9"), ("G", "sus2")], 64, 44),
    ("morning_care_Cmaj", [("C", "maj7"), ("A", "m7"), ("F", "add9"), ("G", "sus2")], 68, 55),
]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, prog, bpm, seed in TRACKS:
        x = track(prog, bpm, 95, seed)
        st = np.stack([x, np.roll(x, int(SR * 0.012))], axis=1)  # енгил стерео
        wav = OUT / f"{name}.wav"
        import wave
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((st * 32767).astype("<i2").tobytes())
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-af", "loudnorm=I=-14:TP=-1.5",
                        "-c:a", "libmp3lame", "-b:a", "160k", str(OUT / f"{name}.mp3")], check=True)
        wav.unlink()
        print("ok", name)
