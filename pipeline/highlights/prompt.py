"""Prompt + JSON schema for the clip-picking LLM call."""
from pipeline.audio_analysis import EnergyCurve
from pipeline.highlights.models import CATEGORIES, EFFECTS
from pipeline.transcribe import TranscriptResult

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "title": {"type": "string"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "score": {"type": "number"},
                    "reason": {"type": "string"},
                    "emphasis_words": {"type": "array", "items": {"type": "string"}},
                    "sfx": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "at": {"type": "number"},
                                "effect": {"type": "string", "enum": EFFECTS},
                                "description": {"type": "string"},
                            },
                            "required": ["at", "effect", "description"],
                        },
                    },
                },
                "required": ["start", "end", "title", "category", "score", "reason", "emphasis_words", "sfx"],
            },
        }
    },
    "required": ["clips"],
}


def build_instructions(duration: float, max_clips: int, target: int, min_len: int, max_len: int) -> str:
    return f"""You are a senior short-form video editor (TikTok / Reels / Shorts) with a track record of viral clips.
The transcript of a {duration:.0f}s long video is on stdin, one line per sentence: [start-end] text.
Some lines are tagged with LOUD MOMENTS (laughter, applause, shouting, reactions).

Pick the {max_clips} best clips. Rules:
- Each clip {min_len}-{max_len}s, ideally about {target}s. Clips must not overlap.
- Start exactly at a sentence start; never start mid-thought. The first 2 seconds must hook the viewer.
- End exactly at a sentence end, right on the payoff / punchline / conclusion. Never end mid-sentence.
- The clip must make sense on its own with no prior context.
- Prefer: punchlines and laughter, bold or controversial claims, emotional peaks, surprising facts, tension, great stories.
- score 1-10 = how likely it is to perform as a standalone short. Be honest; rank the best first.
- title: a punchy on-screen hook, 3-7 words, no emojis, no quotes, no hashtags. It appears on screen for the first seconds.
- emphasis_words: 3-6 exact single words SPOKEN in the clip that deserve a colour pop (punchline words, numbers, strong emotion).
- sfx: 0-3 sound effects placed on exact moments (absolute seconds). Use them sparingly and with taste:
  pop = a reveal or a list item, ding = a correct point / lightbulb, boom = a hard punchline or shocking line,
  whoosh = a scene/topic shift, riser = building tension (place it AT the payoff, it ramps up before), scratch = an awkward
  moment or sudden stop, glitch = a "wait, what?" moment. description = a short text of the ideal sound.
- Use only timestamps that exist in the transcript."""


def build_transcript_payload(transcript: TranscriptResult, energy: EnergyCurve | None) -> str:
    peaks = energy.peaks() if energy is not None else []
    lines = []
    for seg in transcript.segments:
        tag = ""
        loud = [p for p in peaks if seg.start - 1 <= p <= seg.end + 1]
        if loud:
            tag = f"  <<LOUD MOMENT at {', '.join(f'{p:.0f}s' for p in loud)}>>"
        lines.append(f"[{seg.start:.1f}-{seg.end:.1f}] {seg.text}{tag}")
    return "\n".join(lines)
