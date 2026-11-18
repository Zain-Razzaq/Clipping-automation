"""Per-job Claude Console API keys. Never persist in the job database or logs."""
import requests
from fastapi import HTTPException, Request

KEY_TTL_SECONDS = 24 * 60 * 60


def redis_key(job_id: str) -> str:
    return f"claude-key:{job_id}"


def require_secure_transport(request: Request) -> None:
    if request.url.scheme != "https" and request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(403, "A secure HTTPS connection is required to send an API key")


def verify_api_key(key: str) -> None:
    """A model-list request checks the key without consuming generation tokens."""
    if not key or not key.startswith("sk-ant-") or len(key) > 512:
        raise HTTPException(400, "Enter a Claude Console API key")
    try:
        response = requests.get(
            "https://api.anthropic.com/v1/models",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            params={"limit": 1}, timeout=12,
        )
    except requests.RequestException:
        raise HTTPException(503, "Could not reach Anthropic; try again") from None
    if response.status_code in (401, 403):
        raise HTTPException(401, "Claude Console API key was rejected")
    if response.status_code != 200:
        raise HTTPException(503, "Could not verify the Claude Console API key")
