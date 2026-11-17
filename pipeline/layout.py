"""
16:9 (or 4:3) -> 9:16 framing.

auto  : track the speaker's face. The virtual camera holds still while the face
        stays near centre and glides (0.5 s) to re-centre when they move. Falls
        back to 'blur' when no face is visible (screen recordings, b-roll, slides).
crop  : same tracking; centre crop if no face.
blur  : whole frame kept, sharp, over a blurred zoomed copy of itself.
Already-vertical sources are simply scaled to fill.
"""
from dataclasses import dataclass

from pipeline.media import MediaInfo

OUT_W, OUT_H = 1080, 1920
SAMPLE_EVERY = 0.8  # seconds between face checks
DEADZONE = 0.07  # fraction of source width the face may drift before the camera moves
GLIDE = 0.5  # seconds for a camera move


@dataclass
class Layout:
    kind: str
    filter: str  # filtergraph from [0:v] to [vb]
    caption_y: int
    hook_y: int


def choose_layout(source: str, start: float, end: float, info: MediaInfo, mode: str = "auto") -> Layout:
    if info.width / info.height <= 0.6:
        return Layout(
            "fit",
            f"[0:v]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={OUT_W}:{OUT_H},setsar=1[vb]",
            caption_y=1300, hook_y=210,
        )
    if mode == "blur":
        return _blur(info)

    crop_w = int(info.height * 9 / 16) // 2 * 2
    keyframes = _track_faces(source, start, end, info, crop_w)
    if keyframes is None:
        if mode == "crop":
            return _crop(crop_w, [(0.0, (info.width - crop_w) / 2)])
        return _blur(info)
    return _crop(crop_w, keyframes)


def _crop(crop_w: int, keyframes: list[tuple[float, float]]) -> Layout:
    x_expr = _piecewise(keyframes)
    return Layout(
        "crop",
        f"[0:v]crop=w={crop_w}:h=ih:x='{x_expr}':y=0,"
        f"scale={OUT_W}:{OUT_H}:flags=lanczos,unsharp=5:5:0.45:5:5:0,setsar=1[vb]",
        caption_y=1300, hook_y=210,
    )


def _blur(info: MediaInfo) -> Layout:
    fg_h = round(OUT_W * info.height / info.width / 2) * 2
    top = max(0, (OUT_H - fg_h) // 2 - 140)
    graph = (
        "[0:v]split=2[bgs][fgs];"
        f"[bgs]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=10,"
        f"scale={OUT_W}:{OUT_H},eq=brightness=-0.12:saturation=1.2[bg];"
        f"[fgs]scale={OUT_W}:{fg_h}:flags=lanczos[fg];"
        f"[bg][fg]overlay=0:{top},setsar=1[vb]"
    )
    return Layout("blur", graph, caption_y=min(top + fg_h + 200, 1620), hook_y=max(top - 200, 160))


def _track_faces(source: str, start: float, end: float, info: MediaInfo,
                 crop_w: int) -> list[tuple[float, float]] | None:
    xs_raw = _detect_face_centres(source, start, end, info)
    samples = [(i * SAMPLE_EVERY, x) for i, x in enumerate(xs_raw)]

    found = [x for _, x in samples if x is not None]
    if not samples or len(found) / len(samples) < 0.35:
        return None

    # fill gaps with the last seen position, then median-smooth out detector noise
    filled, last = [], found[0]
    for t, x in samples:
        last = x if x is not None else last
        filled.append((t, last))
    xs = [x for _, x in filled]
    smooth = [sorted(xs[max(0, i - 2): i + 3])[len(xs[max(0, i - 2): i + 3]) // 2] for i in range(len(xs))]

    max_left = info.width - crop_w

    def left_for(cx: float) -> float:
        return min(max(cx - crop_w / 2, 0), max_left)

    pos = left_for(smooth[0])
    keyframes = [(0.0, pos)]
    for (t, _), cx in zip(filled, smooth):
        target = left_for(cx)
        if abs(target - pos) > DEADZONE * info.width:
            keyframes += [(t, pos), (t + GLIDE, target)]
            pos = target
    return keyframes


def _detect_face_centres(source: str, start: float, end: float, info: MediaInfo) -> list[float | None]:
    """ffmpeg decodes (any codec, incl. AV1) small grey frames in one sequential pass;
    OpenCV only runs the face detector. Returns face centre x in SOURCE pixels per sample."""
    import subprocess

    import cv2
    import numpy as np

    w = 640 if info.width > 640 else info.width - info.width % 2
    h = int(round(info.height * w / info.width / 2)) * 2
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
         "-i", source, "-vf", f"fps=1/{SAMPLE_EVERY},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True,
    )
    frame_size = w * h
    if proc.returncode != 0 or len(proc.stdout) < frame_size:
        return []

    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    scale = info.width / w
    centres: list[float | None] = []
    for k in range(len(proc.stdout) // frame_size):
        gray = np.frombuffer(proc.stdout, np.uint8, frame_size, k * frame_size).reshape(h, w)
        x = _largest_face_x(cascade, cv2.equalizeHist(gray))
        centres.append(x * scale if x is not None else None)
    return centres


def _largest_face_x(cascade, gray) -> float | None:
    min_side = int(gray.shape[0] * 0.08)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(min_side, min_side))
    if len(faces) == 0:
        return None
    fx, _, fw, _ = max(faces, key=lambda f: f[2] * f[3])
    return fx + fw / 2


def _piecewise(keyframes: list[tuple[float, float]]) -> str:
    """ffmpeg expression: hold, then ease (smoothstep) between keyframes."""
    if len(keyframes) == 1:
        return f"{keyframes[0][1]:.1f}"
    expr = f"{keyframes[-1][1]:.1f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(keyframes, keyframes[1:]))):
        if t1 - t0 <= 0.001 or abs(x1 - x0) < 0.5:
            seg = f"{x0:.1f}"
        else:
            p = f"((t-{t0:.2f})/{t1 - t0:.2f})"
            seg = f"{x0:.1f}+({x1 - x0:.1f})*{p}*{p}*(3-2*{p})"
        expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr
