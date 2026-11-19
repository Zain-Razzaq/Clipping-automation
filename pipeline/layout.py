"""
16:9 (or 4:3) -> 9:16 framing.

auto  : track the speaker's face, with a 0.5 s virtual-camera glide.
        Falls back to 'blur' when no face is visible.
crop  : same tracking; centre crop if no face. An optional source webcam
        can be extracted into a separate inset only in this mode.
blur  : whole frame kept, sharp, over a blurred zoomed copy of itself.
Already-vertical sources are simply scaled to fill.
"""
from dataclasses import dataclass
from statistics import median

from pipeline.media import MediaInfo
from pipeline.webcam_composition import compose_webcam
from pipeline.webcam_detection import detect_webcam_region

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


def choose_layout(source: str, start: float, end: float, info: MediaInfo, mode: str = "auto",
                  *, show_webcam: bool = False,
                  webcam_region: tuple[int, int, int, int] | None = None,
                  has_hook: bool = True, webcam_mode: str = "floating",
                  webcam_position: str = "top") -> Layout:
    if mode == "crop" and show_webcam and webcam_region:
        return _webcam(info, webcam_region, has_hook, webcam_mode, webcam_position)
    if info.width / info.height <= 0.6:
        return Layout(
            "fit",
            f"[0:v]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={OUT_W}:{OUT_H},setsar=1[vb]",
            caption_y=1300, hook_y=210,
        )
    if mode == "crop" and show_webcam and not webcam_region:
        # A side face may itself be the missed streamer; do not track it and
        # accidentally make the webcam the main content.
        crop_w = int(info.height * 9 / 16) // 2 * 2
        return _crop(crop_w, [(0.0, (info.width - crop_w) / 2)])
    if mode == "blur":
        return _blur(info)

    faces = _detect_face_boxes(source, start, end, info)
    crop_w = int(info.height * 9 / 16) // 2 * 2
    keyframes = _track_faces(source, start, end, info, crop_w, faces)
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


def select_webcam_region(frames: list[list[tuple[int, int, int, int]]],
                         info: MediaInfo) -> tuple[int, int, int, int] | None:
    """Find a small, persistent side or corner face; return a fixed source crop."""
    if len(frames) < 4:
        return None
    positions: dict[str, list[tuple[int, int, int, int]]] = {
        "tl": [], "tr": [], "ml": [], "mr": [], "bl": [], "br": [],
    }
    for faces in frames:
        candidates: dict[str, tuple[int, int, int, int]] = {}
        for face in faces:
            x, y, w, h = face
            cx, cy = x + w / 2, y + h / 2
            if w > info.width * 0.16 or h > info.height * 0.24:
                continue
            side = "l" if cx < info.width * 0.24 else "r" if cx > info.width * 0.76 else ""
            row = "t" if cy < info.height * 0.26 else "b" if cy > info.height * 0.74 else "m"
            if side:
                key = row + side
                if key not in candidates or w * h > candidates[key][2] * candidates[key][3]:
                    candidates[key] = face
        for key, face in candidates.items():
            positions[key].append(face)

    threshold = max(4, round(len(frames) * .12))
    for matches in sorted(positions.values(), key=len, reverse=True):
        if len(matches) < threshold:
            continue
        centres_x = [x + w / 2 for x, _, w, _ in matches]
        centres_y = [y + h / 2 for _, y, _, h in matches]
        cx, cy = median(centres_x), median(centres_y)
        stable = [face for face, fx, fy in zip(matches, centres_x, centres_y)
                  if abs(fx - cx) < info.width * 0.07 and abs(fy - cy) < info.height * 0.09]
        if len(stable) < threshold:
            continue
        face_w = median([f[2] for f in stable])
        crop_side = min(int(face_w * 3.5), int(info.width * 0.38), int(info.height * 0.62)) // 2 * 2
        crop_side = max(crop_side, 2)
        x = min(max(int(cx - crop_side / 2), 0), info.width - crop_side)
        y = min(max(int(cy - crop_side / 2), 0), info.height - crop_side)
        return x // 2 * 2, y // 2 * 2, crop_side, crop_side
    return None


def _webcam(info: MediaInfo, region: tuple[int, int, int, int], has_hook: bool = True,
            mode: str = "floating", position: str = "top") -> Layout:
    return Layout(*compose_webcam(info, region, has_hook, mode, position))


def _track_faces(source: str, start: float, end: float, info: MediaInfo,
                 crop_w: int, faces: list[list[tuple[int, int, int, int]]] | None = None) -> list[tuple[float, float]] | None:
    if faces is None:
        faces = _detect_face_boxes(source, start, end, info)
    xs_raw = [(_largest[0] + _largest[2] / 2) if (_largest := max(boxes, key=lambda f: f[2] * f[3], default=None)) else None
              for boxes in faces]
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


def _detect_face_boxes(source: str, start: float, end: float,
                       info: MediaInfo) -> list[list[tuple[int, int, int, int]]]:
    """Decode small grey frames in one pass and find face rectangles in source pixels."""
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
    found: list[list[tuple[int, int, int, int]]] = []
    for k in range(len(proc.stdout) // frame_size):
        gray = np.frombuffer(proc.stdout, np.uint8, frame_size, k * frame_size).reshape(h, w)
        faces = cascade.detectMultiScale(cv2.equalizeHist(gray), scaleFactor=1.1,
                                         minNeighbors=6, minSize=(max(18, int(h * 0.045)),) * 2)
        found.append([(round(float(face[0]) * scale), round(float(face[1]) * scale),
                       round(float(face[2]) * scale), round(float(face[3]) * scale))
                      for face in faces])
    return found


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
