"""Public entry point: find_highlights(). Falls back to the heuristic if the LLM fails."""
from app.config import settings
from pipeline.audio_analysis import EnergyCurve
from pipeline.highlights.heuristic import heuristic_highlights
from pipeline.highlights.llm import ask_llm
from pipeline.highlights.models import Highlight, SfxCue
from pipeline.highlights.prompt import build_instructions, build_transcript_payload
from pipeline.highlights.refine import length_limits, refine
from pipeline.transcribe import TranscriptResult

__all__ = ["find_highlights", "Highlight", "SfxCue"]


def find_highlights(transcript: TranscriptResult, energy: EnergyCurve | None, max_clips: int,
                    target: int, warnings: list[str] | None = None) -> list[Highlight]:
    warnings = warnings if warnings is not None else []
    duration = transcript.duration
    raw: list[Highlight] = []

    if settings.llm_mode != "heuristic" and transcript.segments:
        min_len, max_len = length_limits(target)
        try:
            data = ask_llm(
                build_instructions(duration, max_clips, target, min_len, max_len),
                build_transcript_payload(transcript, energy),
            )
            raw = [Highlight.from_dict(c) for c in data.get("clips", [])]
        except Exception as exc:  # noqa: BLE001 - never lose the job over the picker
            warnings.append(f"LLM highlight detection failed, used heuristic instead: {exc}")

    if not raw:
        raw = heuristic_highlights(transcript, energy, target, max_clips)

    return refine(raw, transcript, duration, target, max_clips)
