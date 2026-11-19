"""
One ffmpeg pass per clip: cut + reframe + captions + voice polish + SFX + music
-> a single high-quality encode (no generation loss from chained re-encodes).

Voice chain: high-pass (rumble) -> gentle compression (punch) -> loudness to -14 LUFS
(the TikTok / Reels / Shorts target) -> limiter. Optional music bed is ducked under the voice.
"""
import os
import random

from app.config import settings
from pipeline.layout import Layout
from pipeline.media import MediaInfo, has_libass, run_ffmpeg
from pipeline.sfx import SfxPlacement

VOICE_CHAIN = (
    "aresample=48000,aformat=channel_layouts=stereo,highpass=f=75,"
    "acompressor=threshold=-21dB:ratio=3:attack=5:release=120:makeup=2,"
    "loudnorm=I=-14:TP=-1.5:LRA=9,aresample=48000"
)


def render_clip(*, source: str, start: float, end: float, info: MediaInfo, layout: Layout,
                ass_text: str | None, sfx: list[SfxPlacement], music_path: str | None,
                out_path: str, work_dir: str, progress=None) -> str:
    if ass_text and not has_libass():
        raise RuntimeError(
            "This ffmpeg build has no libass, so captions can't be drawn. Run inside Docker "
            "(recommended) or install a full build: `brew install ffmpeg-full`."
        )
    os.makedirs(work_dir, exist_ok=True)
    duration = end - start
    fonts_link = os.path.join(work_dir, "fonts")
    if os.path.lexists(fonts_link) and os.path.realpath(fonts_link) != os.path.realpath(settings.fonts_dir):
        os.remove(fonts_link)  # stale link from another machine/container
    if not os.path.lexists(fonts_link):
        os.symlink(settings.fonts_dir, fonts_link)

    inputs = ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", source]
    next_idx = 1
    voice_idx = 0
    if not info.has_audio:
        inputs += ["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        voice_idx, next_idx = 1, 2

    music_idx = None
    if music_path:
        inputs += ["-stream_loop", "-1", "-t", f"{duration:.3f}", "-i", music_path]
        music_idx, next_idx = next_idx, next_idx + 1

    sfx_idx = []
    for s in sfx:
        inputs += ["-i", s.path]
        sfx_idx.append(next_idx)
        next_idx += 1

    video = layout.filter + ";[vb]fps=30"
    if ass_text:
        with open(os.path.join(work_dir, "captions.ass"), "w", encoding="utf-8") as f:
            f.write(ass_text)
        video += ",ass=captions.ass:fontsdir=fonts"
    video += "[vout]"

    graph = ";".join([video, *_audio_graph(voice_idx, info.has_audio, music_idx, sfx, sfx_idx, duration)])

    run_ffmpeg([
        *inputs,
        "-filter_complex", graph,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", settings.x264_preset, "-crf", str(settings.x264_crf),
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-t", f"{duration:.3f}",
        os.path.abspath(out_path),
    ], cwd=work_dir, progress=progress)
    return out_path


def _audio_graph(voice_idx: int, has_audio: bool, music_idx: int | None,
                 sfx: list[SfxPlacement], sfx_idx: list[int], duration: float) -> list[str]:
    parts = []
    voice_src = VOICE_CHAIN if has_audio else "aresample=48000"
    parts.append(f"[{voice_idx}:a]{voice_src}[voice]")
    mix_inputs = ["[voice]"]

    if music_idx is not None:
        parts.append("[voice]asplit=2[vmix][vkey]")
        mix_inputs = ["[vmix]"]
        fade_out = max(duration - 1.5, 0)
        parts.append(
            f"[{music_idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.22,"
            f"afade=t=in:d=1.0,afade=t=out:st={fade_out:.2f}:d=1.5[mus]"
        )
        parts.append("[mus][vkey]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[duck]")
        mix_inputs.append("[duck]")

    for k, (s, idx) in enumerate(zip(sfx, sfx_idx)):
        delay = int(s.at * 1000)
        parts.append(
            f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={s.volume},"
            f"adelay={delay}:all=1[s{k}]"
        )
        mix_inputs.append(f"[s{k}]")

    if len(mix_inputs) == 1:
        parts.append(f"{mix_inputs[0]}alimiter=limit=0.89:level=0[aout]")
    else:
        parts.append(
            f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0:"
            "normalize=0,alimiter=limit=0.89:level=0[aout]"
        )
    return parts


def pick_music(seed: int) -> str | None:
    folder = settings.music_dir
    if not os.path.isdir(folder):
        return None
    tracks = sorted(f for f in os.listdir(folder) if f.lower().endswith((".mp3", ".wav", ".m4a", ".ogg")))
    if not tracks:
        return None
    return os.path.join(folder, random.Random(seed).choice(tracks))
