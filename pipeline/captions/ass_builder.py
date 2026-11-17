"""
Builds the .ass subtitle file that libass burns into the video.

Animations:
- each line slides up + fades in
- the word being spoken pops (scale 100 -> peak -> settle) in a highlight colour
- LLM emphasis words get their own colour and a bigger pop
- 'reveal' styles show words only as they are spoken
- karaoke style sweeps colour across each word in time with the voice
- the hook title pops in at the top in a white box, then fades out
"""
from pipeline.captions.chunking import chunk_end_times, chunk_words, display_text, normalize, words_in_clip
from pipeline.captions.styles import CaptionStyle
from pipeline.transcribe import Word

CENTER_X = 540
HOOK_SECONDS = 3.2


def build_ass(words: list[Word], clip_start: float, clip_end: float, style: CaptionStyle,
              caption_y: int, hook_text: str | None = None, hook_y: int = 300,
              emphasis: list[str] | None = None, captions: bool = True) -> str:
    duration = clip_end - clip_start
    events: list[str] = []

    if captions:
        emph = {normalize(e) for e in (emphasis or []) if normalize(e)}
        clip_words = words_in_clip(words, clip_start, clip_end)
        chunks = chunk_words(clip_words, style.max_words, style.max_chars)
        ends = chunk_end_times(chunks, duration)
        for k, (chunk, end) in enumerate(zip(chunks, ends)):
            events += _chunk_events(chunk, end, k, style, caption_y, emph)

    if hook_text:
        events.append(_hook_event(hook_text, min(HOOK_SECONDS, duration), hook_y))

    return _header(style) + "\n".join(events) + "\n"


def _chunk_events(chunk: list[Word], end: float, k: int, style: CaptionStyle,
                  y: int, emph: set[str]) -> list[str]:
    color = _bgr(style.highlights[k % len(style.highlights)])
    tilt = f"\\frz{style.tilt if k % 2 == 0 else -style.tilt:g}" if style.tilt else ""
    enter = f"\\move({CENTER_X},{y + 26},{CENTER_X},{y},0,120)\\fad(90,0)"
    hold = f"\\pos({CENTER_X},{y})"

    if style.mode == "karaoke":
        return [_dialogue(chunk[0].start, end, "Karaoke", f"{{\\an5{enter}{tilt}}}" + _karaoke_text(chunk, style))]
    if style.mode == "fade":
        text = " ".join(display_text(w.text, style.uppercase) for w in chunk)
        return [_dialogue(chunk[0].start, end, "Caption", f"{{\\an5{hold}\\fad(140,120)}}{text}")]

    events = []
    for i, word in enumerate(chunk):
        start = chunk[0].start if i == 0 else word.start
        stop = chunk[i + 1].start if i + 1 < len(chunk) else end
        if stop - start < 0.04:
            continue
        lead = f"{{\\an5{enter if i == 0 else hold}{tilt}}}"
        events.append(_dialogue(start, stop, "Caption", lead + _pop_text(chunk, i, style, color, emph, tilt)))
    return events


def _pop_text(chunk: list[Word], active: int, style: CaptionStyle, color: str,
              emph: set[str], tilt: str) -> str:
    base = _bgr(style.text_color)
    reset = f"{{\\c{base}\\3c{_bgr(style.outline_color)}\\bord{style.outline:g}\\blur0\\fscx100\\fscy100\\alpha&H00&{tilt}}}"
    parts = []
    for j, w in enumerate(chunk):
        text = display_text(w.text, style.uppercase)
        is_emph = normalize(w.text) in emph
        if j == active:
            c = _bgr(style.emphasis_color) if is_emph else color
            peak, settle = style.pop_peak + (10 if is_emph else 0), style.pop_settle + (6 if is_emph else 0)
            fill = "&HFFFFFF&" if style.glow else c  # neon: white core, coloured glowing outline
            glow = f"\\3c{c}\\bord{style.outline + 4:g}\\blur6" if style.glow else ""
            parts.append(
                f"{{\\c{fill}{glow}\\fscx100\\fscy100\\t(0,70,\\fscx{peak}\\fscy{peak})"
                f"\\t(70,160,\\fscx{settle}\\fscy{settle})}}{text}{reset}"
            )
        elif j > active and style.reveal:
            parts.append(f"{{\\alpha&HFF&}}{text}{reset}")
        elif is_emph and j < active:
            parts.append(f"{{\\c{_bgr(style.emphasis_color)}}}{text}{reset}")
        else:
            parts.append(text)
    return " ".join(parts)


def _karaoke_text(chunk: list[Word], style: CaptionStyle) -> str:
    parts, cursor = [], chunk[0].start
    for w in chunk:
        gap = max(0, round((w.start - cursor) * 100))
        dur = max(1, round((w.end - w.start) * 100))
        lead = f"{{\\k{gap}}}" if gap else ""
        parts.append(f"{lead}{{\\kf{dur}}}{display_text(w.text, style.uppercase)}")
        cursor = w.end
    return " ".join(parts)


def _hook_event(text: str, end: float, y: int) -> str:
    clean = text.replace("{", "").replace("}", "").replace("\\", "").strip()
    if len(clean) > 18:  # break into two balanced lines
        mid = len(clean) // 2
        spaces = [i for i, ch in enumerate(clean) if ch == " "]
        if spaces:
            cut = min(spaces, key=lambda i: abs(i - mid))
            clean = clean[:cut] + "\\N" + clean[cut + 1:]
    anim = "\\fscx40\\fscy40\\t(0,150,\\fscx108\\fscy108)\\t(150,250,\\fscx100\\fscy100)\\fad(0,280)"
    return _dialogue(0.0, end, "Hook", f"{{\\an8\\pos({CENTER_X},{y}){anim}}}{clean}", layer=2)


def _dialogue(start: float, end: float, style: str, text: str, layer: int = 1) -> str:
    return f"Dialogue: {layer},{_ts(start)},{_ts(end)},{style},,0,0,0,,{text}"


def _ts(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _bgr(hex_color: str, alpha: int | None = None) -> str:
    """#RRGGBB -> ASS &HBBGGRR& (or &HAABBGGRR for style lines when alpha given)."""
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    if alpha is None:
        return f"&H{b}{g}{r}&".upper()
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _header(s: CaptionStyle) -> str:
    text, outline = _bgr(s.text_color, 0), _bgr(s.outline_color, 0)
    shadow = _bgr("#000000", s.shadow_alpha)
    kara_fill = _bgr(s.highlights[0], 0)
    fmt = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
           "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
           "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")
    return (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\nYCbCr Matrix: TV.709\n\n[V4+ Styles]\n" + fmt + "\n"
        f"Style: Caption,{s.font},{s.size},{text},{text},{outline},{shadow},0,0,0,0,100,100,1,0,1,"
        f"{s.outline:g},{s.shadow:g},5,60,60,0,1\n"
        f"Style: Karaoke,{s.font},{s.size},{kara_fill},{text},{outline},{shadow},0,0,0,0,100,100,1,0,1,"
        f"{s.outline:g},{s.shadow:g},5,60,60,0,1\n"
        f"Style: Hook,{s.hook_font},116,&H00141414,&H00141414,&H00FFFFFF,&H00000000,0,0,0,0,100,100,0,0,3,"
        "30,0,8,60,60,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
