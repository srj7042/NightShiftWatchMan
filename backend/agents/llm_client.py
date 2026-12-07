"""Optional OpenAI-compatible LLM tool-calling adapter with secrets redaction."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from core.config import get_settings
from core.security import redact_secrets

logger = logging.getLogger("nightshift.llm")


async def call_llm_with_tools(
    system_prompt: str,
    user_prompt: str,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Invoke configured LLM API with secrets redacted. Returns None if no API key is configured."""
    settings = get_settings()
    if not settings.llm_api_key:
        return None

    safe_user_prompt = str(redact_secrets(user_prompt))
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": safe_user_prompt},
        ],
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.llm_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            choice = data["choices"][0]["message"]
            return {
                "content": choice.get("content"),
                "tool_calls": choice.get("tool_calls", []),
            }
    except Exception as exc:
        logger.warning("LLM API call failed, falling back to deterministic analyzer: %s", exc)
        return None


def parse_tool_arguments(raw_args: str) -> dict[str, Any]:
    """Safely parse tool call JSON arguments."""
    try:
        parsed = json.loads(raw_args)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}
