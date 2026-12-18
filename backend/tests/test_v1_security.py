from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient


def test_security_headers_and_no_cors_wildcard(auth_client: TestClient):
    response = auth_client.get("/api/v1/health/live", headers={"Origin": "https://evil.example"})
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]
    assert "access-control-allow-origin" not in response.headers

    docs = auth_client.get("/api/docs")
    assert docs.status_code == 200
    assert "Swagger UI" in docs.text
    assert "api/docs" in str(docs.request.url)


def test_hsts_only_when_https_base_url_is_configured(auth_client: TestClient, settings):
    plain = auth_client.get("/api/v1/health/live")
    assert "Strict-Transport-Security" not in plain.headers
    settings.base_url = "https://parts.example.com"
    secure = auth_client.get("/api/v1/health/live")
    assert "max-age=31536000" in secure.headers["Strict-Transport-Security"]


def test_oversized_request_body_is_rejected_before_parsing(auth_client: TestClient):
    response = auth_client.post(
        "/api/v1/parts/bulk-edit",
        content=b"x" * (6 * 1024 * 1024),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"
    assert response.json()["request_id"]


def test_xlsx_archive_with_unsafe_member_path_is_rejected(auth_client: TestClient):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../evil.txt", "x")
        archive.writestr("xl/workbook.xml", "<workbook/>")
    buffer.seek(0)
    response = auth_client.post(
        "/api/v1/imports/preview",
        data={"import_type": "parts"},
        files={
            "file": (
                "evil.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_import_file"


def test_api_tokens_cannot_bypass_attachment_scope(auth_client: TestClient):
    category = auth_client.post("/api/v1/categories", json={"code": "ATT", "name": "Attach"})
    assert category.status_code == 201
    part = auth_client.post(
        "/api/v1/parts",
        json={
            "name": "Attachment part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201
    upload = auth_client.post(
        f"/api/v1/parts/{part.json()['id']}/attachments",
        data={"title": "manual"},
        files={"file": ("manual.txt", b"attachment content", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    attachment_id = upload.json()["id"]
    anonymous = TestClient(auth_client.app)

    material_token = auth_client.post(
        "/api/v1/api-tokens",
        json={"name": "materials", "scopes": ["materials:read"]},
    ).json()["token"]
    denied = anonymous.get(
        f"/api/v1/attachments/{attachment_id}/download",
        headers={"Authorization": f"Bearer {material_token}"},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "insufficient_scope"

    attachment_token = auth_client.post(
        "/api/v1/api-tokens",
        json={"name": "attachments", "scopes": ["attachments:read"]},
    ).json()["token"]
    allowed = anonymous.get(
        f"/api/v1/attachments/{attachment_id}/download",
        headers={"Authorization": f"Bearer {attachment_token}"},
    )
    assert allowed.status_code == 200
    assert allowed.content == b"attachment content"

    write_denied = anonymous.delete(
        f"/api/v1/parts/{part.json()['id']}/attachments/{attachment_id}",
        headers={"Authorization": f"Bearer {material_token}"},
    )
    assert write_denied.status_code == 403


def test_openapi_contract_surface(auth_client: TestClient):
    response = auth_client.get("/api/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["version"]
    schemes = schema["components"]["securitySchemes"]
    assert schemes["BearerAuth"]["scheme"] == "bearer"
    assert schemes["SessionAuth"]["in"] == "cookie"
    assert "ErrorEnvelope" in schema["components"]["schemas"]
    paths = schema["paths"]
    for path in (
        "/api/v1/api-tokens",
        "/api/v1/api-tokens/{token_id}/revoke",
        "/api/v1/external/providers",
        "/api/v1/external/providers/{provider}",
        "/api/v1/external/providers/{provider}/test",
        "/api/v1/external/search",
        "/api/v1/external/map",
        "/api/v1/external/compare",
        "/api/v1/external/apply",
        "/api/v1/external/parts",
    ):
        assert path in paths, path
    assert paths["/api/v1/parts"]["get"]["security"] == [
        {"SessionAuth": []},
        {"BearerAuth": []},
    ]
    assert paths["/api/v1/parts"]["post"]["security"] == [
        {"SessionAuth": []},
        {"BearerAuth": []},
    ]
    csrf_headers = [
        parameter
        for parameter in paths["/api/v1/parts"]["post"]["parameters"]
        if parameter.get("name") == "X-CSRF-Token"
    ]
    assert csrf_headers
    assert "security" not in paths["/api/v1/health/live"]["get"]
    assert "401" in paths["/api/v1/parts"]["get"]["responses"]
    assert "default" in paths["/api/v1/parts"]["get"]["responses"]
    assert "Idempotency-Key" in {
        parameter["name"] for parameter in paths["/api/v1/inventory/receive"]["post"]["parameters"]
    }
    tags = {tag["name"] for tag in schema.get("tags", [])}
    assert {"external", "api-tokens", "auth", "parts"} <= tags


def test_export_and_dashboard_tokens_require_matching_read_scopes(auth_client: TestClient):
    anonymous = TestClient(auth_client.app)

    def token(name: str, scopes: list[str]) -> dict[str, str]:
        response = auth_client.post("/api/v1/api-tokens", json={"name": name, "scopes": scopes})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}

    export_only = token("export-only", ["data:export"])
    denied = anonymous.get("/api/v1/exports/parts", headers=export_only)
    assert denied.status_code == 403
    assert denied.json()["code"] == "insufficient_scope"

    material_export = token("material-export", ["data:export", "materials:read"])
    parts_export = anonymous.get("/api/v1/exports/parts", headers=material_export)
    assert parts_export.status_code == 200
    purchase_export = anonymous.get("/api/v1/exports/purchase-orders", headers=material_export)
    assert purchase_export.status_code == 403
    assert purchase_export.json()["code"] == "insufficient_scope"

    material_only = token("material-only", ["materials:read"])
    dashboard_denied = anonymous.get("/api/v1/dashboard", headers=material_only)
    assert dashboard_denied.status_code == 403
    assert dashboard_denied.json()["code"] == "insufficient_scope"
    all_read = token(
        "all-read",
        [
            "materials:read",
            "inventory:read",
            "projects:read",
            "purchase:read",
        ],
    )
    dashboard_ok = anonymous.get("/api/v1/dashboard", headers=all_read)
    assert dashboard_ok.status_code == 200, dashboard_ok.text
