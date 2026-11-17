"""
Sound effects: turn the LLM's cues into timed, levelled audio files.

SFX_MODE=library    -> assets/sfx/<effect>.wav (bundled, $0, instant; drop in your own files to upgrade)
SFX_MODE=elevenlabs -> generate each cue from its description with ElevenLabs text-to-SFX
                       (cached; falls back to the library on any error)
"""
import hashlib
import os
from dataclasses import dataclass

import httpx

from app.config import settings
from pipeline.highlights.models import Highlight

VOLUME = {"whoosh": 0.6, "pop": 0.65, "ding": 0.45, "boom": 0.55, "riser": 0.85, "scratch": 0.55, "glitch": 0.5}
LEAD = {"riser": 1.9, "whoosh": 0.25}  # start early so the peak lands on the moment
MIN_GAP = 1.0


@dataclass
class SfxPlacement:
    path: str
    at: float  # seconds from clip start
    volume: float
    effect: str


def plan_sfx(highlight: Highlight, clip_start: float, clip_duration: float,
             with_hook: bool, cache_dir: str) -> list[SfxPlacement]:
    placements: list[SfxPlacement] = []
    if with_hook:
        hook = _library("pop")
        if hook:
            placements.append(SfxPlacement(hook, 0.05, 0.45, "pop"))

    for cue in sorted(highlight.sfx, key=lambda c: c.at):
        at = max(0.0, cue.at - clip_start - LEAD.get(cue.effect, 0.0))
        if at > clip_duration - 0.4:
            continue
        if any(abs(at - p.at) < MIN_GAP for p in placements):
            continue
        path = _resolve(cue.effect, cue.description, cache_dir)
        if path:
            placements.append(SfxPlacement(path, round(at, 3), VOLUME.get(cue.effect, 0.5), cue.effect))
    return placements


def _resolve(effect: str, description: str, cache_dir: str) -> str | None:
    if settings.sfx_mode == "elevenlabs" and settings.elevenlabs_api_key and description:
        try:
            return _elevenlabs(effect, description, cache_dir)
        except Exception:  # noqa: BLE001 - a missing SFX must never fail the clip
            pass
    return _library(effect)


def _library(effect: str) -> str | None:
    path = os.path.join(settings.sfx_dir, f"{effect}.wav")
    return path if os.path.exists(path) else None


def _elevenlabs(effect: str, description: str, cache_dir: str) -> str:
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.sha1(f"{effect}|{description}".encode()).hexdigest()[:16]
    out = os.path.join(cache_dir, f"{effect}_{key}.mp3")
    if os.path.exists(out):
        return out
    resp = httpx.post(
        "https://api.elevenlabs.io/v1/sound-generation",
        headers={"xi-api-key": settings.elevenlabs_api_key},
        json={
            "text": f"{description} ({effect} sound effect, short, punchy, for a short-form video)",
            "duration_seconds": 2.2 if effect == "riser" else 1.2,
            "prompt_influence": 0.5,
            "model_id": settings.elevenlabs_model,
        },
        timeout=60,
    )
    resp.raise_for_status()
    with open(out, "wb") as f:
        f.write(resp.content)
    return out
