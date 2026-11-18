"""Public entry point: find_highlights(). Falls back to the built-in picker if the AI fails."""
from pipeline.audio_analysis import EnergyCurve
from pipeline.highlights.heuristic import heuristic_highlights
from pipeline.highlights.llm import ask_llm
from pipeline.highlights.models import Highlight, SfxCue
from pipeline.highlights.prompt import build_instructions, build_transcript_payload
from pipeline.highlights.providers import list_providers, resolve
from pipeline.highlights.refine import length_limits, refine
from pipeline.transcribe import TranscriptResult

__all__ = ["find_highlights", "Highlight", "SfxCue", "list_providers", "resolve"]


def find_highlights(transcript: TranscriptResult, energy: EnergyCurve | None, max_clips: int,
                    target: int, provider: str, warnings: list[str], api_key: str | None = None) -> tuple[list[Highlight], str]:
    """Returns (clips, provider actually used)."""
    raw: list[Highlight] = []
    used = "builtin"

    if provider != "builtin" and transcript.segments:
        min_len, max_len = length_limits(target)
        try:
            data = ask_llm(
                provider,
                build_instructions(transcript.duration, max_clips, target, min_len, max_len),
                build_transcript_payload(transcript, energy),
                api_key=api_key,
            )
            raw = [Highlight.from_dict(c) for c in data.get("clips", [])]
            used = provider
        except Exception as exc:  # noqa: BLE001 - never lose the job over the picker
            message = str(exc).replace(api_key, "[redacted]") if api_key else str(exc)
            warnings.append(f"{provider} failed, used the built-in picker instead: {message}")

    if not raw:
        raw = heuristic_highlights(transcript, energy, target, max_clips)
        used = "builtin"

    return refine(raw, transcript, transcript.duration, target, max_clips), used
