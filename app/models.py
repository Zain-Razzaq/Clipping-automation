import time
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Mapped, declarative_base, mapped_column, relationship, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
Base = declarative_base()


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=gen_uuid)
    source_url: Mapped[str | None] = mapped_column(String, nullable=True)
    source_key: Mapped[str | None] = mapped_column(String, nullable=True)  # storage key of the upload

    # options
    want_captions: Mapped[bool] = mapped_column(Boolean, default=True)
    caption_style: Mapped[str] = mapped_column(String, default="hormozi")
    hook_title: Mapped[bool] = mapped_column(Boolean, default=True)
    want_sfx: Mapped[bool] = mapped_column(Boolean, default=True)
    want_music: Mapped[bool] = mapped_column(Boolean, default=False)
    want_webcam: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)
    webcam_mode: Mapped[str | None] = mapped_column(String, nullable=True, default="floating")
    webcam_position: Mapped[str | None] = mapped_column(String, nullable=True, default="top")
    layout: Mapped[str] = mapped_column(String, default="auto")
    max_clips: Mapped[int] = mapped_column(Integer, default=5)
    clip_seconds: Mapped[int] = mapped_column(Integer, default=30)
    language: Mapped[str | None] = mapped_column(String, nullable=True)  # None = auto-detect
    llm: Mapped[str | None] = mapped_column(String, nullable=True)  # requested picker; None = default
    llm_used: Mapped[str | None] = mapped_column(String, nullable=True)  # what actually picked the clips
    api_key_required: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)  # never store the key

    # state: queued -> downloading -> analysing -> transcribing -> finding_highlights -> rendering -> done | failed | cancelled
    status: Mapped[str] = mapped_column(String, default="queued")
    cancel_requested: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=False)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    step_current: Mapped[float | None] = mapped_column(Float, nullable=True)
    step_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    step_unit: Mapped[str | None] = mapped_column(String, nullable=True)
    step_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    clips: Mapped[list["Clip"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class Clip(Base):
    __tablename__ = "clips"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=gen_uuid)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    job: Mapped["Job"] = relationship(back_populates="clips")

    index: Mapped[int] = mapped_column(Integer)
    start_seconds: Mapped[float] = mapped_column(Float)
    end_seconds: Mapped[float] = mapped_column(Float)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(String, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    layout: Mapped[str | None] = mapped_column(String, nullable=True)
    sfx: Mapped[str | None] = mapped_column(Text, nullable=True)  # comma-separated effects

    output_key: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


def init_db(retries: int = 30) -> None:
    """Create tables, waiting for the database to accept connections (fixes the startup race)."""
    for attempt in range(retries):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            Base.metadata.create_all(engine)
            _add_missing_columns()
            return
        except OperationalError:
            if attempt == retries - 1:
                raise
            time.sleep(1)


def _add_missing_columns() -> None:
    """Tiny forward-only migration: new nullable model columns get added to existing tables,
    so upgrading never needs a database wipe."""
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing and column.nullable:
                    kind = column.type.compile(engine.dialect)
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {kind}'))
