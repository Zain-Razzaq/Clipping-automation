"""
The LLM call. Interchangeable back ends, same JSON out:

claude        -> `claude -p` on your Claude subscription (Docker: CLAUDE_CODE_OAUTH_TOKEN,
                 created once with `claude setup-token`)
codex         -> `codex exec` on your ChatGPT subscription (Docker: ~/.codex mounted)
anthropic_api -> Anthropic Messages API with forced tool use (unattended cloud deploys)
"""
import json
import os
import re
import subprocess
import tempfile

from app.config import settings
from pipeline.highlights.prompt import SCHEMA
from pipeline.highlights.providers import codex_models


def ask_llm(provider: str, instructions: str, transcript_payload: str,
            api_key: str | None = None) -> dict:
    if provider == "claude":
        return _claude_cli(instructions, transcript_payload)
    if provider == "codex":
        return _codex_cli(instructions, transcript_payload)
    if provider == "anthropic_api":
        return _anthropic_api(instructions, transcript_payload, api_key=api_key)
    raise ValueError(f"{provider} is not an LLM provider")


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
        raise RuntimeError(f"claude CLI: {_claude_error(proc.stdout, proc.stderr)}")

    response = json.loads(proc.stdout)
    if response.get("is_error") or response.get("subtype") != "success":
        raise RuntimeError(f"claude CLI: {_claude_error(proc.stdout, proc.stderr)}")

    structured = response.get("structured_output")
    if structured is None:
        structured = _parse_json_text(response.get("result", ""))
    return structured


def _codex_cli(instructions: str, payload: str) -> dict:
    """Read-only sandbox, ephemeral session, strict JSON schema; transcript arrives on stdin.
    If the plan rejects a model, the next model Codex lists is tried automatically."""
    candidates = codex_models()[:3] or [""]
    last_error = ""
    for model in candidates:
        try:
            return _codex_once(instructions, payload, model)
        except RuntimeError as exc:
            last_error = str(exc)
            if "not supported" not in last_error and "model_not_found" not in last_error:
                raise
    raise RuntimeError(last_error)


def _codex_once(instructions: str, payload: str, model: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        schema_path = os.path.join(tmp, "schema.json")
        out_path = os.path.join(tmp, "answer.json")
        with open(schema_path, "w") as f:
            json.dump(SCHEMA, f)

        cmd = [
            "codex", "exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only",
            "--color", "never", "-C", tmp, "--output-schema", schema_path, "-o", out_path,
        ]
        if model:
            cmd += ["-m", model]
        cmd.append(instructions + "\nThe transcript is on stdin. Do not run commands or read files; "
                                  "answer only from the transcript.")

        proc = subprocess.run(
            cmd, input=payload, capture_output=True, text=True, timeout=settings.llm_timeout_seconds, cwd=tmp
        )
        if proc.returncode != 0 or not os.path.exists(out_path):
            raise RuntimeError(f"codex CLI: {_codex_error(proc.stdout + proc.stderr)}")
        with open(out_path) as f:
            return _parse_json_text(f.read())


def _anthropic_api(instructions: str, payload: str, api_key: str | None = None) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or settings.anthropic_api_key)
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


def _claude_error(stdout: str, stderr: str) -> str:
    """Pull the human message out of the CLI's JSON result (e.g. 'Not logged in')."""
    try:
        message = str(json.loads(stdout).get("result", "")).strip()
    except (ValueError, AttributeError):
        message = (stderr or stdout).strip()[-300:]
    if "not logged in" in message.lower() or "/login" in message.lower():
        message += " - set CLAUDE_CODE_OAUTH_TOKEN (run `claude setup-token`)"
    return message or "unknown error"


def _codex_error(output: str) -> str:
    """Codex prints 'ERROR: {json}' lines; surface the API's message."""
    for line in reversed(output.splitlines()):
        if line.startswith("ERROR:"):
            try:
                return json.loads(line[6:].strip())["error"]["message"]
            except (ValueError, KeyError, TypeError):
                return line[6:].strip()[:300]
    return output.strip()[-300:] or "unknown error"


def _parse_json_text(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise RuntimeError(f"LLM returned no JSON: {text[:300]}")
    return json.loads(match.group(0))
