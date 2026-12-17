from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_auth_rbac import create_local_user, login


def create_part(client: TestClient) -> tuple[str, str]:
    category = client.post("/api/v1/categories", json={"code": "ATT", "name": "Attachments"})
    assert category.status_code == 201, category.text
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "ATT-1",
            "name": "Attachment Part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201, part.text
    return part.json()["id"], category.json()["id"]


def test_file_upload_download_delete_and_metadata(auth_client: TestClient, app):
    part_id, _ = create_part(auth_client)
    content = b"%PDF-1.4\nexample datasheet\n"
    upload = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={"title": "Datasheet", "doc_type": "datasheet", "note": "Rev A"},
        files={"file": ("../../datasheet.pdf", content, "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    attachment = upload.json()
    assert attachment["kind"] == "file"
    assert attachment["title"] == "Datasheet"
    assert attachment["filename"] == "datasheet.pdf"
    assert attachment["size_bytes"] == len(content)
    assert attachment["sha256"]
    assert attachment["doc_type"] == "datasheet"
    assert attachment["state"] == "available"

    listed = auth_client.get(f"/api/v1/parts/{part_id}/attachments")
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == attachment["id"]

    download = auth_client.get(f"/api/v1/attachments/{attachment['id']}/download")
    assert download.status_code == 200
    assert download.content == content
    assert "attachment" in download.headers["content-disposition"]

    with TestClient(app) as anonymous:
        assert anonymous.get(f"/api/v1/attachments/{attachment['id']}/download").status_code == 401
        assert anonymous.get(f"/api/v1/parts/{part_id}/attachments").status_code == 401

    deleted = auth_client.delete(f"/api/v1/parts/{part_id}/attachments/{attachment['id']}")
    assert deleted.status_code == 204
    assert auth_client.get(f"/api/v1/attachments/{attachment['id']}/download").status_code == 404


def test_link_attachment_does_not_fetch_and_validates_url(auth_client: TestClient):
    part_id, _ = create_part(auth_client)
    link = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={
            "title": "Vendor page",
            "url": "https://example.com/part",
            "doc_type": "datasheet",
        },
    )
    assert link.status_code == 201, link.text
    body = link.json()
    assert body["kind"] == "link"
    assert body["url"] == "https://example.com/part"
    assert auth_client.get(f"/api/v1/attachments/{body['id']}/download").status_code == 404
    invalid = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={"title": "Bad", "url": "javascript:alert(1)"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_url"
    missing_title = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={"url": "https://example.com/no-title"},
    )
    assert missing_title.status_code == 422
    credentials = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={"title": "Creds", "url": "https://user:pass@example.com/file"},
    )
    assert credentials.status_code == 422


def test_attachment_type_and_size_limits(auth_client: TestClient):
    part_id, _ = create_part(auth_client)
    forbidden_type = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    )
    assert forbidden_type.status_code == 422
    assert forbidden_type.json()["code"] == "file_type_not_allowed"
    too_large = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={
            "file": (
                "large.pdf",
                b"x" * (2 * 1024 * 1024 + 1),
                "application/pdf",
            )
        },
    )
    assert too_large.status_code == 413
    assert too_large.json()["code"] == "payload_too_large"
    empty = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 422
    assert empty.json()["code"] == "empty_file"


def test_attachment_permissions_and_archived_part(auth_client: TestClient, app):
    part_id, _ = create_part(auth_client)
    create_local_user(auth_client, "viewer-att", "Viewer")
    upload = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert upload.status_code == 201
    attachment_id = upload.json()["id"]
    with TestClient(app) as viewer:
        login(viewer, "viewer-att", "User-password-123")
        assert viewer.get(f"/api/v1/parts/{part_id}/attachments").status_code == 200
        assert viewer.get(f"/api/v1/attachments/{attachment_id}/download").status_code == 200
        forbidden = viewer.post(
            f"/api/v1/parts/{part_id}/attachments",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert forbidden.status_code == 403
    archived = auth_client.post(f"/api/v1/parts/{part_id}/archive", json={"revision": 1})
    assert archived.status_code == 200
    blocked = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={"title": "Link", "url": "https://example.com"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "part_archived"
