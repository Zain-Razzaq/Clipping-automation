from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- infra (always env-driven so the same image runs anywhere) ---
    database_url: str = "postgresql+psycopg://clipper:clipper@localhost:5432/clipper"
    redis_url: str = "redis://localhost:6379/0"
    storage_backend: str = "local"
    storage_path: str = str(PROJECT_ROOT / "storage")

    # --- highlight detection ---
    # subscription_cli: `claude -p` on your Claude Pro/Max login (CLAUDE_CODE_OAUTH_TOKEN in Docker)
    # api_key: Anthropic API with ANTHROPIC_API_KEY
    # heuristic: no LLM; picks loud/dense moments (offline fallback)
    llm_mode: str = "subscription_cli"
    claude_model: str = ""  # e.g. "sonnet" / "opus"; empty = CLI default
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5"
    llm_timeout_seconds: int = 420

    # --- transcription ---
    transcribe_mode: str = "local_whisper"
    whisper_model_size: str = "small"  # small = fast on CPU; large-v3-turbo = best accuracy
    whisper_compute_type: str = "int8"
    whisper_language: str = ""  # e.g. "en"; empty = detect automatically

    # --- sound effects ---
    sfx_mode: str = "library"  # library | elevenlabs
    elevenlabs_api_key: str = ""
    elevenlabs_model: str = "eleven_text_to_sound_v3"

    # --- defaults for new jobs ---
    max_clips_per_job: int = 5
    clip_duration_seconds: int = 30
    caption_style: str = "hormozi"
    layout: str = "auto"  # auto | crop | blur

    # --- encoding ---
    x264_preset: str = "medium"
    x264_crf: int = 18

    fonts_dir: str = str(PROJECT_ROOT / "assets" / "fonts")
    sfx_dir: str = str(PROJECT_ROOT / "assets" / "sfx")
    music_dir: str = str(PROJECT_ROOT / "assets" / "music")


settings = Settings()
