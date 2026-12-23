"""Thin MCP 2.x client wrapper for Genie to call the app's own /mcp endpoint (SPEC-06)."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import get_settings


def parse_tool_result(result: Any) -> tuple[bool, dict[str, Any]]:
    """Return ``(ok, payload_dict)`` from an MCP CallToolResult."""
    is_error = bool(getattr(result, "is_error", False) or getattr(result, "isError", False))
    structured = getattr(result, "structured_content", None) or getattr(
        result, "structuredContent", None
    )
    if not is_error and isinstance(structured, dict):
        return True, structured

    raw_text = ""
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            raw_text = text
            break

    if raw_text:
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                return not is_error, parsed
            return not is_error, {"result": parsed}
        except json.JSONDecodeError:
            if is_error:
                return False, {"error": {"code": "TOOL_ERROR", "message": raw_text}}
            return True, {"text": raw_text}

    if is_error:
        return False, {"error": {"code": "TOOL_ERROR", "message": "Tool execution failed."}}
    return True, {}


@asynccontextmanager
async def open_mcp_session(
    bearer_token: str,
    url: str | None = None,
) -> AsyncGenerator[ClientSession, None]:
    settings = get_settings()
    target_url = url or settings.effective_mcp_internal_url
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {bearer_token}"},
        timeout=30.0,
    ) as http_client:
        async with streamable_http_client(target_url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
