from datetime import datetime

from pydantic import BaseModel, ConfigDict


class JobCreateResponse(BaseModel):
    job_id: str
    status: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    progress: int
    error: str | None = None
    warnings: str | None = None
    source_url: str | None = None
    caption_style: str
    layout: str
    want_captions: bool
    want_sfx: bool
    want_music: bool
    max_clips: int
    clip_seconds: int
    language: str | None = None
    llm: str | None = None
    llm_used: str | None = None
    created_at: datetime


class ClipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    index: int
    start_seconds: float
    end_seconds: float
    title: str | None = None
    category: str | None = None
    score: float | None = None
    reason: str | None = None
    layout: str | None = None
    sfx: str | None = None
    url: str = ""
