from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import Database
from app.core.security import sha256_hex
from app.models import ApiToken

ADMIN_PASSWORD = "Admin-password-123"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_token(
    client: TestClient,
    *,
    scopes: list[str],
    name: str = "automation",
    expires_in_days: int | None = None,
    user_id: str | None = None,
) -> dict:
    payload: dict[str, object] = {"name": name, "scopes": scopes}
    if expires_in_days is not None:
        payload["expires_in_days"] = expires_in_days
    if user_id is not None:
        payload["user_id"] = user_id
    response = client.post("/api/v1/api-tokens", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_token_creation_shows_secret_once_and_stores_only_digest(
    auth_client: TestClient, db: Database
):
    created = create_token(auth_client, scopes=["materials:read"], name="read-only")
    raw = created["token"]
    assert raw.startswith("pst_")
    assert len(raw) > 40
    assert created["token_prefix"] == raw[:12]
    assert created["scopes"] == ["materials:read"]
    assert created["status"] == "active"
    assert "warning" in created
    listed = auth_client.get("/api/v1/api-tokens")
    assert listed.status_code == 200
    body = listed.json()
    assert len(body) == 1
    assert "token" not in body[0]
    assert "token_hash" not in body[0]
    assert raw not in listed.text
    with db.session() as session:
        row = session.scalar(select(ApiToken))
        assert row is not None
        assert row.token_hash == sha256_hex(raw)
        assert row.token_hash != raw
        assert row.token_prefix == raw[:12]
        assert raw not in str(row.scopes_json)


def test_bearer_token_authentication_and_scope_enforcement(auth_client: TestClient):
    created = create_token(auth_client, scopes=["materials:read"])
    raw = created["token"]
    anonymous = TestClient(auth_client.app)

    parts = anonymous.get("/api/v1/parts", headers=_bearer(raw))
    assert parts.status_code == 200, parts.text

    me = anonymous.get("/api/v1/auth/me", headers=_bearer(raw))
    assert me.status_code == 200
    assert me.json()["auth_method"] == "token"
    assert me.json()["token_scopes"] == ["materials:read"]
    assert me.json()["csrf_token"] == ""

    # Read-only scope cannot exercise a write permission/path.
    denied = anonymous.post(
        "/api/v1/categories",
        headers=_bearer(raw),
        json={"code": "TOK", "name": "Token category"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "insufficient_scope"

    # Tokens cannot access system administration or token management.
    for method, path in (
        ("get", "/api/v1/settings"),
        ("get", "/api/v1/users"),
        ("get", "/api/v1/audit-logs"),
        ("get", "/api/v1/api-tokens"),
    ):
        response = getattr(anonymous, method)(path, headers=_bearer(raw))
        assert response.status_code == 403, (path, response.text)
        assert response.json()["code"] == "token_scope_not_allowed"

    # Token never appears in URL query parameters.
    query_attempt = anonymous.get("/api/v1/parts", params={"access_token": raw})
    assert query_attempt.status_code == 401

    invalid = anonymous.get("/api/v1/parts", headers=_bearer("pst_invalid"))
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "invalid_token"


def test_write_token_runs_without_csrf_and_respects_rbac(
    auth_client: TestClient, admin_credentials
):
    created = create_token(auth_client, scopes=["materials:write", "materials:read"])
    raw = created["token"]
    anonymous = TestClient(auth_client.app)
    response = anonymous.post(
        "/api/v1/categories",
        headers=_bearer(raw),
        json={"code": "TOK", "name": "Token category"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["code"] == "TOK"


def test_token_scope_cannot_exceed_owner_permissions_and_rbac_changes_apply(
    auth_client: TestClient, db: Database
):
    editor = auth_client.post(
        "/api/v1/users",
        json={
            "username": "editor1",
            "display_name": "Editor One",
            "password": "Editor-password-123",
            "role": "Editor",
        },
    )
    assert editor.status_code == 201, editor.text
    editor_id = editor.json()["id"]
    viewer = auth_client.post(
        "/api/v1/users",
        json={
            "username": "viewer1",
            "display_name": "Viewer One",
            "password": "Viewer-password-123",
            "role": "Viewer",
        },
    )
    assert viewer.status_code == 201, viewer.text
    viewer_id = viewer.json()["id"]

    forbidden_scope = auth_client.post(
        "/api/v1/api-tokens",
        json={
            "name": "too-wide",
            "scopes": ["inventory:write"],
            "user_id": viewer_id,
        },
    )
    assert forbidden_scope.status_code == 422
    assert forbidden_scope.json()["code"] == "scope_not_allowed"

    unknown_scope = auth_client.post(
        "/api/v1/api-tokens",
        json={"name": "unknown", "scopes": ["materials:admin"]},
    )
    assert unknown_scope.status_code == 422
    assert unknown_scope.json()["code"] == "invalid_scope"

    category = auth_client.post("/api/v1/categories", json={"code": "TOK", "name": "Tok"})
    assert category.status_code == 201
    part = auth_client.post(
        "/api/v1/parts",
        json={
            "name": "Token test part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201, part.text
    location = auth_client.post(
        "/api/v1/locations", json={"code": "TOK-LOC", "name": "Token location"}
    )
    assert location.status_code == 201

    token = create_token(
        auth_client,
        scopes=["inventory:write"],
        user_id=editor_id,
        name="editor-stock",
    )
    raw = token["token"]
    anonymous = TestClient(auth_client.app)
    receive = anonymous.post(
        "/api/v1/inventory/receive",
        headers=_bearer(raw),
        json={
            "part_id": part.json()["id"],
            "location_id": location.json()["id"],
            "lot_code": "TOK-LOT",
            "quantity": "1",
        },
    )
    assert receive.status_code == 200, receive.text

    # Same token cannot read material data or use the material write family.
    assert anonymous.get("/api/v1/parts", headers=_bearer(raw)).status_code == 403
    category_write = anonymous.post(
        "/api/v1/categories",
        headers=_bearer(raw),
        json={"code": "TOK2", "name": "Denied"},
    )
    assert category_write.status_code == 403

    downgrade = auth_client.patch(f"/api/v1/users/{editor_id}", json={"role": "Viewer"})
    assert downgrade.status_code == 200, downgrade.text
    denied = anonymous.post(
        "/api/v1/inventory/receive",
        headers=_bearer(raw),
        json={
            "part_id": part.json()["id"],
            "location_id": location.json()["id"],
            "lot_code": "TOK-LOT",
            "quantity": "1",
        },
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "permission_denied"

    # Disabling the user invalidates existing tokens for other scopes as well.
    read_token = create_token(
        auth_client, scopes=["materials:read"], user_id=viewer_id, name="viewer-read"
    )
    assert anonymous.get("/api/v1/parts", headers=_bearer(read_token["token"])).status_code == 200
    disabled = auth_client.patch(f"/api/v1/users/{viewer_id}", json={"status": "disabled"})
    assert disabled.status_code == 200, disabled.text
    invalid = anonymous.get("/api/v1/parts", headers=_bearer(read_token["token"]))
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "invalid_token"


def test_token_expiry_revocation_and_audit(auth_client: TestClient, db: Database):
    created = create_token(
        auth_client, scopes=["materials:read"], name="expiring", expires_in_days=1
    )
    raw = created["token"]
    anonymous = TestClient(auth_client.app)
    assert anonymous.get("/api/v1/parts", headers=_bearer(raw)).status_code == 200
    with db.session() as session:
        row = session.get(ApiToken, created["id"])
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    expired = anonymous.get("/api/v1/parts", headers=_bearer(raw))
    assert expired.status_code == 401
    listed = auth_client.get("/api/v1/api-tokens").json()
    assert listed[0]["status"] == "expired"

    active = create_token(auth_client, scopes=["materials:read"], name="revoke-me")
    raw_active = active["token"]
    assert anonymous.get("/api/v1/parts", headers=_bearer(raw_active)).status_code == 200
    revoked = auth_client.post(f"/api/v1/api-tokens/{active['id']}/revoke")
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert revoked.json()["revoked_at"] is not None
    assert anonymous.get("/api/v1/parts", headers=_bearer(raw_active)).status_code == 401
    # Revocation is idempotent.
    again = auth_client.post(f"/api/v1/api-tokens/{active['id']}/revoke")
    assert again.status_code == 200
    assert again.json()["status"] == "revoked"
    audit = auth_client.get("/api/v1/audit-logs", params={"action": "api_token.create"}).json()
    assert audit["total"] >= 2
    revoke_audit = auth_client.get(
        "/api/v1/audit-logs", params={"action": "api_token.revoke"}
    ).json()
    assert revoke_audit["total"] == 1
    assert raw_active not in str(audit)
    assert raw not in str(revoke_audit)


def test_token_management_permissions_and_listing(auth_client: TestClient):
    editor = auth_client.post(
        "/api/v1/users",
        json={
            "username": "editor2",
            "display_name": "Editor Two",
            "password": "Editor-password-123",
            "role": "Editor",
        },
    )
    assert editor.status_code == 201
    editor_id = editor.json()["id"]

    admin_token = create_token(
        auth_client, scopes=["materials:read"], user_id=editor_id, name="admin-created"
    )
    other = create_token(auth_client, scopes=["materials:read"], name="admin-own")

    editor_client = TestClient(auth_client.app)
    login = editor_client.post(
        "/api/v1/auth/local/login",
        json={"username": "editor2", "password": "Editor-password-123"},
    )
    assert login.status_code == 200, login.text
    editor_client.headers["X-CSRF-Token"] = login.json()["csrf_token"]

    own = editor_client.get("/api/v1/api-tokens")
    assert own.status_code == 200
    assert [item["id"] for item in own.json()] == [admin_token["id"]]
    assert editor_client.get("/api/v1/api-tokens", params={"all": "true"}).status_code == 403
    assert editor_client.post(f"/api/v1/api-tokens/{other['id']}/revoke").status_code == 404
    assert (
        editor_client.post(
            "/api/v1/api-tokens",
            json={
                "name": "for-other",
                "scopes": ["materials:read"],
                "user_id": "someone-else",
            },
        ).status_code
        == 403
    )
    all_tokens = auth_client.get("/api/v1/api-tokens", params={"all": "true"})
    assert all_tokens.status_code == 200
    assert {item["id"] for item in all_tokens.json()} == {
        admin_token["id"],
        other["id"],
    }
    # Token authentication cannot manage tokens.
    anonymous = TestClient(auth_client.app)
    assert (
        anonymous.get("/api/v1/api-tokens", headers=_bearer(admin_token["token"])).status_code
        == 403
    )
