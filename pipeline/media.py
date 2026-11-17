"""ffprobe / ffmpeg helpers shared by the pipeline."""
import json
import subprocess
from dataclasses import dataclass
from functools import lru_cache


@lru_cache(maxsize=1)
def has_libass() -> bool:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return any(line.split()[1:2] == ["ass"] for line in out.splitlines() if line.strip())


@dataclass
class MediaInfo:
    duration: float
    width: int  # display width (rotation applied)
    height: int
    fps: float
    has_audio: bool


def run_ffmpeg(args: list[str], cwd: str | None = None) -> None:
    proc = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
        cwd=cwd, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.strip()[-1500:]}")


def probe(path: str) -> MediaInfo:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError(f"No video stream in {path}")

    width, height = int(video["width"]), int(video["height"])
    rotation = 0
    for side in video.get("side_data_list") or []:
        if "rotation" in side:
            rotation = abs(int(side["rotation"])) % 360
    if rotation in (90, 270):  # ffmpeg auto-rotates on decode, so use display size
        width, height = height, width

    num, _, den = (video.get("avg_frame_rate") or "30/1").partition("/")
    fps = float(num) / float(den) if den and float(den) else 30.0
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)

    return MediaInfo(
        duration=duration,
        width=width,
        height=height,
        fps=fps or 30.0,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def extract_audio(source: str, out_wav: str, sample_rate: int = 16000) -> str:
    """Mono 16 kHz WAV: what Whisper wants and cheap to analyse."""
    run_ffmpeg(["-i", source, "-vn", "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le", out_wav])
    return out_wav
