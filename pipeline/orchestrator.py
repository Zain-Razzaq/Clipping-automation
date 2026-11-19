"""
The whole pipeline as one plain function, used by the queue worker AND the CLI.

analyse (cached per source):  probe -> audio -> transcript -> loudness -> highlights
render (per clip):            layout -> captions/hook -> sfx/music -> one ffmpeg pass

Caches live in work_dir, so re-rendering with another caption style or layout
never re-transcribes or re-asks the LLM.
"""
import json
import os
from dataclasses import dataclass, field
from typing import Callable

from app.config import settings
from pipeline import audio_analysis, media, transcribe
from pipeline.captions import build_ass, get_style
from pipeline.highlights import Highlight, find_highlights, resolve
from pipeline.layout import choose_layout
from pipeline.webcam_detection import detect_webcam_region
from pipeline.render import pick_music, render_clip
from pipeline.sfx import plan_sfx

ProgressFn = Callable[[str, int], None]
MetricFn = Callable[[str, float, float | None, str, str], None]


@dataclass
class ClipOptions:
    captions: bool = True
    caption_style: str = field(default_factory=lambda: settings.caption_style)
    hook_title: bool = True
    sfx: bool = True
    music: bool = False
    webcam: bool = False
    webcam_mode: str = "floating"
    webcam_position: str = "top"
    layout: str = field(default_factory=lambda: settings.layout)
    max_clips: int = field(default_factory=lambda: settings.max_clips_per_job)
    clip_seconds: int = field(default_factory=lambda: settings.clip_duration_seconds)
    only: int | None = None  # render just this clip number (1-based); for previews
    language: str | None = None  # spoken language ("en", "ur", ...); None = auto-detect
    llm: str | None = None  # claude | codex | anthropic_api | builtin; None = default connected one
    api_key: str | None = None  # per-job Console key, memory only; never saved in job/transcript


@dataclass
class RenderedClip:
    index: int
    path: str
    highlight: Highlight
    layout: str


@dataclass
class ProcessResult:
    clips: list[RenderedClip]
    warnings: list[str]
    llm_used: str  # the picker that actually chose the clips (after any fallback)


def process_video(source: str, work_dir: str, out_dir: str, opts: ClipOptions,
                  progress: ProgressFn | None = None, metrics: MetricFn | None = None) -> ProcessResult:
    report = progress or (lambda stage, pct: None)
    warnings: list[str] = []
    os.makedirs(work_dir, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    report("analysing", 5)
    info = media.probe(source)

    transcript_path = os.path.join(work_dir, "transcript.json")
    audio_path = os.path.join(work_dir, "audio.wav")
    if info.has_audio and not os.path.exists(audio_path):
        report("extracting_audio", 5)
        media.extract_audio(source, audio_path, progress=(
            (lambda seconds: metrics("extracting_audio", min(seconds, info.duration), info.duration,
                                     "seconds", "Extracting audio")) if metrics else None))

    if os.path.exists(transcript_path):
        with open(transcript_path) as f:
            transcript = transcribe.TranscriptResult.from_dict(json.load(f))
    elif info.has_audio:
        report("transcribing", 10)
        transcript = transcribe.transcribe(audio_path, opts.language, progress=(
            (lambda seconds, total: metrics("transcribing", seconds, total,
                                            "seconds", "Transcribing speech")) if metrics else None))
        with open(transcript_path, "w") as f:
            json.dump(transcript.to_dict(), f)
    else:
        transcript = transcribe.TranscriptResult([], [], info.duration, "")
        warnings.append("Source has no audio: no captions or highlight detection possible.")

    if info.has_audio:
        report("analysing_audio", 35)
        energy = audio_analysis.loudness_curve(audio_path, progress=(
            (lambda current, total, detail: metrics("analysing_audio", current, total,
                                                     "windows", detail)) if metrics else None))
    else:
        energy = None

    report("finding_highlights", 40)
    if metrics:
        metrics("finding_highlights", 0, None, "", "Choosing highlights (time varies by AI)")
    highlights, llm_used = _cached_highlights(work_dir, transcript, energy, opts, warnings)
    if not highlights:
        raise RuntimeError("No usable highlights found in this video.")

    style = get_style(opts.caption_style)
    chosen = [(h.start, h.end) for i, h in enumerate(highlights) if not opts.only or i + 1 == opts.only]
    webcam_region = detect_webcam_region(source, chosen, info) if opts.webcam and opts.layout == "crop" else None
    if opts.webcam and opts.layout == "crop" and webcam_region is None:
        warnings.append("Streamer webcam requested but not detected; crop framing was used without an inset.")
    rendered: list[RenderedClip] = []
    total_clips = sum(not opts.only or i + 1 == opts.only for i in range(len(highlights)))
    for i, h in enumerate(highlights):
        if opts.only and i + 1 != opts.only:
            continue
        completed = len(rendered)
        report("rendering", 45 + int(50 * completed / max(total_clips, 1)))
        detail = f"Rendering clip {completed + 1} of {total_clips}"
        if metrics:
            metrics("rendering", completed, total_clips, "clips", detail)
        duration = max(h.end - h.start, 0.001)
        rendered.append(_render_one(i, h, source, info, transcript, style, opts, work_dir, out_dir,
                                    webcam_region=webcam_region,
                                    progress=(lambda seconds: metrics("rendering", completed + min(1, seconds / duration),
                                                                      total_clips, "clips", detail)) if metrics else None))
        if metrics:
            metrics("rendering", len(rendered), total_clips, "clips", f"Rendered {len(rendered)} of {total_clips} clips")

    report("done", 100)
    return ProcessResult(rendered, warnings, llm_used)


def _cached_highlights(work_dir, transcript, energy, opts: ClipOptions,
                       warnings) -> tuple[list[Highlight], str]:
    provider, warning = ("anthropic_api", None) if opts.llm == "anthropic_api" and opts.api_key else resolve(opts.llm)
    if warning:
        warnings.append(warning)
    path = os.path.join(work_dir, f"highlights_{provider}_{opts.max_clips}x{opts.clip_seconds}.json")
    if os.path.exists(path):
        with open(path) as f:
            return [Highlight.from_dict(d) for d in json.load(f)], provider
    found, used = find_highlights(transcript, energy, opts.max_clips, opts.clip_seconds, provider, warnings,
                                  api_key=opts.api_key)
    if used == provider:  # never cache a fallback result under the AI's name
        with open(path, "w") as f:
            json.dump([h.to_dict() for h in found], f, indent=2)
    return found, used


def _render_one(i, h: Highlight, source, info, transcript, style, opts: ClipOptions,
                work_dir, out_dir, progress=None,
                webcam_region: tuple[int, int, int, int] | None = None) -> RenderedClip:
    hook = h.title if opts.hook_title and h.title else None
    layout = choose_layout(source, h.start, h.end, info, opts.layout,
                           show_webcam=opts.webcam, webcam_region=webcam_region, has_hook=bool(hook),
                           webcam_mode=opts.webcam_mode, webcam_position=opts.webcam_position)

    ass_text = None
    if opts.captions or hook:
        ass_text = build_ass(
            transcript.words, h.start, h.end, style, layout.caption_y,
            hook_text=hook, hook_y=layout.hook_y, emphasis=h.emphasis_words, captions=opts.captions,
        )

    sfx = plan_sfx(h, h.start, h.duration, bool(hook), os.path.join(work_dir, "sfx_cache")) if opts.sfx else []
    music = pick_music(i) if opts.music else None

    out_path = os.path.join(out_dir, f"clip_{i + 1:02d}.mp4")
    render_clip(
        source=source, start=h.start, end=h.end, info=info, layout=layout, ass_text=ass_text,
        sfx=sfx, music_path=music, out_path=out_path, work_dir=os.path.join(work_dir, f"clip_{i + 1:02d}"),
        progress=progress,
    )
    return RenderedClip(index=i + 1, path=out_path, highlight=h, layout=layout.kind)
