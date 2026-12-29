"""Minimal zero-dependency Gemini client and v1.1 schema validator for workflow triage."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROMPT_PATH = REPO_ROOT / "prompts" / "triage-v1.md"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

CATEGORIES = ["IT", "HR", "Finance", "Ops", "Unknown"]
PRIORITIES = ["P1", "P2", "P3", "P4", "Unknown"]
QUEUES = [
    "IT Help Desk",
    "IT Infrastructure",
    "IT Security",
    "HR Benefits",
    "HR Payroll",
    "HR Employee Relations",
    "HR Operations",
    "Finance AP",
    "Finance Treasury",
    "Finance Expenses",
    "Finance FP&A",
    "Ops Facilities",
    "Ops Workplace",
    "Needs Triage",
]
ESCALATION_REASONS = [
    "none",
    "safety",
    "security",
    "legal_hr",
    "financial_policy",
    "major_outage",
    "ambiguous",
]

REQUIRED_FIELDS = [
    "category",
    "priority",
    "queue",
    "next_action",
    "confidence",
    "escalate",
    "escalation_reason",
    "reason",
]

# Gemini REST API responseSchema (uppercase OpenAPI-subset type names)
RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "category": {"type": "STRING", "enum": CATEGORIES},
        "priority": {"type": "STRING", "enum": PRIORITIES},
        "queue": {"type": "STRING", "enum": QUEUES},
        "next_action": {"type": "STRING"},
        "confidence": {"type": "NUMBER"},
        "escalate": {"type": "BOOLEAN"},
        "escalation_reason": {"type": "STRING", "enum": ESCALATION_REASONS},
        "reason": {"type": "STRING"},
    },
    "required": REQUIRED_FIELDS,
    "propertyOrdering": REQUIRED_FIELDS,
}


def load_env(env_path: Path | None = None) -> None:
    """Load simple KEY=VALUE pairs from .env without overriding existing os.environ."""
    path = env_path or (REPO_ROOT / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def get_api_config(model_override: str | None = None) -> tuple[str | None, str]:
    """Return (api_key_or_none, model_name) after reading .env."""
    load_env()
    api_key = os.environ.get("GEMINI_API_KEY") or None
    model = model_override or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
    return api_key, model


def load_prompt_template(prompt_path: Path = DEFAULT_PROMPT_PATH) -> str:
    """Load prompt text after the first standalone `---` separator line."""
    text = prompt_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.strip() == "---":
            body = "\n".join(lines[idx + 1 :]).strip()
            break
    else:
        body = text.strip()
    if "{{request}}" not in body:
        raise ValueError(f"Prompt template missing '{{{{request}}}}' placeholder: {prompt_path}")
    return body


def render_prompt(template: str, request_text: str) -> str:
    """Substitute the single request into the prompt template."""
    return template.replace("{{request}}", request_text)


def validate_output(obj: Any) -> list[str]:
    """Validate a parsed triage decision dict against the v1.1 schema. Returns error list."""
    errors: list[str] = []
    if not isinstance(obj, dict):
        return [f"expected JSON object, got {type(obj).__name__}"]

    missing = [k for k in REQUIRED_FIELDS if k not in obj]
    if missing:
        errors.append(f"missing fields: {', '.join(missing)}")

    if obj.get("category") not in CATEGORIES:
        errors.append(f"invalid category: {obj.get('category')!r}")
    if obj.get("priority") not in PRIORITIES:
        errors.append(f"invalid priority: {obj.get('priority')!r}")
    if obj.get("queue") not in QUEUES:
        errors.append(f"invalid queue: {obj.get('queue')!r}")
    if obj.get("escalation_reason") not in ESCALATION_REASONS:
        errors.append(f"invalid escalation_reason: {obj.get('escalation_reason')!r}")

    for text_field in ("next_action", "reason"):
        val = obj.get(text_field)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"{text_field} must be a non-empty string")

    conf = obj.get("confidence")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not (0.0 <= float(conf) <= 1.0):
        errors.append(f"confidence must be a number in [0.0, 1.0], got {conf!r}")

    escalate = obj.get("escalate")
    reason = obj.get("escalation_reason")
    if not isinstance(escalate, bool):
        errors.append(f"escalate must be boolean, got {escalate!r}")
    elif reason in ESCALATION_REASONS:
        if escalate is False and reason != "none":
            errors.append(f"escalate=false requires escalation_reason='none', got {reason!r}")
        elif escalate is True and reason == "none":
            errors.append("escalate=true cannot use escalation_reason='none'")

    return errors


def call_gemini(
    prompt: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
    timeout: int = 60,
    max_attempts: int = 4,
) -> dict[str, Any]:
    """Call Gemini generateContent REST API with structured JSON output.

    Retries transient capacity/network failures (HTTP 500/502/503/504,
    timeouts) with backoff. Quota errors (HTTP 429) are not retried:
    retrying cannot restore an exhausted daily quota.
    """
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    body = json.dumps(payload).encode("utf-8")
    backoff_seconds = [5, 15, 30]
    raw_body = ""

    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_body = resp.read().decode("utf-8")
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code not in (500, 502, 503, 504) or attempt == max_attempts:
                raise RuntimeError(f"Gemini HTTP {exc.code}: {detail}") from None
            wait = backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)]
            print(
                f"  Gemini HTTP {exc.code} (attempt {attempt}/{max_attempts}); retrying in {wait}s...",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == max_attempts:
                raise RuntimeError(f"Gemini network error after {max_attempts} attempts: {exc}") from None
            wait = backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)]
            print(
                f"  Gemini network error (attempt {attempt}/{max_attempts}): {exc}; retrying in {wait}s...",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(wait)

    envelope = json.loads(raw_body)
    try:
        text = envelope["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"Unexpected Gemini response shape: {raw_body[:500]}") from exc

    return json.loads(text)


def triage_request(
    request_text: str,
    prompt_path: Path = DEFAULT_PROMPT_PATH,
    model: str | None = None,
) -> dict[str, Any]:
    """Run one request through the configured prompt and Gemini model."""
    api_key, resolved_model = get_api_config(model)
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing. Copy .env.example to .env and set it locally.")
    template = load_prompt_template(prompt_path)
    prompt = render_prompt(template, request_text)
    return call_gemini(prompt, api_key=api_key, model=resolved_model)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 src/triage.py \"<employee request>\"", file=sys.stderr)
        sys.exit(2)
    result = triage_request(" ".join(sys.argv[1:]))
    print(json.dumps(result, indent=2))
