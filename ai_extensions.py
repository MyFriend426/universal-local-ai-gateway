"""Small, dependency-free helpers for Universal Local AI Gateway.

Token counts are estimates only. The gateway never truncates or rewrites prompts.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Settings:
    listen_host: str = "127.0.0.1"
    listen_port: int = 10000
    upstream_host: str = "127.0.0.1"
    upstream_port: int = 10001
    max_body_bytes: int = 8 * 1024 * 1024
    request_timeout: int = 600
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        def integer(name: str, default: int) -> int:
            try:
                return int(os.getenv(name, str(default)))
            except ValueError:
                return default

        return cls(
            listen_host=os.getenv("AIGW_HOST", "127.0.0.1"),
            listen_port=integer("AIGW_PORT", 10000),
            upstream_host=os.getenv("AIGW_UPSTREAM_HOST", "127.0.0.1"),
            upstream_port=integer("AIGW_UPSTREAM_PORT", 10001),
            max_body_bytes=integer("AIGW_MAX_BODY_BYTES", 8 * 1024 * 1024),
            request_timeout=integer("AIGW_TIMEOUT", 600),
            log_level=os.getenv("AIGW_LOG_LEVEL", "INFO").upper(),
        )


def estimate_tokens(text: str) -> int:
    """Conservative rough estimate; not a model tokenizer."""
    if not text:
        return 0
    # Character-based estimate is intentionally labelled approximate.
    return max(1, (len(text) + 2) // 3)


def inspect_request(body: bytes) -> dict[str, Any]:
    """Return privacy-safe metadata. Never return prompt text or tool schemas."""
    result: dict[str, Any] = {
        "body_bytes": len(body),
        "json_valid": False,
        "message_count": 0,
        "message_chars": 0,
        "tool_count": 0,
        "estimated_prompt_tokens": None,
        "stream": None,
        "model": None,
    }
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return result
    if not isinstance(payload, dict):
        return result

    result["json_valid"] = True
    model = payload.get("model")
    result["model"] = model if isinstance(model, str) else None
    result["stream"] = payload.get("stream") if isinstance(payload.get("stream"), bool) else None

    messages = payload.get("messages")
    if isinstance(messages, list):
        result["message_count"] = len(messages)
        chars = 0
        for message in messages:
            if not isinstance(message, dict):
                continue
            content = message.get("content", "")
            if isinstance(content, str):
                chars += len(content)
            elif content is not None:
                chars += len(json.dumps(content, ensure_ascii=False))
        result["message_chars"] = chars

    tools = payload.get("tools")
    result["tool_count"] = len(tools) if isinstance(tools, list) else 0

    # Include tool schemas and all other fields in estimate; never expose them.
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    result["estimated_prompt_tokens"] = estimate_tokens(serialized)
    return result


def budget_report(metadata: dict[str, Any], context_size: int, output_reserve: int) -> dict[str, Any]:
    estimate = metadata.get("estimated_prompt_tokens")
    available = max(0, context_size - output_reserve)
    known = isinstance(estimate, int)
    return {
        "estimate_is_approximate": True,
        "estimated_prompt_tokens": estimate,
        "context_size": context_size,
        "output_reserve": output_reserve,
        "estimated_input_budget": available,
        "within_estimated_budget": (estimate <= available) if known else None,
        "warning": "Estimate is not a tokenizer result; server remains the authority.",
    }
