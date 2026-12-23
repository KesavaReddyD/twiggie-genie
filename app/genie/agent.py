"""Genie streaming agent loop with server-side session persistence (SPEC-06)."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.errors import DomainError, ErrorCode
from app.genie.gates import check_tool_call, ensure_state, update_state_after_result
from app.genie.llm import get_llm_client, mcp_tools_to_openai, stream_chat_completion
from app.genie.mcp_client import open_mcp_session, parse_tool_result
from app.genie.prompt import build_system_prompt
from app.models import ChatSession

MAX_STEPS = 10
CART_TOOLS = frozenset(
    {"add_to_cart", "update_cart_item", "view_cart", "preview_order", "place_order"}
)


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _load_or_create_session(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID | None,
) -> ChatSession:
    if session_id is not None:
        row = await db.get(ChatSession, session_id)
        if row is not None and row.user_id == user_id:
            return row
    row = ChatSession(user_id=user_id, messages=[], state={})
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def get_session_messages(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
) -> dict[str, Any]:
    row = await db.get(ChatSession, session_id)
    if row is None or row.user_id != user_id:
        raise DomainError(ErrorCode.ORDER_NOT_FOUND, "Chat session not found.", http_status=404)
    return {
        "session_id": str(row.id),
        "messages": list(row.messages or []),
        "state": ensure_state(row.state),
    }


async def run_turn(
    db: AsyncSession,
    user_id: uuid.UUID,
    bearer_token: str,
    user_message: str,
    session_id: uuid.UUID | None = None,
) -> AsyncGenerator[str, None]:
    """Execute one Genie turn and yield SSE frames."""
    start = time.perf_counter()
    chat_row = await _load_or_create_session(db, user_id, session_id)
    yield _sse_event("session", {"session_id": str(chat_row.id)})

    state = ensure_state(chat_row.state)
    state["turn"] = int(state.get("turn", 0)) + 1

    history: list[dict[str, Any]] = list(chat_row.messages or [])
    new_user_msg = {"role": "user", "content": user_message}
    history.append(new_user_msg)

    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tool_calls = 0

    try:
        llm_client = get_llm_client()
        async with open_mcp_session(bearer_token) as mcp_session:
            tools_resp = await mcp_session.list_tools()
            openai_tools = mcp_tools_to_openai(tools_resp.tools)

            # Fetch profile via MCP so Genie uses the exact same contract as external clients
            prof_res = await mcp_session.call_tool("get_profile", {})
            _prof_ok, profile_data = parse_tool_result(prof_res)
            system_msg = {"role": "system", "content": build_system_prompt(profile_data)}

            for _step in range(MAX_STEPS):
                llm_messages = [system_msg, *history]
                step_text = ""
                step_tool_calls = []

                async for chunk in stream_chat_completion(llm_client, llm_messages, openai_tools):
                    if chunk.text_delta:
                        step_text += chunk.text_delta
                        yield _sse_event("text", {"delta": chunk.text_delta})
                    if chunk.done:
                        total_prompt_tokens += chunk.prompt_tokens
                        total_completion_tokens += chunk.completion_tokens
                        step_tool_calls = chunk.tool_calls

                if not step_tool_calls:
                    history.append({"role": "assistant", "content": step_text})
                    break

                assistant_tool_calls = []
                for tc in step_tool_calls:
                    tc_dict: dict[str, Any] = {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": tc.raw_arguments,
                        },
                    }
                    if tc.extra_content is not None:
                        tc_dict["extra_content"] = tc.extra_content
                    assistant_tool_calls.append(tc_dict)
                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": step_text or None,
                    "tool_calls": assistant_tool_calls,
                }
                history.append(assistant_msg)

                cart_dirty = False
                for tc in step_tool_calls:
                    total_tool_calls += 1
                    yield _sse_event(
                        "tool_call",
                        {"id": tc.id, "name": tc.name, "arguments": tc.arguments},
                    )

                    decision = check_tool_call(tc.name, tc.arguments, state, user_message)
                    if not decision.allowed:
                        payload = {
                            "error": {
                                "code": "GATE_BLOCKED",
                                "message": decision.reason or "Action blocked by safety gate.",
                            }
                        }
                        yield _sse_event(
                            "tool_result",
                            {
                                "id": tc.id,
                                "name": tc.name,
                                "ok": False,
                                "error": payload["error"],
                                "blocked": True,
                            },
                        )
                        history.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps(payload, ensure_ascii=False),
                            }
                        )
                        continue

                    mcp_res = await mcp_session.call_tool(tc.name, tc.arguments)
                    ok, payload = parse_tool_result(mcp_res)
                    update_state_after_result(state, tc.name, tc.arguments, ok, payload)

                    if tc.name in CART_TOOLS and ok:
                        cart_dirty = True

                    yield _sse_event(
                        "tool_result",
                        {
                            "id": tc.id,
                            "name": tc.name,
                            "ok": ok,
                            "result": payload if ok else None,
                            "error": None if ok else payload.get("error", payload),
                            "blocked": False,
                        },
                    )
                    history.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps(payload, ensure_ascii=False),
                        }
                    )

                if cart_dirty:
                    cart_res = await mcp_session.call_tool("view_cart", {})
                    c_ok, c_payload = parse_tool_result(cart_res)
                    if c_ok:
                        yield _sse_event("cart", c_payload)

        chat_row.messages = history
        chat_row.state = state
        await db.commit()

        latency_ms = int((time.perf_counter() - start) * 1000)
        yield _sse_event(
            "done",
            {
                "session_id": str(chat_row.id),
                "usage": {
                    "prompt_tokens": total_prompt_tokens,
                    "completion_tokens": total_completion_tokens,
                },
                "tool_calls": total_tool_calls,
                "latency_ms": latency_ms,
            },
        )
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        await db.rollback()
        sub: BaseException = exc
        while isinstance(sub, BaseExceptionGroup) and sub.exceptions:
            sub = sub.exceptions[0]
        yield _sse_event("error", {"message": f"{type(sub).__name__}: {sub}"})
