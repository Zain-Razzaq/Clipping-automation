"""
Which AIs can pick clips on this machine, and are they logged in?
Checked with the CLIs' own status commands: no tokens spent, ~1 s, cached 60 s.
The API and the worker run the same image with the same env/mounts, so what the
page shows is what the worker will use.
"""
import json
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass

from app.config import settings

ORDER = ["claude", "codex", "anthropic_api", "builtin"]
_TTL = 60.0
_cache: tuple[float, list["Provider"]] | None = None


@dataclass
class Provider:
    id: str
    name: str
    detail: str  # what the user sees under the name: account + model, or how to connect
    connected: bool
    is_ai: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


def list_providers(refresh: bool = False) -> list[Provider]:
    global _cache
    if not refresh and _cache and time.time() - _cache[0] < _TTL:
        return _cache[1]
    providers = [_claude(), _codex(), _anthropic_api(), _builtin()]
    _cache = (time.time(), providers)
    return providers


def connected_ids() -> list[str]:
    return [p.id for p in list_providers() if p.connected]


def default_provider() -> str:
    connected = connected_ids()
    if settings.default_llm in connected:
        return settings.default_llm
    return connected[0]  # builtin is always connected and always last


def resolve(requested: str | None) -> tuple[str, str | None]:
    """Provider to actually use + a warning if the requested one isn't connected (anymore)."""
    if requested and requested != "auto":
        if requested in connected_ids():
            return requested, None
        fallback = default_provider()
        return fallback, f"{requested} is not connected; used {fallback} instead."
    return default_provider(), None


def codex_models() -> list[str]:
    """Candidate Codex models, best first: CODEX_MODEL, else the models Codex itself lists in
    its picker (visibility == "list"), ordered by Codex's own priority. The cache also holds
    hidden / plan-restricted models, so never just take the first entry."""
    if settings.codex_model:
        return [settings.codex_model]
    cache = os.path.join(os.environ.get("CODEX_HOME", os.path.expanduser("~/.codex")), "models_cache.json")
    try:
        with open(cache) as f:
            data = json.load(f)
        models = data.get("models", data) if isinstance(data, dict) else data
        listed = [m for m in models if m.get("visibility") == "list" and m.get("slug")]
        return [m["slug"] for m in sorted(listed, key=lambda m: m.get("priority", 99))]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def codex_model() -> str:
    candidates = codex_models()
    return candidates[0] if candidates else ""


def _run(cmd: list[str]) -> subprocess.CompletedProcess | None:
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _claude() -> Provider:
    model = settings.claude_model or "CLI default model"
    if not shutil.which("claude"):
        return Provider("claude", "Claude", "Claude Code CLI not installed", False)
    proc = _run(["claude", "auth", "status"])
    try:
        status = json.loads(proc.stdout) if proc else {}
    except ValueError:
        status = {}
    if status.get("loggedIn") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        plan = str(status.get("subscriptionType") or "").title()
        return Provider("claude", "Claude", f"Claude {plan} subscription · {model}".replace("  ", " "), True)
    return Provider("claude", "Claude", "Not connected: run `claude setup-token`, set CLAUDE_CODE_OAUTH_TOKEN", False)


def _codex() -> Provider:
    if not shutil.which("codex"):
        return Provider("codex", "Codex", "Codex CLI not installed", False)
    proc = _run(["codex", "login", "status"])
    text = ((proc.stdout + proc.stderr) if proc else "").strip().lower()
    if proc and proc.returncode == 0 and "logged in" in text:
        account = "ChatGPT subscription" if "chatgpt" in text else "OpenAI API key"
        return Provider("codex", "Codex", f"{account} · {codex_model() or 'default model'}", True)
    return Provider("codex", "Codex", "Not connected: run `codex login`", False)


def _anthropic_api() -> Provider:
    if settings.anthropic_api_key:
        return Provider("anthropic_api", "Claude API", f"Anthropic API key · {settings.anthropic_model}", True)
    return Provider("anthropic_api", "Claude API", "Not connected: set ANTHROPIC_API_KEY", False)


def _builtin() -> Provider:
    return Provider("builtin", "Built-in", "No AI: picks the loudest, fastest, punchiest moments", True, is_ai=False)
