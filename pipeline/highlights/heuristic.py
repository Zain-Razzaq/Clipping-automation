"""
Offline picker (LLM_MODE=heuristic, or automatic fallback when the LLM fails).
Scores sentence-aligned windows by loudness spikes (laughter, applause,
shouting), speaking pace and exclamations/questions.
"""
from pipeline.audio_analysis import EnergyCurve
from pipeline.highlights.models import Highlight, SfxCue
from pipeline.transcribe import TranscriptResult


def heuristic_highlights(transcript: TranscriptResult, energy: EnergyCurve | None,
                         target: int, max_clips: int) -> list[Highlight]:
    segs = transcript.segments
    candidates: list[Highlight] = []
    for i, first in enumerate(segs):
        j = i
        while j + 1 < len(segs) and segs[j].end - first.start < target:
            j += 1
        window = segs[i: j + 1]
        start, end = first.start, window[-1].end
        if end - start < target * 0.6:
            continue

        text = " ".join(s.text for s in window)
        words = len(text.split())
        pace = words / max(end - start, 1.0)  # ~2.5 w/s is normal speech
        punch = text.count("!") * 0.6 + text.count("?") * 0.3
        loud = energy.mean_excess(start, end) if energy is not None else 0.0
        peak_at = _loudest_point(energy, start, end)
        score = loud * 1.2 + pace + punch

        cues = [SfxCue(at=peak_at, effect="pop", description="soft pop")] if peak_at else []
        candidates.append(Highlight(
            start=start, end=end, title=_title_from(window[0].text), category="story",
            score=round(score, 2), reason="auto: loudness/pace heuristic", sfx=cues,
        ))

    # normalise to a 1-10 scale so it reads like the LLM's scores
    if candidates:
        top = max(c.score for c in candidates) or 1.0
        for c in candidates:
            c.score = round(1 + 9 * c.score / top, 1)
    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[: max_clips * 8]


def _loudest_point(energy: EnergyCurve | None, start: float, end: float) -> float | None:
    if energy is None or energy.excess.size == 0:
        return None
    a, b = int(start / energy.hop), int(end / energy.hop)
    window = energy.excess[a:b]
    if window.size == 0 or window.max() < 6:
        return None
    return round((a + int(window.argmax())) * energy.hop, 2)


def _title_from(sentence: str) -> str:
    words = sentence.replace('"', "").split()
    return " ".join(words[:6]).rstrip(",.;:") + ("..." if len(words) > 6 else "")
