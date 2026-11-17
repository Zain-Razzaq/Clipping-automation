"""Benchmark faster-whisper settings on a WAV: python -m scripts.bench_whisper audio.wav"""
import os
import sys
import time
import wave

import numpy as np
from faster_whisper import BatchedInferencePipeline, WhisperModel

path = sys.argv[1]
with wave.open(path, "rb") as wf:
    audio = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float32) / 32768.0
print(f"audio {audio.size / 16000:.1f}s, cpus={os.cpu_count()}")

model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)


def run(label, fn):
    t = time.time()
    segs, _ = fn()
    words = [w.word for s in segs for w in (s.words or [])]
    print(f"{label:28s} {time.time() - t:6.1f}s  words={len(words)}  first: {' '.join(words[:12])}")


run("sequential beam5", lambda: model.transcribe(audio, word_timestamps=True, vad_filter=True, beam_size=5))
run("sequential beam1", lambda: model.transcribe(audio, word_timestamps=True, vad_filter=True, beam_size=1))
batched = BatchedInferencePipeline(model=model)
run("batched(8) beam1", lambda: batched.transcribe(audio, word_timestamps=True, batch_size=8, beam_size=1))
run("batched(8) beam5", lambda: batched.transcribe(audio, word_timestamps=True, batch_size=8, beam_size=5))
