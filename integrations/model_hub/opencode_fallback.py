"""OpenCode CLI adapter for verified free-model fallback.

Runs without a shell, pins the model and a dedicated no-tools agent, and parses
OpenCode's JSONL event stream. Tool-use events are rejected even if the agent
configuration is accidentally broadened.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any


class OpenCodeFallbackError(RuntimeError):
    """Raised when a free OpenCode fallback cannot complete safely."""


def render_messages(messages: Any) -> str:
    if not isinstance(messages, list) or not messages:
        raise OpenCodeFallbackError("fallback_messages_required")
    rendered: list[str] = []
    for item in messages:
        if not isinstance(item, Mapping):
            raise OpenCodeFallbackError("fallback_message_invalid")
        role = item.get("role")
        if role not in {"system", "user", "assistant", "tool"}:
            raise OpenCodeFallbackError("fallback_role_not_supported")
        content = item.get("content")
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            pieces = []
            for part in content:
                if isinstance(part, Mapping) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    pieces.append(part["text"])
                else:
                    raise OpenCodeFallbackError("fallback_content_part_not_supported")
            text = "\n".join(pieces)
        else:
            raise OpenCodeFallbackError("fallback_content_not_supported")
        rendered.append(f"[{role}]\n{text}")
    prompt = "\n\n".join(rendered)
    if len(prompt.encode("utf-8")) > 1_000_000:
        raise OpenCodeFallbackError("fallback_prompt_too_large")
    return prompt


class OpenCodeCLIFallback:
    """Invoke an allowlisted OpenCode model using a no-tools primary agent."""

    def __init__(
        self,
        *,
        allowed_models: frozenset[str],
        agent: str = "uat-budget-free-fallback",
        binary: str = "opencode",
        cwd: str | Path | None = None,
        timeout_seconds: float = 180.0,
        runner: Callable[..., Any] = subprocess.run,
    ) -> None:
        if not allowed_models or any(
            not isinstance(model, str) or not model.startswith("opencode/") or not model.endswith("-free")
            for model in allowed_models
        ):
            raise ValueError("fallback allowlist must contain only explicit OpenCode free model IDs")
        if not isinstance(agent, str) or not agent.strip():
            raise ValueError("fallback agent is required")
        self.allowed_models = frozenset(allowed_models)
        self.agent = agent
        self.binary = binary
        self.cwd = str(cwd or Path(__file__).resolve().parents[2])
        self.timeout_seconds = timeout_seconds
        self._runner = runner

    def __call__(self, payload: Mapping[str, Any], model_id: str) -> dict[str, Any]:
        if model_id not in self.allowed_models:
            raise OpenCodeFallbackError("fallback_model_not_allowlisted")
        messages = payload.get("messages")
        prompt = render_messages(messages)
        command = [
            self.binary, "run", "--model", model_id, "--agent", self.agent,
            "--format", "json", prompt,
        ]
        try:
            completed = self._runner(
                command, cwd=self.cwd, capture_output=True, text=True,
                timeout=self.timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired:
            raise OpenCodeFallbackError("fallback_timeout") from None
        except OSError:
            raise OpenCodeFallbackError("opencode_cli_unavailable") from None
        if getattr(completed, "returncode", 1) != 0:
            raise OpenCodeFallbackError("opencode_fallback_failed")
        stdout = getattr(completed, "stdout", "")
        if not isinstance(stdout, str) or len(stdout.encode("utf-8")) > 8_000_000:
            raise OpenCodeFallbackError("fallback_output_invalid")
        text_parts: list[str] = []
        input_tokens = 0
        output_tokens = 0
        for line in stdout.splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                raise OpenCodeFallbackError("fallback_event_stream_invalid") from None
            if not isinstance(event, Mapping):
                raise OpenCodeFallbackError("fallback_event_invalid")
            kind = event.get("type")
            part = event.get("part")
            if kind == "tool_use":
                raise OpenCodeFallbackError("fallback_tool_use_forbidden")
            if kind == "error":
                raise OpenCodeFallbackError("fallback_model_error")
            if kind == "text" and isinstance(part, Mapping) and isinstance(part.get("text"), str):
                text_parts.append(part["text"])
            if kind == "step_finish" and isinstance(part, Mapping):
                tokens = part.get("tokens")
                if isinstance(tokens, Mapping):
                    incoming = tokens.get("input")
                    outgoing = tokens.get("output")
                    if isinstance(incoming, int) and not isinstance(incoming, bool) and incoming >= 0:
                        input_tokens += incoming
                    if isinstance(outgoing, int) and not isinstance(outgoing, bool) and outgoing >= 0:
                        output_tokens += outgoing
        answer = "".join(text_parts).strip()
        if not answer:
            raise OpenCodeFallbackError("fallback_empty_response")
        return {
            "id": "chatcmpl-uat-free-" + uuid.uuid4().hex,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model_id,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": answer},
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
            },
        }
