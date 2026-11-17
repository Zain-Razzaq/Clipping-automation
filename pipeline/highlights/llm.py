"""
The LLM call. Two interchangeable back ends, same JSON out:

subscription_cli -> `claude -p` (your Claude Pro/Max plan, no API cost).
    On the host it uses your normal login. In Docker set CLAUDE_CODE_OAUTH_TOKEN
    (create it once with `claude setup-token`).
api_key -> Anthropic Messages API with forced tool use (for unattended cloud deploys).
"""
import json
import os
import re
import subprocess

from app.config import settings
from pipeline.highlights.prompt import SCHEMA


def ask_llm(instructions: str, transcript_payload: str) -> dict:
    if settings.llm_mode == "subscription_cli":
        return _claude_cli(instructions, transcript_payload)
    if settings.llm_mode == "api_key":
        return _anthropic_api(instructions, transcript_payload)
    raise ValueError(f"LLM_MODE={settings.llm_mode} does not use an LLM")


def _claude_cli(instructions: str, payload: str) -> dict:
    cmd = [
        "claude", "-p", instructions,
        "--output-format", "json",
        "--json-schema", json.dumps(SCHEMA),
        "--tools", "",
        "--max-turns", "4",
        "--no-session-persistence",
    ]
    if settings.claude_model:
        cmd += ["--model", settings.claude_model]

    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)  # an empty key would override the subscription login

    proc = subprocess.run(
        cmd, input=payload, capture_output=True, text=True, timeout=settings.llm_timeout_seconds, env=env
    )
    if proc.returncode != 0:
        raise RuntimeError(f"claude CLI: {_cli_error(proc.stdout, proc.stderr)}")

    response = json.loads(proc.stdout)
    if response.get("is_error") or response.get("subtype") != "success":
        raise RuntimeError(f"claude CLI: {_cli_error(proc.stdout, proc.stderr)}")

    structured = response.get("structured_output")
    if structured is None:
        structured = _parse_json_text(response.get("result", ""))
    return structured


def _anthropic_api(instructions: str, payload: str) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    message = client.messages.create(
        model=settings.anthropic_model,
        max_tokens=4096,
        tools=[{"name": "return_clips", "description": "Return the chosen clips.", "input_schema": SCHEMA}],
        tool_choice={"type": "tool", "name": "return_clips"},
        messages=[{"role": "user", "content": f"{instructions}\n\nTRANSCRIPT:\n{payload}"}],
    )
    for block in message.content:
        if block.type == "tool_use":
            return block.input
    raise RuntimeError("Anthropic API returned no tool_use block")


def _cli_error(stdout: str, stderr: str) -> str:
    """Pull the human message out of the CLI's JSON result (e.g. 'Not logged in')."""
    try:
        message = str(json.loads(stdout).get("result", "")).strip()
    except (ValueError, AttributeError):
        message = (stderr or stdout).strip()[-300:]
    if "not logged in" in message.lower() or "/login" in message.lower():
        message += " - set CLAUDE_CODE_OAUTH_TOKEN (run `claude setup-token`) or use LLM_MODE=api_key"
    return message or "unknown error"


def _parse_json_text(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise RuntimeError(f"LLM returned no JSON: {text[:300]}")
    return json.loads(match.group(0))
