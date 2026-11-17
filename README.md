# Viral Clipper

Long video in → short, captioned, punchy vertical clips out.

1. **Transcribe** with word-level timing (faster-whisper, local, free)
2. **Find the moments**: an AI reads the transcript plus *loud moments* (laughter, applause,
   shouting) and picks the best self-contained 20–55 s clips. Each one gets a hook title, punch words
   and sound-effect cues.
3. **Snap** every clip to real word boundaries (no cut-off words), drop overlaps, keep the best N
4. **Reframe** to 9:16 with **speaker tracking**: the virtual camera follows the face and glides to
   re-centre. Falls back to a full-frame + blurred background layout when there's no face.
5. **Animated captions** (word-by-word pop, colour highlights, punch-word colours, karaoke sweep, …)
   plus a **hook title** that pops in at the top
6. **Audio**: voice cleanup (high-pass, compression), loudness to -14 LUFS (the Shorts/Reels/TikTok
   target), timed **SFX**, optional music bed that ducks under the voice
7. All of it in **one ffmpeg pass** per clip: one high-quality encode, no generation loss

## AI that picks the clips

The page shows every AI and whether it's connected (checked live, no tokens spent). With more than
one connected, the user picks per job; with none, the built-in picker is used. If the chosen AI
fails mid-job, the built-in picker takes over and the job shows a warning.

| AI | Uses | Connect it |
|---|---|---|
| Claude | your Claude subscription (`claude -p`) | `claude setup-token` → `CLAUDE_CODE_OAUTH_TOKEN` in `.env` |
| Codex | your ChatGPT subscription (`codex exec`) | `codex login` on your Mac; compose mounts `~/.codex` |
| Claude API | pay-per-use API key | `ANTHROPIC_API_KEY` in `.env` |
| Built-in | no AI: loudness + pace + punctuation | always on |

Models: `CLAUDE_MODEL` (e.g. `opus`), `CODEX_MODEL` (empty = the models Codex lists for your plan,
tried in order), `ANTHROPIC_MODEL`. `DEFAULT_LLM` sets the pre-selected one (`auto` = first connected).

## Caption styles

| style | look |
|---|---|
| `hormozi` | Montserrat Black, bold white, spoken word pops yellow/green, punch words red |
| `beast` | Luckiest Guy, words bounce in one by one, colourful, slight tilt |
| `neon` | Anton, tall condensed type, neon glow on the spoken word |
| `karaoke` | Poppins Black, colour sweeps across each word with the voice |
| `minimal` | Poppins, calm sentence-case subtitles for serious content |

## Run it

### Docker (the deployable way)
```bash
cp .env.example .env
claude setup-token          # Claude: paste the token into CLAUDE_CODE_OAUTH_TOKEN in .env
codex login                 # Codex: ChatGPT login, picked up automatically
docker compose up -d --build
open http://localhost:8000  # web UI; API docs at /docs
```

### Straight on your Mac (fastest for trying styles)
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m scripts.clip_file my_video.mp4 --clips 5 --style beast
.venv/bin/python -m scripts.clip_file my_video.mp4 --style neon --layout blur --music
```
Transcripts and Claude's picks are cached in `<video>_work/`, so re-rendering the same video in
another style takes seconds and doesn't call Claude again.

## Project layout
```
app/        FastAPI: upload / link → job, status, clips, web UI (app/static/index.html)
worker/     arq queue worker (runner.py = DB + storage glue around the pipeline)
pipeline/   the product. Plain functions, no web/DB code:
  orchestrator.py   whole flow + caching
  transcribe.py     faster-whisper, word timestamps
  audio_analysis.py loudness curve → laughter/applause/reaction peaks
  highlights/       LLM prompt + schema, Claude CLI/API call, heuristic fallback, refine/snap
  layout.py         speaker tracking crop / blur layout
  captions/         styles, line chunking, .ass animation builder
  sfx.py            cue → timed SFX (library or ElevenLabs)
  render.py         the single ffmpeg pass (video + voice chain + sfx + music)
storage/    storage interface (local today; add s3.py later)
scripts/    clip_file.py (CLI), generate_sfx.py (rebuilds assets/sfx)
assets/     fonts (OFL/Apache), sfx library, music/ (drop royalty-free tracks here)
```

## Options per job
`captions`, `caption_style`, `hook_title`, `sfx`, `music`, `layout` (auto|crop|blur),
`max_clips` (1–15), `clip_seconds` (10–90, target length).

## Upgrading quality
- **Transcription accuracy**: `WHISPER_MODEL_SIZE=large-v3-turbo` (slower on CPU)
- **SFX**: `SFX_MODE=elevenlabs` + `ELEVENLABS_API_KEY` generates a custom sound per moment
  from Claude's description; or replace files in `assets/sfx/` with your own (same names)
- **Music**: put royalty-free tracks in `assets/music/` and tick "Background music"

## Deploying elsewhere
| Change | What to touch |
|---|---|
| Railway / any host | same image, 2 services (`ROLE=api`, `ROLE=worker`) + managed Postgres & Redis; set `DATABASE_URL`, `REDIS_URL` |
| Unattended cloud | `ANTHROPIC_API_KEY` (Claude API), or keep `CLAUDE_CODE_OAUTH_TOKEN` / a Codex login |
| Local disk → S3/R2 | add `storage/s3.py`, set `STORAGE_BACKEND` |
| Hosted transcription | implement `hosted` branch in `pipeline/transcribe.py` |
