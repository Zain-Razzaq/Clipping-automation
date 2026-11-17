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

    # --- highlight detection: which AI picks the clips ---
    # Connected AIs are detected automatically and shown on the page; the user picks one per job.
    #   claude        -> `claude -p` on your Claude subscription (Docker: CLAUDE_CODE_OAUTH_TOKEN)
    #   codex         -> `codex exec` on your ChatGPT subscription (Docker: mounts ~/.codex)
    #   anthropic_api -> Anthropic API (ANTHROPIC_API_KEY)
    #   builtin       -> no AI; loud / fast / punchy moments (always available, also the fallback)
    default_llm: str = "auto"  # auto = first connected of claude, codex, anthropic_api, builtin
    claude_model: str = ""  # e.g. "sonnet" / "opus"; empty = CLI default
    codex_model: str = ""  # e.g. "gpt-5.6-sol"; empty = first model your Codex account offers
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
