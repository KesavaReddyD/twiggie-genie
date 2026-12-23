"""OpenAI-compatible streaming LLM client + JSON Schema adapter for Gemini (SPEC-06)."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

from openai import APIConnectionError, APIStatusError, AsyncOpenAI

from app.config import get_settings

_STRIP_KEYS = frozenset({"title", "default", "additionalProperties", "examples", "$defs"})


def adapt_schema_for_llm(schema: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize Pydantic/MCP JSON Schema for Gemini's OpenAI-compatible tool API.

    Inlines ``$ref``/``$defs``, collapses ``anyOf: [X, {type: "null"}]`` to ``X``,
    and strips unsupported metadata keys.
    """
    if not schema:
        return {"type": "object", "properties": {}}

    defs: dict[str, Any] = dict(schema.get("$defs") or {})

    def _clean(node: Any) -> Any:
        if isinstance(node, list):
            return [_clean(item) for item in node]
        if not isinstance(node, dict):
            return node

        if "$ref" in node:
            ref = str(node["$ref"])
            if ref.startswith("#/$defs/"):
                name = ref.removeprefix("#/$defs/")
                target = defs.get(name)
                if isinstance(target, dict):
                    merged = dict(target)
                    for k, v in node.items():
                        if k != "$ref":
                            merged[k] = v
                    return _clean(merged)
            return {"type": "object"}

        if "anyOf" in node and isinstance(node["anyOf"], list):
            non_null = [
                opt
                for opt in node["anyOf"]
                if not (isinstance(opt, dict) and opt.get("type") == "null")
            ]
            if len(non_null) == 1:
                collapsed = dict(_clean(non_null[0]))
                for k, v in node.items():
                    if k not in ("anyOf", "default", "title", "additionalProperties", "examples"):
                        collapsed[k] = _clean(v)
                return collapsed
            if non_null:
                out = {
                    k: _clean(v)
                    for k, v in node.items()
                    if k not in _STRIP_KEYS and k != "anyOf"
                }
                out["anyOf"] = [_clean(opt) for opt in non_null]
                return out

        cleaned: dict[str, Any] = {}
        for k, v in node.items():
            if k in _STRIP_KEYS:
                continue
            cleaned[k] = _clean(v)
        return cleaned

    result = _clean(schema)
    if not isinstance(result, dict):
        return {"type": "object", "properties": {}}
    result.setdefault("type", "object")
    return result


def mcp_tools_to_openai(tools: list[Any]) -> list[dict[str, Any]]:
    """Convert MCP Tool definitions into OpenAI function-calling tool specs."""
    specs: list[dict[str, Any]] = []
    for tool in tools:
        raw_schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None)
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": adapt_schema_for_llm(raw_schema),
                },
            }
        )
    return specs


@dataclass
class ToolCallDelta:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""
    extra_content: dict[str, Any] | None = None


@dataclass
class LLMChunk:
    text_delta: str = ""
    tool_calls: list[ToolCallDelta] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    done: bool = False


def get_llm_client() -> AsyncOpenAI:
    settings = get_settings()
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY is not configured")
    return AsyncOpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
    )


async def stream_chat_completion(
    client: AsyncOpenAI,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
) -> AsyncGenerator[LLMChunk, None]:
    """Stream a chat completion, retrying once on transient 429/5xx errors."""
    settings = get_settings()
    chosen_model = model or settings.llm_model

    backoff_seconds = (2.0, 4.0, 8.0)
    for attempt in range(len(backoff_seconds) + 1):
        try:
            stream = await client.chat.completions.create(
                model=chosen_model,
                messages=messages,
                tools=tools if tools else None,
                tool_choice="auto" if tools else None,
                temperature=temperature,
                stream=True,
                stream_options={"include_usage": True},
            )
            break
        except (APIStatusError, APIConnectionError) as exc:
            status = getattr(exc, "status_code", 500)
            is_retryable = status == 429 or status >= 500 or isinstance(exc, APIConnectionError)
            if attempt < len(backoff_seconds) and is_retryable:
                await asyncio.sleep(backoff_seconds[attempt])
                continue
            raise

    tc_builders: dict[int, dict[str, Any]] = {}
    prompt_tokens = 0
    completion_tokens = 0

    async for event in stream:
        usage = getattr(event, "usage", None)
        if usage is not None:
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)

        choices = getattr(event, "choices", None) or []
        if not choices:
            continue
        delta = choices[0].delta

        if getattr(delta, "content", None):
            yield LLMChunk(text_delta=str(delta.content))

        delta_tcs = getattr(delta, "tool_calls", None) or []
        for tc in delta_tcs:
            idx = int(getattr(tc, "index", 0) or 0)
            buf = tc_builders.setdefault(
                idx, {"id": "", "name": "", "arguments": "", "extra_content": None}
            )
            if getattr(tc, "id", None):
                buf["id"] = str(tc.id)
            extra = getattr(tc, "extra_content", None)
            if extra is not None:
                buf["extra_content"] = extra
            elif isinstance(getattr(tc, "model_extra", None), dict):
                me_extra = tc.model_extra.get("extra_content")
                if me_extra is not None:
                    buf["extra_content"] = me_extra
            fn = getattr(tc, "function", None)
            if fn is not None:
                if getattr(fn, "name", None):
                    buf["name"] += str(fn.name)
                if getattr(fn, "arguments", None):
                    buf["arguments"] += str(fn.arguments)

    assembled: list[ToolCallDelta] = []
    for idx in sorted(tc_builders):
        buf = tc_builders[idx]
        tc_id = str(buf["id"]) or f"call_{uuid.uuid4().hex[:12]}"
        raw_args = str(buf["arguments"]).strip()
        try:
            parsed_args = json.loads(raw_args) if raw_args else {}
            if not isinstance(parsed_args, dict):
                parsed_args = {}
        except json.JSONDecodeError:
            parsed_args = {}
        assembled.append(
            ToolCallDelta(
                id=tc_id,
                name=str(buf["name"]),
                arguments=parsed_args,
                raw_arguments=raw_args or "{}",
                extra_content=buf["extra_content"],
            )
        )

    yield LLMChunk(
        tool_calls=assembled,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        done=True,
    )
