"""Integration test running the full MCP smoke flow against a live uvicorn server (SPEC-05)."""

from __future__ import annotations

import socket
import subprocess
import sys
import time

import httpx
import pytest

from app.config import get_settings
from scripts.smoke_mcp import run_smoke


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.db
async def test_mcp_full_smoke_flow() -> None:
    settings = get_settings()
    if not (settings.test_database_url or settings.database_url):
        pytest.skip("DATABASE_URL / TEST_DATABASE_URL not configured")

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        ready = False
        for _ in range(50):
            try:
                r = httpx.get(f"{base_url}/health", timeout=1.0)
                if r.status_code == 200:
                    ready = True
                    break
            except Exception:
                time.sleep(0.2)
        assert ready, "uvicorn server did not become ready in time"
        await run_smoke(base_url)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
