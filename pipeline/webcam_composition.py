"""Portrait compositions for an extracted source-stream webcam.

Floating fills the canvas with cropped gameplay and overlays a corner inset.
Split gives the streamer 35% of the frame and gameplay the other 65%, with
no empty bars or duplicated source webcam in the gameplay crop.
"""
from pipeline.media import MediaInfo

OUT_W, OUT_H = 1080, 1920
SPLIT_H = 672  # 35% of a 1920px portrait
BORDER_MARGIN = 16


def compose_webcam(info: MediaInfo, region: tuple[int, int, int, int],
                   has_hook: bool, mode: str, position: str) -> tuple[str, str, int, int]:
    if mode == "floating":
        return _floating(info, region, has_hook)
    if mode == "split" and position in ("top", "bottom"):
        return _split(info, region, position)
    raise ValueError("Invalid webcam mode or split position")


def _game_crop(info: MediaInfo, region: tuple[int, int, int, int],
               target_w: int) -> tuple[int, int, int, int]:
    """Keep the source camera (including its border) outside the game crop."""
    x, _, w, _ = region
    camera_left = x + w / 2 < info.width / 2
    available = info.width - (x + w) - BORDER_MARGIN if camera_left else x - BORDER_MARGIN
    crop_w = max(2, min(target_w, available) // 2 * 2)
    preferred_x = (info.width - crop_w) // 2
    crop_x = max(preferred_x, x + w + BORDER_MARGIN) if camera_left else min(preferred_x, x - crop_w - BORDER_MARGIN)
    crop_x = max(0, min(crop_x // 2 * 2, info.width - crop_w))
    # When a large overlay leaves little horizontal space, also reduce height
    # so the remaining gameplay retains the intended portrait aspect ratio.
    crop_h = info.height if crop_w >= target_w * .98 else min(info.height, round(crop_w * info.height / target_w / 2) * 2)
    crop_y = (info.height - crop_h) // 4 * 2
    return crop_x, crop_y, crop_w, crop_h


def _floating(info: MediaInfo, region: tuple[int, int, int, int],
              has_hook: bool) -> tuple[str, str, int, int]:
    x, y, w, h = region
    gx, gy, gw, gh = _game_crop(info, region, int(info.height * 9 / 16) // 2 * 2)
    cam_scale = min(380 / w, 400 / h)
    cam_w = max(2, round(w * cam_scale / 2) * 2)
    cam_h = max(2, round(h * cam_scale / 2) * 2)
    cam_x = OUT_W - cam_w - 24
    cam_y = 350 if has_hook else 32
    graph = (
        "[0:v]split=2[fgs][cams];"
        f"[fgs]crop={gw}:{gh}:{gx}:{gy},scale={OUT_W}:{OUT_H}:flags=lanczos,setsar=1[main];"
        f"[cams]crop={w}:{h}:{x}:{y},scale={cam_w}:{cam_h}:flags=lanczos,setsar=1[cam];"
        f"[main][cam]overlay={cam_x}:{cam_y},setsar=1[vb]"
    )
    return "webcam_floating", graph, 1450, 185


def _split(info: MediaInfo, region: tuple[int, int, int, int],
           position: str) -> tuple[str, str, int, int]:
    x, y, w, h = region
    game_h = OUT_H - SPLIT_H
    target_w = int(info.height * OUT_W / game_h) // 2 * 2
    gx, gy, gw, gh = _game_crop(info, region, target_w)
    # Keep some headroom but pan slightly down from the very top so the
    # streamer's chin/shoulders aren't clipped in a wide crop of square video.
    panel_w = min(w, int(h * OUT_W / SPLIT_H) // 2 * 2)
    panel_h = min(h, int(panel_w * SPLIT_H / OUT_W) // 2 * 2)
    panel_x = x + (w - panel_w) // 4 * 2
    panel_y = y + (h - panel_h) // 12 * 2
    order = "[cam][main]" if position == "top" else "[main][cam]"
    graph = (
        "[0:v]split=2[fgs][cams];"
        f"[fgs]crop={gw}:{gh}:{gx}:{gy},scale={OUT_W}:{game_h}:flags=lanczos,setsar=1[main];"
        f"[cams]crop={panel_w}:{panel_h}:{panel_x}:{panel_y},"
        f"scale={OUT_W}:{SPLIT_H}:flags=lanczos,setsar=1[cam];"
        f"{order}vstack=inputs=2,setsar=1[vb]"
    )
    caption_y = 1700 if position == "top" else 1000
    hook_y = SPLIT_H + 140 if position == "top" else 160
    return "webcam_split", graph, caption_y, hook_y
