from __future__ import annotations

import asyncio
import socket
import threading
import time

import httpx
import uvicorn

from app.main import create_app
from tests.mcp_client_helpers import mcp_client_flow


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_started(server: uvicorn.Server, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started:
            return
        time.sleep(0.05)
    raise AssertionError("uvicorn test server did not start")


def test_official_mcp_python_client_end_to_end(settings, db, admin_credentials):
    port = _free_port()
    app = create_app(settings)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        _wait_started(server)
        base_url = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base_url, timeout=10.0) as client:
            login = client.post(
                "/api/v1/auth/local/login",
                json={
                    "username": admin_credentials.username,
                    "password": admin_credentials.password,
                },
            )
            assert login.status_code == 200, login.text
            csrf = login.json()["csrf_token"]
            headers = {"X-CSRF-Token": csrf}
            category = client.post(
                "/api/v1/categories",
                headers=headers,
                json={"code": "MCPCLIENT", "name": "MCP Client Category"},
            )
            assert category.status_code == 201, category.text
            part = client.post(
                "/api/v1/parts",
                headers=headers,
                json={
                    "name": "Official MCP client part",
                    "mpn": "MCP-CLIENT-1",
                    "category_id": category.json()["id"],
                    "base_unit": "pcs",
                },
            )
            assert part.status_code == 201, part.text
            token = client.post(
                "/api/v1/api-tokens",
                headers=headers,
                json={
                    "name": "official-mcp-client",
                    "scopes": ["materials:read", "inventory:read", "projects:read"],
                },
            )
            assert token.status_code == 200, token.text
            raw_token = token.json()["token"]
            enabled = client.patch("/api/v1/mcp/settings", headers=headers, json={"enabled": True})
            assert enabled.status_code == 200, enabled.text
            result = asyncio.run(
                mcp_client_flow(
                    base_url + "/mcp",
                    raw_token,
                    part.json()["id"],
                )
            )
            assert result["server_name"] == "PartStow"
            assert result["tool_count"] == 22
            assert result["search_total"] == 1
            assert "Official MCP client part" in result["resource_contains"]
            assert "compare_parts" in result["prompt_text"]
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=3)
