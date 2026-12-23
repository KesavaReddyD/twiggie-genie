"""Live LLM smoke tests for Genie agent (SPEC-06, marked ``llm``)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from app.config import get_settings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    event_name = "message"
    data_lines: list[str] = []
    for line in raw.splitlines():
        if line.startswith("event:"):
            event_name = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            data_lines.append(line.removeprefix("data:").strip())
        elif line == "" and data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
            event_name = "message"
            data_lines = []
    return events


@pytest.mark.llm
@pytest.mark.db
async def test_genie_clarify_and_order_flow() -> None:
    settings = get_settings()
    if not settings.llm_api_key or not (settings.test_database_url or settings.database_url):
        pytest.skip("LLM_API_KEY or DATABASE_URL not configured")

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["PORT"] = str(port)
    env["MCP_INTERNAL_URL"] = f"{base_url}/mcp"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        ready = False
        for _ in range(50):
            try:
                if httpx.get(f"{base_url}/health", timeout=1.0).status_code == 200:
                    ready = True
                    break
            except Exception:
                time.sleep(0.2)
        assert ready, "uvicorn server did not become ready in time"

        async with httpx.AsyncClient(timeout=60.0) as client:
            tok = (
                await client.post(
                    f"{base_url}/api/eval/token",
                    json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
                )
            ).json()["token"]
            headers = {"Authorization": f"Bearer {tok}"}

            # Ambiguous request with empty cart should ask a clarifying question
            r1 = await client.post(
                f"{base_url}/api/genie/chat",
                headers=headers,
                json={"message": "make it two"},
            )
            assert r1.status_code == 200
            ev1 = _parse_sse(r1.text)
            errors = [d for e, d in ev1 if e == "error"]
            assert not errors, f"SSE error events: {errors}"
            text1 = "".join(d["delta"] for e, d in ev1 if e == "text")
            cart_calls = [
                d
                for e, d in ev1
                if e == "tool_call" and d["name"] in ("add_to_cart", "place_order")
            ]
            assert not cart_calls
            assert "?" in text1
    finally:
        proc.terminate()
        proc.wait(timeout=10)
