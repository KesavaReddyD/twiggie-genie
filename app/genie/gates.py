"""Pure code gates enforcing confirmation, high-value, and cancel rules (SPEC-06)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_AFFIRMATIVE_RE = re.compile(
    r"^(?:yes|y|yeah|yep|yup|sure|ok|okay|confirm|confirmed|go ahead|"
    r"place it|place the order|place order|do it|proceed)\b"
)
_NEGATION_RE = re.compile(r"\b(?:no|not|dont|wait|change|but|instead|cancel)\b")
_CANCEL_RE = re.compile(r"\bcancel\b")


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reason: str | None = None


def _normalize_message(text: str) -> str:
    cleaned = text.lower().strip()
    cleaned = cleaned.replace("'", "").replace("’", "")
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def is_affirmative(text: str) -> bool:
    norm = _normalize_message(text)
    if not norm:
        return False
    if _NEGATION_RE.search(norm):
        return False
    return bool(_AFFIRMATIVE_RE.search(norm))


def mentions_cancel(text: str) -> bool:
    norm = _normalize_message(text)
    return bool(_CANCEL_RE.search(norm))


def default_state() -> dict[str, Any]:
    return {
        "turn": 0,
        "previews": {},
        "high_value_pending": None,
        "last_order_id": None,
    }


def ensure_state(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = default_state()
    if raw:
        base["turn"] = int(raw.get("turn", 0))
        base["previews"] = dict(raw.get("previews") or {})
        base["high_value_pending"] = raw.get("high_value_pending")
        base["last_order_id"] = raw.get("last_order_id")
    return base


def check_tool_call(
    tool_name: str,
    arguments: dict[str, Any],
    state: dict[str, Any],
    latest_user_message: str,
) -> GateDecision:
    """Enforce confirmation and safety gates before forwarding a tool call to MCP."""
    if tool_name == "place_order":
        conf_id = str(arguments.get("confirmation_id") or "")
        ack_hv = bool(arguments.get("acknowledge_high_value", False))
        previews: dict[str, int] = state.get("previews") or {}
        turn_issued = previews.get(conf_id)
        current_turn = int(state.get("turn", 0))

        if turn_issued is None or turn_issued >= current_turn:
            return GateDecision(
                allowed=False,
                reason=(
                    "Show the preview to the user and wait for the user's explicit yes "
                    "in a new message before calling place_order."
                ),
            )
        if not is_affirmative(latest_user_message):
            return GateDecision(
                allowed=False,
                reason=(
                    "The user's latest message is not an explicit confirmation. "
                    "Ask 'Shall I place this order? (yes/no)' and wait."
                ),
            )
        if ack_hv and state.get("high_value_pending") != conf_id:
            return GateDecision(
                allowed=False,
                reason=(
                    "Total exceeds ₹2,000; first present the total and ask the user to "
                    "confirm the amount again in a new turn before setting "
                    "acknowledge_high_value=true."
                ),
            )
        return GateDecision(allowed=True)

    if tool_name == "cancel_order":
        if not mentions_cancel(latest_user_message):
            return GateDecision(
                allowed=False,
                reason="Only call cancel_order when the user explicitly asks to cancel an order.",
            )
        return GateDecision(allowed=True)

    return GateDecision(allowed=True)


def update_state_after_result(
    state: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any],
    ok: bool,
    payload: dict[str, Any],
) -> None:
    """Update session gate state after an MCP tool call finishes."""
    current_turn = int(state.get("turn", 0))

    if tool_name == "preview_order" and ok:
        conf_id = payload.get("confirmation_id")
        if conf_id:
            previews = dict(state.get("previews") or {})
            previews[str(conf_id)] = current_turn
            state["previews"] = previews

    elif tool_name == "place_order":
        conf_id = str(arguments.get("confirmation_id") or "")
        if ok:
            state["high_value_pending"] = None
            order_id = payload.get("order_id")
            if order_id:
                state["last_order_id"] = str(order_id)
        else:
            err = payload.get("error") or {}
            if err.get("code") == "HIGH_VALUE_CONFIRMATION_REQUIRED" and conf_id:
                state["high_value_pending"] = conf_id
