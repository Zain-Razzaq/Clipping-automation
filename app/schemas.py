from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class JobCreateResponse(BaseModel):
    job_id: str
    status: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    cancel_requested: bool | None = False
    progress: int
    step_current: float | None = None
    step_total: float | None = None
    step_unit: str | None = None
    step_detail: str | None = None
    error: str | None = None
    warnings: str | None = None
    source_url: str | None = None
    caption_style: str
    layout: str
    want_captions: bool
    hook_title: bool
    want_sfx: bool
    want_music: bool
    want_webcam: bool = False
    webcam_mode: str = "floating"
    webcam_position: str = "top"
    max_clips: int
    clip_seconds: int
    language: str | None = None
    llm: str | None = None
    llm_used: str | None = None
    created_at: datetime

    @field_validator("want_webcam", mode="before")
    @classmethod
    def default_legacy_webcam_to_off(cls, value):
        return bool(value)

    @field_validator("webcam_mode", mode="before")
    @classmethod
    def default_legacy_webcam_mode(cls, value):
        return value or "floating"

    @field_validator("webcam_position", mode="before")
    @classmethod
    def default_legacy_webcam_position(cls, value):
        return value or "top"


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
