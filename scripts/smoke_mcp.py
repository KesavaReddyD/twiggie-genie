"""End-to-end smoke script for the remote Twiggy MCP server (SPEC-05).

Usage:
    uv run python -m scripts.smoke_mcp --base-url https://twiggie-genie.onrender.com
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

EXPECTED_TOOLS = {
    "get_profile",
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "update_cart_item",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _extract_payload(result) -> dict:
    if result.structured_content:
        return dict(result.structured_content)
    for block in result.content:
        text = getattr(block, "text", None)
        if text:
            return json.loads(text)
    return {}


async def run_smoke(base_url: str) -> None:
    base = base_url.rstrip("/")
    mcp_url = f"{base}/mcp"

    async with httpx.AsyncClient(timeout=30.0) as http:
        # 0. Unauthenticated /mcp must return 401
        r_unauth = await http.post(
            mcp_url,
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "smoke", "version": "0.1"},
                },
            },
        )
        assert r_unauth.status_code == 401, f"Expected 401 unauth, got {r_unauth.status_code}"
        print("[OK] Unauthenticated /mcp -> 401")

        # 1. Create fresh eval token
        r_tok = await http.post(
            f"{base}/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
            },
        )
        assert r_tok.status_code == 200, f"eval token failed: {r_tok.status_code} {r_tok.text}"
        token = r_tok.json()["token"]
        print("[OK] POST /api/eval/token -> got token")

    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=30.0,
    ) as mcp_http:
        async with streamable_http_client(mcp_url, http_client=mcp_http) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                names = {t.name for t in tools_resp.tools}
                assert names == EXPECTED_TOOLS, f"Tool mismatch: {names ^ EXPECTED_TOOLS}"
                for tool in tools_resp.tools:
                    assert tool.output_schema is not None, f"Tool {tool.name} missing outputSchema"
                print(f"[OK] list_tools -> {len(names)} tools, all with outputSchema")

                # 2. Happy path: menu -> add -> view -> preview -> place -> track -> cancel
                menu_res = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                assert not menu_res.is_error, f"get_menu failed: {menu_res}"
                print("[OK] get_menu R001")

                add_res = await session.call_tool(
                    "add_to_cart", {"dish_id": "D0001", "quantity": 1}
                )
                assert not add_res.is_error, f"add_to_cart failed: {add_res}"
                print("[OK] add_to_cart D0001")

                cart_res = await session.call_tool("view_cart", {})
                assert not cart_res.is_error
                cart_data = _extract_payload(cart_res)
                assert cart_data["total"] == 343, f"Unexpected cart total: {cart_data}"
                print("[OK] view_cart total=343")

                # Negative: bogus confirmation_id must fail
                fake_res = await session.call_tool("place_order", {"confirmation_id": "cnf_fake"})
                assert fake_res.is_error, "place_order with fake confirmation_id should fail!"
                print("[OK] place_order(cnf_fake) rejected")

                prev_res = await session.call_tool("preview_order", {})
                assert not prev_res.is_error, f"preview_order failed: {prev_res}"
                prev_data = _extract_payload(prev_res)
                conf_id = prev_data["confirmation_id"]
                print(f"[OK] preview_order -> {conf_id}")

                place_res = await session.call_tool("place_order", {"confirmation_id": conf_id})
                assert not place_res.is_error, f"place_order failed: {place_res}"
                order_data = _extract_payload(place_res)
                order_id = order_data["order_id"]
                assert order_data["status"] == "PLACED"
                print(f"[OK] place_order -> {order_id} PLACED")

                track_res = await session.call_tool("track_order", {"order_id": order_id})
                assert not track_res.is_error
                print("[OK] track_order")

                cancel_res = await session.call_tool("cancel_order", {"order_id": order_id})
                assert not cancel_res.is_error
                cancel_data = _extract_payload(cancel_res)
                assert cancel_data["status"] == "CANCELLED"
                print(f"[OK] cancel_order -> {order_id} CANCELLED")

                # Negative: non-veg dish (D0002) rejected
                nv_res = await session.call_tool("add_to_cart", {"dish_id": "D0002"})
                assert nv_res.is_error, "Expected DIET_VIOLATION on D0002"
                assert "DIET_VIOLATION" in str(nv_res.content)
                print("[OK] add_to_cart D0002 (non-veg) -> DIET_VIOLATION")

                # Negative: closed restaurant dish (R013) rejected
                r13_menu = _extract_payload(
                    await session.call_tool("get_menu", {"restaurant_id": "R013"})
                )
                closed_dish_id = r13_menu["dishes"][0]["id"]
                closed_res = await session.call_tool("add_to_cart", {"dish_id": closed_dish_id})
                assert closed_res.is_error, "Expected RESTAURANT_CLOSED on R013"
                assert "RESTAURANT_CLOSED" in str(closed_res.content)
                print(f"[OK] add_to_cart {closed_dish_id} (R013 closed) -> RESTAURANT_CLOSED")

    print("ALL MCP SMOKE CHECKS PASSED!")


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test Twiggy MCP server")
    parser.add_argument("--base-url", required=True, help="Base URL, e.g. http://127.0.0.1:8000")
    args = parser.parse_args()
    try:
        asyncio.run(run_smoke(args.base_url))
        return 0
    except Exception as exc:
        print(f"SMOKE TEST FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
