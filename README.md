# Viral Clipper

Long video in → short, captioned, punchy vertical clips out.

1. **Transcribe** with word-level timing (faster-whisper, local, free)
2. **Find the moments**: an AI reads the transcript plus *loud moments* (laughter, applause,
   shouting) and picks the best self-contained 20–55 s clips. Each one gets a hook title, punch words
   and sound-effect cues.
3. **Snap** every clip to real word boundaries (no cut-off words), drop overlaps, keep the best N
4. **Reframe** to 9:16 with **speaker tracking** in auto mode. The virtual camera
   follows the face and glides to re-centre; it falls back to full-frame + blur
   when no face is visible. With **Crop** selected, the optional **Streamer
   webcam** switch extracts a persistent source camera region. **Floating
   corner** (default) fills the portrait frame with gameplay and overlays the
   extracted camera at the upper right. **Split screen** reserves 35% of the
   frame for a full-width streamer panel, either on top or bottom, and gives
   the other 65% to gameplay. Both exclude the baked-in webcam from the main
   gameplay crop and have no empty letterbox space. If detection fails,
   centered Crop framing is used and the job reports a warning.
5. **Animated captions** (word-by-word pop, colour highlights, punch-word colours, karaoke sweep, …)
   plus a **hook title** that pops in at the top
6. **Audio**: voice cleanup (high-pass, compression), loudness to -14 LUFS (the Shorts/Reels/TikTok
   target), timed **SFX**, optional music bed that ducks under the voice
7. All of it in **one ffmpeg pass** per clip: one high-quality encode, no generation loss

## AI that picks the clips

The page shows every AI and whether it's connected (checked live, no tokens spent). With more than
one connected, the user picks per job; with none, the built-in picker is used. If the chosen AI
fails mid-job, the built-in picker takes over and the job shows a warning.

**End-user Claude connection:** Click **Connect your Claude API key** on the page, get a key
from [Claude Console](https://platform.claude.com/settings/keys), and paste it into the
password field. Verification lists models without generating text. The key stays only in the
current browser tab and is sent with the selected Claude API job over HTTPS (localhost HTTP is
allowed for local development). The API holds it in a job-specific Redis entry for up to 24 h,
removes it when the worker starts, and never writes it to PostgreSQL or the transcript cache.
A Claude.ai Pro/Max subscription is **not** an app login or API key; Anthropic requires
third-party applications to use Console API keys or linked billing. The `claude` CLI option
below is for a local operator's own setup, not a connection flow for end users.
**Do not expose this app publicly yet:** it has no app-level user accounts,
so jobs and operator-connected pickers are shared. Add authentication and HTTPS before
multi-user deployment.

| AI | Uses | Connect it |
|---|---|---|
| Claude CLI | local operator's own Claude Code (`claude -p`), **not for end-user sign-in** | local-only `claude setup-token` → `CLAUDE_CODE_OAUTH_TOKEN` in `.env` |
| Codex | your ChatGPT subscription (`codex exec`) | `codex login` on your Mac; compose mounts `~/.codex` |
| Claude API | end user's own pay-as-you-go Console key | **Connect your Claude API key** on the page (or `ANTHROPIC_API_KEY` for operator use) |
| Built-in | no AI: loudness + pace + punctuation | always on |

Models: `CLAUDE_MODEL` (e.g. `opus`), `CODEX_MODEL` (empty = the models Codex lists for your plan,
tried in order), `ANTHROPIC_MODEL`. `DEFAULT_LLM` sets the pre-selected one (`auto` = first connected).

## Jobs, refresh, and stopping

Jobs and finished clips live in PostgreSQL/storage, not in the browser tab. The main
page shows a compact list of **All** jobs (paginated behind the scenes) or **Active**
ones; it refreshes every five seconds while visible. Open a job's `/job/<id>` page for
its live step details, settings, warnings, stop button, video players, and downloads.
That detail URL can be reopened after a refresh. Closing the tab does not stop work.
The current-step bar shows measured bytes/total bytes for downloads, audio time for
extraction/transcription, audio windows for loudness analysis, clip count plus encode
progress for rendering, and saved clips.
The overall percentage is approximate. AI clip selection has no reliable total, so its
bar is indeterminate instead of inventing a percentage. Older in-flight jobs started
by an earlier worker image have no per-step measurements.
The form stays available while videos run.
The worker processes up to **two videos concurrently**, each in a separate process;
additional jobs wait in the queue. **Stop** cancels a queued job or terminates the
running video's process group (including ffmpeg) without affecting another video.
Failed downloads are **not** automatically retried. There is no separate download
size/time cap, but the entire job has a four-hour timeout.

These are **instance-wide** jobs: without user accounts, anyone who can access the app
can view and stop any job. Add authentication before public multi-user use. Restarting
Docker or the worker is different from refreshing the browser: it can interrupt an
active job, so deploy new images when active jobs are finished.

## Caption styles

| style | look |
|---|---|
| `hormozi` | Montserrat Black, bold white, spoken word pops yellow/green, punch words red |
| `beast` | Luckiest Guy, words bounce in one by one, colourful, slight tilt |
| `neon` | Anton, tall condensed type, neon glow on the spoken word |
| `karaoke` | Poppins Black, colour sweeps across each word with the voice |
| `minimal` | Poppins, calm sentence-case subtitles for serious content |
| `cinematic` | Bebas Neue, tall film-title type with restrained gold highlights |
| `editorial` | DM Serif Display, warm sentence-case storytelling type |
| `marker` | Permanent Marker, hand-drawn lettering with pink/cyan pops |
| `terminal` | Space Mono Bold, green glowing tech/gaming captions |

## Run it

### Docker (the deployable way)
```bash
cp .env.example .env
claude setup-token          # Claude: paste the token into CLAUDE_CODE_OAUTH_TOKEN in .env
codex login                 # Codex: ChatGPT login, picked up automatically
docker compose up -d --build --force-recreate  # rebuild API + worker from current source
open http://localhost:8000  # web UI; API docs at /docs
```
The Python code is baked into the image (not live-mounted). After any code change, run
`docker compose up -d --build --force-recreate` again; plain `docker compose up -d`
may keep the previous code in both the API and worker containers.

### Straight on your Mac (fastest for trying styles)
```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m scripts.clip_file my_video.mp4 --clips 5 --style beast
.venv/bin/python -m scripts.clip_file my_video.mp4 --style neon --layout blur --music
.venv/bin/python -m scripts.clip_file my_video.mp4 --layout crop --webcam  # floating corner
.venv/bin/python -m scripts.clip_file my_video.mp4 --layout crop --webcam --webcam-mode split --webcam-position bottom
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
  layout.py         speaker tracking crop / blur / webcam selection
  webcam_composition.py  full-bleed floating overlay or 35/65 split panels
  webcam_detection.py  locate a persistent source-camera border or side face
  captions/         styles, line chunking, .ass animation builder
  sfx.py            cue → timed SFX (library or ElevenLabs)
  render.py         the single ffmpeg pass (video + voice chain + sfx + music)
storage/    storage interface (local today; add s3.py later)
scripts/    clip_file.py (CLI), generate_sfx.py (rebuilds assets/sfx)
assets/     fonts (OFL/Apache), sfx library, music/ (drop royalty-free tracks here)
```

## Options per job
`captions`, `caption_style`, `hook_title`, `sfx`, `music`, `layout`
(auto|crop|blur), `webcam` (off by default; available only with Crop),
`webcam_mode` (`floating` default or `split`), and `webcam_position` (`top`
or `bottom`, for split only), `max_clips` (1–15), `clip_seconds` (10–90).
With Crop + webcam, the main crop excludes the source webcam; floating fills
the canvas with gameplay and adds a corner overlay, while split uses a 35/65
edge-to-edge panel layout. Auto and Full frame + blur never duplicate the webcam.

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
