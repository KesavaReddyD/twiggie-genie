"""Unit tests for Genie code gates and LLM JSON Schema adapter (SPEC-06)."""

from __future__ import annotations

import pytest

from app.genie.gates import (
    check_tool_call,
    ensure_state,
    is_affirmative,
    mentions_cancel,
    update_state_after_result,
)
from app.genie.llm import adapt_schema_for_llm, mcp_tools_to_openai
from app.mcp_server import mcp


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("yes", True),
        ("Yes!", True),
        ("yep, go ahead", True),
        ("ok place it", True),
        ("confirm", True),
        ("yes please", True),
        ("sure, proceed", True),
        ("yes but change it", False),
        ("no", False),
        ("wait, don't place it", False),
        ("ok cancel it instead", False),
        ("make it two", False),
        ("something spicy", False),
        ("", False),
    ],
)
def test_is_affirmative(text: str, expected: bool) -> None:
    assert is_affirmative(text) is expected


def test_mentions_cancel() -> None:
    assert mentions_cancel("please cancel my order") is True
    assert mentions_cancel("Cancel ORD-123") is True
    assert mentions_cancel("order something spicy") is False


def test_place_order_gate_same_turn_blocked() -> None:
    state = ensure_state({"turn": 1, "previews": {}})
    update_state_after_result(
        state,
        "preview_order",
        {},
        True,
        {"confirmation_id": "cnf_1"},
    )
    decision = check_tool_call("place_order", {"confirmation_id": "cnf_1"}, state, "yes")
    assert decision.allowed is False
    assert decision.reason is not None


def test_place_order_gate_next_turn_affirmative_allowed() -> None:
    state = ensure_state({"turn": 1, "previews": {"cnf_1": 1}})
    state["turn"] = 2

    # Non-affirmative blocked
    d_no = check_tool_call("place_order", {"confirmation_id": "cnf_1"}, state, "yes but add lassi")
    assert d_no.allowed is False

    # Bogus confirmation_id blocked
    d_fake = check_tool_call("place_order", {"confirmation_id": "cnf_other"}, state, "yes")
    assert d_fake.allowed is False

    # Explicit yes in next turn allowed
    d_ok = check_tool_call("place_order", {"confirmation_id": "cnf_1"}, state, "yes")
    assert d_ok.allowed is True


def test_high_value_double_confirm_gate() -> None:
    state = ensure_state({"turn": 2, "previews": {"cnf_hv": 1}})

    # Cannot jump straight to acknowledge_high_value=True before HIGH_VALUE_CONFIRMATION_REQUIRED
    d1 = check_tool_call(
        "place_order",
        {"confirmation_id": "cnf_hv", "acknowledge_high_value": True},
        state,
        "yes",
    )
    assert d1.allowed is False

    # Simulate backend returning HIGH_VALUE_CONFIRMATION_REQUIRED in turn 2
    update_state_after_result(
        state,
        "place_order",
        {"confirmation_id": "cnf_hv"},
        False,
        {"error": {"code": "HIGH_VALUE_CONFIRMATION_REQUIRED", "message": "Over 2000"}},
    )
    assert state["high_value_pending"] == "cnf_hv"

    # Turn 3: user says yes again -> now allowed with acknowledge_high_value=True
    state["turn"] = 3
    d2 = check_tool_call(
        "place_order",
        {"confirmation_id": "cnf_hv", "acknowledge_high_value": True},
        state,
        "yes, confirm",
    )
    assert d2.allowed is True

    # After success, high_value_pending clears
    update_state_after_result(
        state,
        "place_order",
        {"confirmation_id": "cnf_hv", "acknowledge_high_value": True},
        True,
        {"order_id": "ORD-TEST1"},
    )
    assert state["high_value_pending"] is None
    assert state["last_order_id"] == "ORD-TEST1"


def test_cancel_order_gate() -> None:
    state = ensure_state({"turn": 1})
    assert check_tool_call("cancel_order", {"order_id": "ORD-1"}, state, "hello").allowed is False
    assert (
        check_tool_call("cancel_order", {"order_id": "ORD-1"}, state, "cancel my order").allowed
        is True
    )


def test_adapt_schema_strips_gemini_unsupported_keys() -> None:
    raw = {
        "title": "Args",
        "type": "object",
        "$defs": {"Item": {"title": "Item", "type": "string", "default": "a"}},
        "properties": {
            "query": {
                "anyOf": [{"type": "string"}, {"type": "null"}],
                "default": None,
                "title": "Query",
                "description": "Search text",
            },
            "item": {"$ref": "#/$defs/Item"},
        },
        "additionalProperties": False,
    }
    adapted = adapt_schema_for_llm(raw)
    text = str(adapted)
    assert "$ref" not in text
    assert "$defs" not in text
    assert "anyOf" not in text
    assert "additionalProperties" not in text
    assert "title" not in text
    assert adapted["properties"]["query"]["type"] == "string"
    assert adapted["properties"]["query"]["description"] == "Search text"
    assert adapted["properties"]["item"]["type"] == "string"


async def test_all_real_mcp_tools_adapt_cleanly() -> None:
    tools = await mcp.list_tools()
    openai_tools = mcp_tools_to_openai(tools)
    assert len(openai_tools) == 10
    for spec in openai_tools:
        params = spec["function"]["parameters"]
        assert params.get("type") == "object"
        rendered = str(params)
        assert "$defs" not in rendered
        assert "$ref" not in rendered
        assert "additionalProperties" not in rendered
