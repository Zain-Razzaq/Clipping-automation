"""
Make LLM (or heuristic) picks safe to render: clamp to the video, enforce
length limits, snap to real word boundaries so no clip cuts a word in half,
drop overlaps, keep the best N.
"""
from pipeline.highlights.models import Highlight
from pipeline.transcribe import TranscriptResult

LEAD_IN = 0.12  # seconds before the first word
TAIL = 0.45  # seconds after the last word (lets the punchline land)


def length_limits(target: int) -> tuple[int, int]:
    return max(10, round(target * 0.6)), min(90, round(target * 1.8))


def refine(raw: list[Highlight], transcript: TranscriptResult, duration: float,
           target: int, max_clips: int) -> list[Highlight]:
    min_len, max_len = length_limits(target)
    words = transcript.words
    cleaned: list[Highlight] = []

    for h in raw:
        start = min(max(h.start, 0.0), duration)
        end = min(max(h.end, 0.0), duration)
        if end - start < min_len:
            end = min(duration, start + target)
        if end - start > max_len:
            end = start + max_len
        if end - start < 5:
            continue

        if words:
            first = next((w for w in words if w.end > start + 0.05), None)
            inside = [w for w in words if w.start < end - 0.05 and w.end > start]
            if first is None or not inside:
                continue
            start = max(0.0, first.start - LEAD_IN)
            end = min(duration, inside[-1].end + TAIL)

        h.start, h.end = round(start, 3), round(end, 3)
        h.title = h.title.strip().strip('"').strip()
        h.sfx = [c for c in h.sfx if h.start <= c.at <= h.end][:3]
        cleaned.append(h)

    cleaned.sort(key=lambda c: c.score, reverse=True)
    picked: list[Highlight] = []
    for h in cleaned:
        if all(_overlap(h, p) < 2.0 for p in picked):
            picked.append(h)
        if len(picked) >= max_clips:
            break
    return picked


def _overlap(a: Highlight, b: Highlight) -> float:
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))
