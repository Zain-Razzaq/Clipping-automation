"""Highlight data shapes shared by the LLM picker, the heuristic picker and the renderer."""
from dataclasses import asdict, dataclass, field

# Every effect here has a matching assets/sfx/<name>.wav (built by scripts/generate_sfx.py).
EFFECTS = ["whoosh", "pop", "ding", "boom", "riser", "scratch", "glitch"]
CATEGORIES = ["funny", "intense", "emotional", "insightful", "shocking", "story"]


@dataclass
class SfxCue:
    at: float  # absolute seconds in the SOURCE video
    effect: str
    description: str = ""


@dataclass
class Highlight:
    start: float
    end: float
    title: str
    reason: str = ""
    category: str = "story"
    score: float = 5.0
    emphasis_words: list[str] = field(default_factory=list)
    sfx: list[SfxCue] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Highlight":
        cues = [SfxCue(**c) for c in data.get("sfx", []) if c.get("effect") in EFFECTS]
        return cls(
            start=float(data["start"]),
            end=float(data["end"]),
            title=str(data.get("title", "")).strip(),
            reason=str(data.get("reason", "")),
            category=data.get("category", "story"),
            score=float(data.get("score", 5)),
            emphasis_words=[str(w) for w in data.get("emphasis_words", [])][:8],
            sfx=cues,
        )
