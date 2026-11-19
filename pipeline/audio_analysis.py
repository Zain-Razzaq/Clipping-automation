"""
Loudness curve of the source audio. Sudden jumps above the local baseline are
usually laughter, applause, shouting or a reaction: strong hints for the LLM
(and the whole signal for the offline heuristic picker).
"""
import wave
from dataclasses import dataclass

import numpy as np


@dataclass
class EnergyCurve:
    hop: float
    db: np.ndarray  # loudness per hop, dBFS
    excess: np.ndarray  # dB above the rolling 30 s median

    def mean_excess(self, start: float, end: float) -> float:
        a, b = int(start / self.hop), max(int(end / self.hop), int(start / self.hop) + 1)
        window = self.excess[a:b]
        return float(window.mean()) if window.size else 0.0

    def peaks(self, top: int = 20, min_gap: float = 10.0, min_excess: float = 6.0) -> list[float]:
        order = np.argsort(self.excess)[::-1]
        picked: list[float] = []
        for i in order:
            if self.excess[i] < min_excess or len(picked) >= top:
                break
            t = round(float(i * self.hop), 1)
            if all(abs(t - p) >= min_gap for p in picked):
                picked.append(t)
        return sorted(picked)


def loudness_curve(wav_path: str, hop: float = 0.5, progress=None) -> EnergyCurve:
    values: list[float] = []
    with wave.open(wav_path, "rb") as wf:
        hop_frames = int(wf.getframerate() * hop)
        total_windows = wf.getnframes() // hop_frames
        while True:  # stream in blocks; a 2 h file never sits in memory
            chunk = wf.readframes(hop_frames)
            if len(chunk) < hop_frames * 2:
                break
            x = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
            values.append(20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-6))
            if progress:
                progress(len(values), 2 * total_windows, "Scanning audio")

    db = np.array(values, dtype=np.float32)
    if db.size == 0:
        return EnergyCurve(hop=hop, db=db, excess=db)

    half = int(15 / hop)
    baseline_values = []
    for i in range(db.size):
        baseline_values.append(np.median(db[max(0, i - half): i + half + 1]))
        if progress:
            progress(db.size + i + 1, 2 * db.size, "Comparing loudness")
    baseline = np.array(baseline_values, dtype=np.float32)
    return EnergyCurve(hop=hop, db=db, excess=np.clip(db - baseline, 0, None))
