"""
Synthesises the bundled $0 SFX library into assets/sfx/*.wav (44.1 kHz stereo).
Run: python -m scripts.generate_sfx

These are good, clean, royalty-free defaults. To upgrade, drop your own files
with the same names into assets/sfx/, or set SFX_MODE=elevenlabs.
"""
import os
import sys
import wave

import numpy as np

SR = 44100
rng = np.random.default_rng(7)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sfx")


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(SR * seconds)) / SR


def _svf_bandpass(x: np.ndarray, centre: np.ndarray, q: float) -> np.ndarray:
    """Chamberlin state-variable band-pass with a time-varying centre frequency."""
    low = band = 0.0
    out = np.empty_like(x)
    damp = 1.0 / q
    for i in range(x.size):
        f = 2 * np.sin(np.pi * min(centre[i], SR / 6) / SR)
        low += f * band
        high = x[i] - low - damp * band
        band += f * high
        out[i] = band
    return out


def _sweep_sine(f0: float, f1: float, seconds: float, curve: str = "exp") -> np.ndarray:
    n = int(SR * seconds)
    freq = np.geomspace(f0, f1, n) if curve == "exp" else np.linspace(f0, f1, n)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR)


def _stereo(left: np.ndarray, right: np.ndarray | None = None) -> np.ndarray:
    return np.stack([left, left if right is None else right], axis=1)


def whoosh() -> np.ndarray:
    d = 0.75
    t = _t(d)
    shape = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 2
    centre = 350 + 3600 * shape
    noise = rng.standard_normal(t.size)
    band = _svf_bandpass(noise, centre, q=1.4)
    env = np.where(t < d * 0.55, (t / (d * 0.55)) ** 2, np.exp(-(t - d * 0.55) * 9))
    sig = band * env
    pan = np.clip(t / d, 0, 1)  # travels left -> right
    return _stereo(sig * np.cos(pan * np.pi / 2), sig * np.sin(pan * np.pi / 2))


def pop() -> np.ndarray:
    d = 0.16
    t = _t(d)
    body = _sweep_sine(1100, 260, d) * np.exp(-t * 38)
    click = rng.standard_normal(t.size) * np.exp(-t * 900) * 0.4
    return _stereo(body + click)


def ding() -> np.ndarray:
    d = 1.8
    t = _t(d)
    f0 = 1318.5
    partials = [(1.0, 1.0, 1.3), (2.0, 0.45, 0.8), (2.76, 0.25, 0.5), (5.4, 0.12, 0.25)]
    sig = sum(a * np.sin(2 * np.pi * f0 * m * t) * np.exp(-t / dec) for m, a, dec in partials)
    attack = np.clip(t / 0.003, 0, 1)
    return _stereo(sig * attack)


def boom() -> np.ndarray:
    d = 1.7
    t = _t(d)
    sub = np.concatenate([_sweep_sine(130, 38, 0.35), np.sin(2 * np.pi * 38 * _t(d - 0.35))])
    sub = np.pad(sub, (0, max(0, t.size - sub.size)))[: t.size] * np.exp(-t * 2.4)
    hit_noise = rng.standard_normal(t.size)
    hit = _svf_bandpass(hit_noise, np.geomspace(900, 90, t.size), q=0.8) * np.exp(-t * 14)
    return _stereo(np.tanh(2.2 * (sub + 0.8 * hit)))


def riser() -> np.ndarray:
    d = 2.0
    t = _t(d)
    centre = np.geomspace(250, 7000, t.size)
    noise_l = _svf_bandpass(rng.standard_normal(t.size), centre, q=2.5)
    noise_r = _svf_bandpass(rng.standard_normal(t.size), centre, q=2.5)
    tone = sum(_sweep_sine(140 * k, 900 * k, d) / k for k in (1, 1.007, 2.01))
    env = (t / d) ** 2.2
    tail = np.clip((d - t) / 0.03, 0, 1)
    return _stereo((noise_l * 1.4 + tone * 0.35) * env * tail, (noise_r * 1.4 + tone * 0.35) * env * tail)


def scratch() -> np.ndarray:
    d = 0.55
    t = _t(d)
    motion = np.abs(np.sin(2 * np.pi * 2.6 * t))  # two back-and-forth strokes
    freq = 180 + 1100 * motion
    saw = 2 * ((np.cumsum(freq) / SR) % 1.0) - 1
    noise = _svf_bandpass(rng.standard_normal(t.size), 600 + 2500 * motion, q=3.0)
    env = np.clip(motion * 1.3, 0, 1) * np.exp(-t * 2.0)
    return _stereo(np.tanh(1.6 * (0.55 * saw + 0.9 * noise)) * env)


def glitch() -> np.ndarray:
    d = 0.45
    n = int(SR * d)
    left, right = np.zeros(n), np.zeros(n)
    i = 0
    while i < n:
        seg = int(SR * rng.uniform(0.018, 0.06))
        tt = np.arange(min(seg, n - i)) / SR
        kind = rng.integers(0, 3)
        if kind == 0:
            s = np.sign(np.sin(2 * np.pi * rng.uniform(200, 2400) * tt))
        elif kind == 1:
            s = np.round(rng.standard_normal(tt.size) * 3) / 3  # bit-crushed noise
        else:
            s = np.zeros(tt.size)
        gain = rng.uniform(0.4, 1.0)
        pan = rng.uniform(0, 1)
        left[i: i + tt.size] = s * gain * (1 - pan * 0.7)
        right[i: i + tt.size] = s * gain * (0.3 + pan * 0.7)
        i += tt.size
    fade = np.clip((n - np.arange(n)) / (SR * 0.02), 0, 1)
    return _stereo(left * fade, right * fade)


EFFECTS = {"whoosh": whoosh, "pop": pop, "ding": ding, "boom": boom,
           "riser": riser, "scratch": scratch, "glitch": glitch}


def _write(name: str, audio: np.ndarray) -> str:
    peak = np.max(np.abs(audio)) or 1.0
    audio = audio / peak * 0.89  # -1 dBFS
    pcm = (audio * 32767).astype(np.int16)
    path = os.path.join(OUT, f"{name}.wav")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return path


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    only = set(sys.argv[1:])
    for effect_name, fn in EFFECTS.items():
        if only and effect_name not in only:
            continue
        print(_write(effect_name, fn()))
