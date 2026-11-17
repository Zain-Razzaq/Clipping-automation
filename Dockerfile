# One image, two roles (ROLE=api | ROLE=worker). Same image runs on Docker
# Compose, Railway, or any VPS; only env vars change.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models \
    ROLE=api

# ffmpeg (+libass for captions), fontconfig + Noto (fallback glyphs for Urdu/Hindi/Arabic captions),
# Node for the Claude Code CLI
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg fontconfig fonts-noto-core nodejs npm ca-certificates curl libglib2.0-0 \
    && npm install -g @anthropic-ai/claude-code @openai/codex \
    && npm cache clean --force \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN chmod +x entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
