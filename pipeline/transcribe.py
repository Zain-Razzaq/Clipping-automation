"""
Word-level transcription. Word timestamps drive both caption sync and the
LLM's choice of clip boundaries.

TRANSCRIBE_MODE=local_whisper: faster-whisper on this machine (free, offline).
TRANSCRIBE_MODE=hosted: plug a hosted STT in here later, same return shape.
"""
from dataclasses import asdict, dataclass

from app.config import settings


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Segment:
    text: str
    start: float
    end: float


@dataclass
class TranscriptResult:
    words: list[Word]
    segments: list[Segment]
    duration: float
    language: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TranscriptResult":
        return cls(
            words=[Word(**w) for w in data["words"]],
            segments=[Segment(**s) for s in data["segments"]],
            duration=data["duration"],
            language=data.get("language", ""),
        )


_model = None


def _get_model():
    global _model
    if _model is None:
        import os

        from faster_whisper import WhisperModel

        _model = WhisperModel(
            settings.whisper_model_size, device="auto", compute_type=settings.whisper_compute_type,
            cpu_threads=os.cpu_count() or 4,
        )
    return _model


def _load_wav(audio_path: str):
    """Read the 16 kHz mono WAV we extracted ourselves (skips PyAV decoding entirely)."""
    import wave

    import numpy as np

    with wave.open(audio_path, "rb") as wf:
        pcm = wf.readframes(wf.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


# Low-resource languages Whisper is known to hallucinate for accented English.
_CONFUSED_WITH_ENGLISH = {"cy", "nn", "la", "haw", "jw", "sn", "ln", "br", "mi", "yo"}


def _detect_language(model, audio) -> str | None:
    """Detect once, on speech only (VAD), voting over several 30 s windows. Batched mode
    guesses per chunk. Whisper also labels British English as Welsh with high confidence
    (seen in testing at 88%), so a known-confusion language with English runner-up -> English."""
    try:
        language, probability, ranked = model.detect_language(
            audio[: 16000 * 300], vad_filter=True, language_detection_segments=4
        )
    except Exception:  # noqa: BLE001
        return None
    english = dict(ranked).get("en", 0.0)
    if language in _CONFUSED_WITH_ENGLISH and english >= 0.05:
        return "en"
    return language if probability >= 0.5 else None


def _sentences(words: list[Word], max_seconds: float = 14.0) -> list[Segment]:
    """Sentence-sized lines from word timings: split on . ? !, long pauses, or length.
    Whisper's own segments can be 30 s long in batched mode: too coarse to cut on."""
    out: list[Segment] = []
    current: list[Word] = []
    for i, w in enumerate(words):
        current.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        pause = (nxt.start - w.end) if nxt else 99.0
        too_long = w.end - current[0].start > max_seconds
        if w.text[-1:] in ".?!" or pause > 0.8 or too_long:
            out.append(Segment(" ".join(x.text for x in current), round(current[0].start, 2), round(w.end, 2)))
            current = []
    return out


def _transcribe_local(audio_path: str, language: str | None = None,
                      progress=None) -> TranscriptResult:
    audio = _load_wav(audio_path)
    model = _get_model()
    language = language or settings.whisper_language or _detect_language(model, audio)

    if language:
        # ~30% faster than sequential on CPU, same words (benchmarked, scripts/bench_whisper.py)
        from faster_whisper import BatchedInferencePipeline

        segments_iter, info = BatchedInferencePipeline(model=model).transcribe(
            audio, language=language, word_timestamps=True, batch_size=8, beam_size=5
        )
    else:
        segments_iter, info = model.transcribe(audio, word_timestamps=True, vad_filter=True, beam_size=5)

    words: list[Word] = []
    last_reported = 0.0
    for seg in segments_iter:
        if progress:
            last_reported = min(float(info.duration), float(seg.end))
            progress(last_reported, float(info.duration))
        for w in seg.words or []:
            token = w.word.strip()
            if token:
                words.append(Word(text=token, start=round(float(w.start), 3), end=round(float(w.end), 3)))
    if progress and last_reported < float(info.duration):
        progress(float(info.duration), float(info.duration))
    return TranscriptResult(
        words=words, segments=_sentences(words), duration=float(info.duration), language=info.language
    )


def transcribe(audio_path: str, language: str | None = None, progress=None) -> TranscriptResult:
    """language: ISO code like "en" / "ur" / "hi"; None = auto-detect."""
    if settings.transcribe_mode == "local_whisper":
        return _transcribe_local(audio_path, language, progress=progress)
    if settings.transcribe_mode == "hosted":
        raise NotImplementedError("Hosted STT not wired yet; keep the TranscriptResult shape.")
    raise ValueError(f"Unknown TRANSCRIBE_MODE: {settings.transcribe_mode}")
