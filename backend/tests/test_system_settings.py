from __future__ import annotations

from fastapi.testclient import TestClient


def test_settings_timezone_oidc_mapping_and_secret_redaction(auth_client: TestClient, app, db):
    updated = auth_client.patch(
        "/api/v1/settings",
        json={
            "timezone": "UTC",
            "oidc_group_role_mappings": {
                "engineers": "Editor",
                "operators": "Operator",
            },
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["settings"]["timezone"] == "UTC"
    assert body["settings"]["oidc_group_role_mappings"] == {
        "engineers": "Editor",
        "operators": "Operator",
    }
    assert body["database_type"] in {"sqlite", "postgresql"}
    assert "secret" not in updated.text.lower()
    assert "password" not in updated.text.lower()

    with TestClient(app) as public:
        meta = public.get("/api/v1/meta")
        assert meta.status_code == 200
        assert meta.json()["timezone"] == "UTC"
        assert any(family["name"] == "resistance" for family in meta.json()["unit_families"])
        assert ".pdf" in meta.json()["allowed_extensions"]

    invalid_timezone = auth_client.patch("/api/v1/settings", json={"timezone": "Mars/Olympus"})
    assert invalid_timezone.status_code == 422
    assert invalid_timezone.json()["code"] == "invalid_timezone"
    invalid_role = auth_client.patch(
        "/api/v1/settings",
        json={"oidc_group_role_mappings": {"engineers": "SuperUser"}},
    )
    assert invalid_role.status_code == 422
    logs = auth_client.get("/api/v1/audit-logs", params={"action": "settings.update"})
    assert logs.status_code == 200
    assert logs.json()["total"] >= 1


def test_health_and_public_meta(auth_client: TestClient):
    assert auth_client.get("/api/v1/health/live").status_code == 200
    ready = auth_client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"database": "ok", "storage": "ok"}
