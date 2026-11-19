"""Locate a stable, small source-video webcam overlay before rendering clips.

Look for a repeated rectangular coloured/white border at the side of the
source. This identifies the actual overlay boundary, not just the face inside
it, so a square camera stays square. An unbordered camera can fall back to a
cluster of stable small side faces; ambiguous scenes are left unmodified.
"""
from statistics import median

from pipeline.media import MediaInfo


def detect_webcam_region(source: str, spans: list[tuple[float, float]],
                         info: MediaInfo) -> tuple[int, int, int, int] | None:
    """Return an even-pixel source crop, or None if no stable overlay was found."""
    import cv2

    if not spans or info.width <= 0 or info.height <= 0:
        return None
    selected = [spans[i] for i in sorted({0, len(spans) // 2, len(spans) - 1})]
    cap = cv2.VideoCapture(source)
    observations: list[tuple[int, tuple[int, int, int, int]]] = []
    try:
        if not cap.isOpened():
            return None
        for span_index, (start, end) in enumerate(selected):
            if end <= start:
                continue
            margin = min(3.0, (end - start) / 4)
            for seconds in (start + margin, (start + end) / 2, end - margin):
                cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * seconds)
                ok, frame = cap.read()
                if not ok:
                    continue
                height, width = frame.shape[:2]
                # Keep a 2px source border visible; at 640px it can disappear.
                sample_w = min(width, 960)
                if sample_w != width:
                    frame = cv2.resize(frame, (sample_w, round(height * sample_w / width)))
                scale_x = info.width / frame.shape[1]
                scale_y = info.height / frame.shape[0]
                for x, y, w, h in _border_boxes(frame):
                    rect = (round(x * scale_x), round(y * scale_y),
                            round(w * scale_x), round(h * scale_y))
                    observations.append((span_index, rect))
    finally:
        cap.release()

    groups: list[list[tuple[int, tuple[int, int, int, int]]]] = []
    for observation in observations:
        _, box = observation
        group = next((g for g in groups if _same_box(g[0][1], box, info)), None)
        if group is None:
            groups.append([observation])
        else:
            group.append(observation)
    groups.sort(key=len, reverse=True)
    for group in groups:
        distinct_spans = {span_index for span_index, _ in group}
        if len(group) >= 3 and (len(distinct_spans) >= 2 or len(selected) == 1):
            rect = tuple(round(median(box[i] for _, box in group)) for i in range(4))
            return _even_crop(rect, info)

    # A borderless webcam may still be recognizable by a stable small face.
    # Keep this a fallback: a face box alone does not define overlay edges.
    from pipeline.layout import _detect_face_boxes, select_webcam_region

    for start, end in selected:
        if end - start < 2:
            continue
        region = select_webcam_region(_detect_face_boxes(source, start, end, info), info)
        if region is not None:
            return region
    return None


def _same_box(a: tuple[int, int, int, int], b: tuple[int, int, int, int],
              info: MediaInfo) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (abs(ax + aw / 2 - bx - bw / 2) < info.width * .035 and
            abs(ay + ah / 2 - by - bh / 2) < info.height * .045 and
            abs(aw - bw) < info.width * .06 and abs(ah - bh) < info.height * .07)


def _even_crop(box: tuple[int, int, int, int], info: MediaInfo) -> tuple[int, int, int, int]:
    x, y, w, h = box
    w = min(max(2, (w + 2) // 2 * 2), info.width // 2 * 2)
    h = min(max(2, (h + 2) // 2 * 2), info.height // 2 * 2)
    x = min(max(0, x // 2 * 2), info.width - w)
    y = min(max(0, y // 2 * 2), info.height - h)
    return x, y, w, h


def _border_boxes(frame) -> list[tuple[int, int, int, int]]:
    """Closed, near-rectangular coloured or white outlines along frame edges."""
    import cv2

    height, width = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    masks = [cv2.inRange(hsv, (hue, 90, 85), (min(hue + 19, 179), 255, 255))
             for hue in range(0, 180, 10)]
    # Red wraps around HSV's 0/179 boundary; a split ring is not a contour.
    masks.append(cv2.inRange(hsv, (0, 90, 85), (14, 255, 255)) |
                 cv2.inRange(hsv, (170, 90, 85), (179, 255, 255)))
    masks.append(cv2.inRange(hsv, (0, 0, 190), (179, 40, 255)))
    boxes = []
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if not (width * .06 <= w <= width * .35 and
                    height * .08 <= h <= height * .52 and
                    .65 <= w / h <= 2.1 and
                    (x + w / 2 < width * .28 or x + w / 2 > width * .72)):
                continue
            if cv2.contourArea(contour) < .72 * w * h:
                continue
            polygon = cv2.approxPolyDP(contour, .02 * cv2.arcLength(contour, True), True)
            if not 4 <= len(polygon) <= 8:
                continue
            box = (x, y, w, h)
            if not any(_overlap(box, other) > .75 for other in boxes):
                boxes.append(box)
    return boxes


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    x1 = max(a[0], b[0]); y1 = max(a[1], b[1])
    x2 = min(a[0] + a[2], b[0] + b[2]); y2 = min(a[1] + a[3], b[1] + b[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    return intersection / max(1, min(a[2] * a[3], b[2] * b[3]))
