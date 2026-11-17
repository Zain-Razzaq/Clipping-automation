"""
Caption looks. Each preset is a complete design: font, colours, outline,
animation and words-per-line. Fonts live in assets/fonts (OFL/Apache).

Sizes are libass font sizes on a 1080x1920 canvas. libass draws glyphs smaller
than the nominal size (it fits ascent+descent into it), so ~140 gives ~85 px
capital letters, the size of viral Shorts/TikTok captions.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class CaptionStyle:
    name: str
    font: str
    size: int
    mode: str = "pop"  # pop = word-by-word pop highlight | karaoke = colour sweep | fade = calm
    text_color: str = "#FFFFFF"
    highlights: tuple[str, ...] = ("#FFE600",)  # active-word colours, cycled per line
    emphasis_color: str = "#FF3B3B"  # LLM-chosen punch words
    outline: float = 10.0
    outline_color: str = "#000000"
    shadow: float = 6.0
    shadow_alpha: int = 0x50  # 0 = opaque, 255 = invisible
    uppercase: bool = True
    max_words: int = 3
    max_chars: int = 11
    reveal: bool = False  # words appear only when they are spoken
    pop_peak: int = 120  # % scale at the top of the pop
    pop_settle: int = 110  # % scale while the word is active
    tilt: float = 0.0  # alternating rotation per line, degrees
    glow: bool = False  # coloured blurred outline on the active word
    hook_font: str = "Montserrat ExtraBold"


STYLES: dict[str, CaptionStyle] = {
    # Bold white words, the spoken word pops yellow/green. The classic viral look.
    "hormozi": CaptionStyle(
        name="hormozi", font="Montserrat Black", size=150,
        highlights=("#FFE600", "#3CFF5A"), emphasis_color="#FF4040",
    ),
    # Chunky cartoon font, words bounce in one by one, colourful, slight tilt.
    "beast": CaptionStyle(
        name="beast", font="Luckiest Guy", size=160, highlights=("#FFD400", "#33E1FF", "#FF4FD8"),
        emphasis_color="#FF3030", outline=12, shadow=9, shadow_alpha=0x20, max_words=2, max_chars=11,
        reveal=True, pop_peak=130, pop_settle=114, tilt=3.0,
    ),
    # Tall condensed type with a neon glow on the spoken word.
    "neon": CaptionStyle(
        name="neon", font="Anton", size=170, highlights=("#39FF14", "#00F0FF"), emphasis_color="#FF2BD6",
        outline=8, shadow=0, max_words=3, max_chars=15, glow=True, pop_peak=116, pop_settle=106,
    ),
    # Smooth left-to-right colour sweep that follows the voice.
    "karaoke": CaptionStyle(
        name="karaoke", font="Poppins Black", size=130, mode="karaoke", highlights=("#00E5FF",),
        outline=9, shadow=5, max_words=3, max_chars=16,
    ),
    # Calm sentence-case subtitles for serious / emotional content.
    "minimal": CaptionStyle(
        name="minimal", font="Poppins ExtraBold", size=92, mode="fade", highlights=("#FFFFFF",),
        outline=5, shadow=7, shadow_alpha=0x40, uppercase=False, max_words=5, max_chars=24,
    ),
}


def get_style(name: str) -> CaptionStyle:
    return STYLES.get(name, STYLES["hormozi"])
