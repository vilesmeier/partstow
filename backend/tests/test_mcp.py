from __future__ import annotations

import json

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import Database
from app.models import AuditLog
from tests.test_api_tokens import create_token
from tests.test_material import (
    create_category,
    create_definition,
    create_location,
    create_part,
)

TOOL_NAMES = {
    "search_parts",
    "get_part",
    "get_part_parameters",
    "compare_parts",
    "get_alternative_parts",
    "get_datasheet_links",
    "get_stock",
    "get_stock_locations",
    "get_low_stock_parts",
    "list_projects",
    "get_project",
    "list_boms",
    "get_bom",
    "compare_bom_versions",
    "get_bom_tree",
    "explode_bom",
    "get_bom_usage",
    "analyze_bom_plan",
    "analyze_shortage",
    "list_purchase_orders",
    "get_incoming_stock",
    "get_part_usage",
}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _mcp_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }


def _rpc(client: TestClient, token: str, method: str, params: dict | None = None, id_: int = 1):
    return client.post(
        "/mcp",
        headers=_mcp_headers(token),
        json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
    )


def _initialize(client: TestClient, token: str) -> dict:
    response = _rpc(
        client,
        token,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "tests", "version": "1"},
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _tool(client: TestClient, token: str, name: str, arguments: dict | None = None) -> dict:
    response = _rpc(
        client,
        token,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    if "error" in body:
        return {"__error__": body["error"]}
    result = body["result"]
    if result.get("isError"):
        return {"__error__": result}
    content = result.get("content") or []
    if content and content[0].get("type") == "text":
        return json.loads(content[0]["text"])
    return result


def _enable(client: TestClient) -> None:
    response = client.patch("/api/v1/mcp/settings", json={"enabled": True})
    assert response.status_code == 200, response.text


def test_mcp_disabled_by_default_and_requires_bearer(auth_client: TestClient):
    client = auth_client
    disabled = _rpc(client, "pst_invalid", "initialize")
    assert disabled.status_code == 404
    assert disabled.json()["error"] == "mcp_disabled"
    _enable(client)
    missing = client.post(
        "/mcp",
        headers={"Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    )
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"].startswith("Bearer")
    invalid = _rpc(client, "pst_invalid", "initialize")
    assert invalid.status_code == 401
    status = client.get("/api/v1/mcp/status")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["enabled"] is True
    assert body["endpoint"].endswith("/mcp")
    assert {tool["name"] for tool in body["tools"]} == TOOL_NAMES
    assert all(tool["read_only"] for tool in body["tools"])
    assert len(body["resources"]) == 8
    assert len(body["prompts"]) == 5
    assert "OAuth" in body["oauth_note"]
    # Tokens cannot manage MCP settings or read its admin status.
    token = create_token(client, scopes=["materials:read"])["token"]
    assert client.get("/api/v1/mcp/status", headers=_bearer(token)).status_code == 403


def test_mcp_tools_read_real_data_audit_and_scope_enforcement(
    auth_client: TestClient, db: Database
):
    client = auth_client
    _enable(client)
    category = create_category(client, "MCP", "MCP Category")
    vds = create_definition(
        client,
        category["id"],
        key="vds",
        label="Vds",
        data_type="number",
        unit_family="voltage",
        base_unit="V",
        scale=2,
    )
    part = create_part(
        client,
        name="MCP Part",
        mpn="MCP-1",
        category_id=category["id"],
        base_unit="pcs",
        parameters=[{"definition_id": vds["id"], "value": "1200", "unit": "V"}],
    )
    location = create_location(client, "MCP-LOC", "MCP Location")
    received = client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part["id"],
            "location_id": location["id"],
            "lot_code": "MCP-LOT",
            "quantity": "4",
        },
    )
    assert received.status_code == 200, received.text

    read_token = create_token(
        client,
        scopes=["materials:read", "inventory:read", "attachments:read"],
        name="mcp-read",
    )["token"]
    _initialize(client, read_token)
    listed = _rpc(client, read_token, "tools/list")
    assert listed.status_code == 200
    names = {tool["name"] for tool in listed.json()["result"]["tools"]}
    assert names == TOOL_NAMES
    assert all("write" not in name for name in names)
    assert all(
        tool["annotations"]["readOnlyHint"] is True for tool in listed.json()["result"]["tools"]
    )

    search = _tool(client, read_token, "search_parts", {"q": "MCP-1"})
    assert search["total"] == 1
    assert search["items"][0]["id"] == part["id"]
    rest_search = client.get("/api/v1/parts", params={"q": "MCP-1"}).json()
    assert rest_search["total"] == search["total"]
    detail = _tool(client, read_token, "get_part", {"part_id": part["id"]})
    assert detail["mpn"] == "MCP-1"
    parameters = _tool(client, read_token, "get_part_parameters", {"part_id": part["id"]})
    assert parameters["parameters"][0]["value"] == "1200.00"
    stock = _tool(client, read_token, "get_stock", {"part_id": part["id"]})
    assert stock["total"] == 1
    assert stock["items"][0]["quantity"] == "4"
    locations = _tool(client, read_token, "get_stock_locations", {"part_id": part["id"]})
    assert locations["items"][0]["location_code"] == "MCP-LOC"
    comparison = _tool(client, read_token, "compare_parts", {"part_ids": [part["id"], part["id"]]})
    assert "__error__" in comparison  # two distinct parts required
    second = create_part(
        client,
        name="MCP Part 2",
        mpn="MCP-2",
        category_id=category["id"],
        base_unit="pcs",
        parameters=[{"definition_id": vds["id"], "value": "650", "unit": "V"}],
    )
    comparison = _tool(
        client, read_token, "compare_parts", {"part_ids": [part["id"], second["id"]]}
    )
    rows = {row["key"]: row for row in comparison["parameters"]}
    assert rows["vds"]["values"][part["id"]]["value"] == "1200.00"
    assert rows["vds"]["values"][second["id"]]["value"] == "650.00"
    usage = _tool(client, read_token, "get_part_usage", {"part_id": part["id"]})
    assert usage["project_references"] == []

    # The writable scope is enforced per tool, not just at the HTTP boundary.
    narrow_token = create_token(client, scopes=["inventory:read"], name="mcp-inventory")["token"]
    _initialize(client, narrow_token)
    denied_search = _tool(client, narrow_token, "search_parts", {"q": "MCP-1"})
    assert "__error__" in denied_search
    assert "materials:read" in json.dumps(denied_search)
    allowed_stock = _tool(client, narrow_token, "get_stock", {"part_id": part["id"]})
    assert "__error__" not in allowed_stock
    assert allowed_stock["total"] == 1

    # Audit includes tool, actor, request and result but not raw credentials.
    with db.session() as session:
        audits = list(
            session.scalars(
                select(AuditLog)
                .where(AuditLog.action == "mcp.tool_call")
                .order_by(AuditLog.occurred_at)
            ).all()
        )
        assert audits
        assert all(audit.target_type == "mcp" for audit in audits)
        assert {audit.target_id for audit in audits} >= {"search_parts", "get_stock"}
        assert all(audit.actor_id for audit in audits)
        assert all(audit.request_id for audit in audits)
        assert all(read_token not in json.dumps(audit.details or {}) for audit in audits)

    # Token revocation takes effect on the next tool call, even inside an HTTP session.
    token_id = next(
        item["id"]
        for item in client.get("/api/v1/api-tokens").json()
        if item["name"] == "mcp-inventory"
    )
    revoked = client.post(f"/api/v1/api-tokens/{token_id}/revoke")
    assert revoked.status_code == 200
    after_revoke = _rpc(
        client,
        narrow_token,
        "tools/call",
        {"name": "get_stock", "arguments": {"part_id": part["id"]}},
    )
    assert after_revoke.status_code == 401
    assert after_revoke.json()["error"] == "invalid_token"


def test_mcp_resources_prompts_and_role_downgrade(auth_client: TestClient, db: Database):
    client = auth_client
    _enable(client)
    category = create_category(client, "MCPR", "MCP Resource")
    part = create_part(
        client,
        name="MCP Resource Part",
        mpn="MCP-R",
        category_id=category["id"],
        base_unit="pcs",
    )
    token = create_token(client, scopes=["materials:read", "projects:read"], name="mcp-res")[
        "token"
    ]
    _initialize(client, token)
    listed_resources = _rpc(client, token, "resources/list")
    assert listed_resources.status_code == 200
    templates = _rpc(client, token, "resources/templates/list")
    template_uris = {
        item["uriTemplate"] for item in templates.json()["result"]["resourceTemplates"]
    }
    assert "partstow://parts/{part_id}" in template_uris
    read = _rpc(
        client,
        token,
        "resources/read",
        {"uri": f"partstow://parts/{part['id']}"},
    )
    assert read.status_code == 200, read.text
    body = read.json()
    assert "result" in body, body
    content = body["result"]["contents"][0]["text"]
    assert "MCP Resource Part" in content
    prompts = _rpc(client, token, "prompts/list")
    names = {item["name"] for item in prompts.json()["result"]["prompts"]}
    assert names == {
        "compare_power_devices",
        "analyze_project_shortage",
        "find_alternative_stock",
        "review_bom",
        "procurement_progress_summary",
    }
    prompt = _rpc(
        client,
        token,
        "prompts/get",
        {"name": "compare_power_devices", "arguments": {"part_ids": part["id"]}},
    )
    assert prompt.status_code == 200
    prompt_text = json.dumps(prompt.json()["result"])
    assert "compare_parts" in prompt_text
    assert part["id"] in prompt_text

    # A Viewer role token may still read; disabling the owning user invalidates it.
    viewer = client.post(
        "/api/v1/users",
        json={
            "username": "mcpviewer",
            "display_name": "MCP Viewer",
            "password": "Viewer-password-123",
            "role": "Viewer",
        },
    )
    assert viewer.status_code == 201, viewer.text
    viewer_token = create_token(
        client, scopes=["materials:read"], user_id=viewer.json()["id"], name="mcp-viewer"
    )["token"]
    _initialize(client, viewer_token)
    assert _tool(client, viewer_token, "search_parts", {"q": "MCP-R"})["total"] == 1
    disabled = client.patch(f"/api/v1/users/{viewer.json()['id']}", json={"status": "disabled"})
    assert disabled.status_code == 200, disabled.text
    denied = _rpc(
        client,
        viewer_token,
        "tools/call",
        {"name": "search_parts", "arguments": {"q": "MCP-R"}},
    )
    assert denied.status_code == 401


def test_mcp_rate_limit_and_body_size(auth_client: TestClient):
    client = auth_client
    _enable(client)
    token = create_token(client, scopes=["materials:read"], name="mcp-limits")["token"]
    _initialize(client, token)
    client.app.state.settings.mcp_rate_limit_per_minute = 2
    first = _rpc(client, token, "tools/list")
    second = _rpc(client, token, "tools/list")
    assert first.status_code == 200
    assert second.status_code == 429

    # Body limit is enforced before the MCP transport processes a request.
    another = create_token(client, scopes=["materials:read"], name="mcp-body")["token"]
    client.app.state.settings.mcp_max_request_body_bytes = 128
    oversized = client.post(
        "/mcp",
        headers=_mcp_headers(another),
        content=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        + " " * 300,
    )
    assert oversized.status_code == 413
    assert oversized.json()["error"] == "payload_too_large"
