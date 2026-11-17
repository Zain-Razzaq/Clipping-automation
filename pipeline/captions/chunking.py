"""Split word timings into short on-screen lines that follow natural speech pauses."""
import re

from pipeline.transcribe import Word

PAUSE_BREAK = 0.45  # a pause this long always starts a new line


def words_in_clip(words: list[Word], clip_start: float, clip_end: float) -> list[Word]:
    """Words inside the clip, re-timed so the clip starts at 0."""
    out = []
    for w in words:
        if w.end <= clip_start + 0.02 or w.start >= clip_end - 0.02:
            continue
        out.append(Word(
            text=w.text,
            start=max(0.0, w.start - clip_start),
            end=min(clip_end - clip_start, w.end - clip_start),
        ))
    return out


def chunk_words(words: list[Word], max_words: int, max_chars: int) -> list[list[Word]]:
    chunks: list[list[Word]] = []
    current: list[Word] = []
    for w in words:
        if current:
            length = sum(len(x.text) + 1 for x in current) + len(w.text)
            gap = w.start - current[-1].end
            if len(current) >= max_words or length > max_chars or gap > PAUSE_BREAK:
                chunks.append(current)
                current = []
        current.append(w)
        if w.text[-1:] in ".?!":  # sentence end closes the line
            chunks.append(current)
            current = []
    if current:
        chunks.append(current)
    return chunks


def chunk_end_times(chunks: list[list[Word]], clip_duration: float) -> list[float]:
    """Hold each line until the next starts (no flicker), but never more than 0.6 s of silence."""
    ends = []
    for i, chunk in enumerate(chunks):
        next_start = chunks[i + 1][0].start if i + 1 < len(chunks) else clip_duration
        end = min(chunk[-1].end + 0.6, next_start)
        if next_start - end < 0.3:
            end = next_start
        ends.append(min(end, clip_duration))
    return ends


def display_text(raw: str, uppercase: bool) -> str:
    text = raw.replace("{", "").replace("}", "").replace("\\", "")
    if uppercase:
        text = re.sub(r"^[\"'(\[]+", "", text)
        text = re.sub(r"[\"',.;:)\]]+$", "", text)
        text = text.upper()
    return text


def normalize(word: str) -> str:
    return re.sub(r"[^a-z0-9']", "", word.lower())
