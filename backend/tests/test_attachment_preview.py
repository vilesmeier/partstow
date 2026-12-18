from __future__ import annotations

import base64

from fastapi.testclient import TestClient

from tests.test_auth_rbac import create_local_user, logged_in_client


def create_attachment_part(client: TestClient) -> str:
    category = client.post("/api/v1/categories", json={"code": "PREV", "name": "Preview"})
    assert category.status_code == 201, category.text
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "PREV-1",
            "name": "Preview Part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201, part.text
    return part.json()["id"]


def test_attachment_preview_detects_actual_content_and_headers(auth_client: TestClient, app):
    part_id = create_attachment_part(auth_client)
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAusB9Wl0n0sAAAAASUVORK5CYII="
    )
    pdf = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={
            "file": (
                "datasheet.pdf",
                b"%PDF-1.4\npreview test\n",
                "application/pdf",
            )
        },
    )
    assert pdf.status_code == 201, pdf.text
    pdf_id = pdf.json()["id"]
    assert pdf.json()["previewable"] is True

    image = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={"file": ("image.png", png_bytes, "image/png")},
    )
    assert image.status_code == 201, image.text
    image_id = image.json()["id"]
    assert image.json()["previewable"] is True

    pdf_preview = auth_client.get(f"/api/v1/attachments/{pdf_id}/preview")
    assert pdf_preview.status_code == 200, pdf_preview.text
    assert pdf_preview.headers["content-type"].startswith("application/pdf")
    assert "inline" in pdf_preview.headers["content-disposition"]
    assert pdf_preview.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in pdf_preview.headers["content-security-policy"]
    assert "no-store" in pdf_preview.headers["cache-control"]
    assert pdf_preview.content.startswith(b"%PDF-")
    image_preview = auth_client.get(f"/api/v1/attachments/{image_id}/preview")
    assert image_preview.status_code == 200, image_preview.text
    assert image_preview.headers["content-type"].startswith("image/png")
    assert image_preview.content == png_bytes

    create_local_user(auth_client, "preview-viewer", "Viewer")
    with logged_in_client(app, "preview-viewer", "User-password-123") as viewer:
        allowed = viewer.get(f"/api/v1/attachments/{image_id}/preview")
        assert allowed.status_code == 200
    with TestClient(app) as anonymous:
        denied = anonymous.get(f"/api/v1/attachments/{pdf_id}/preview")
        assert denied.status_code == 401


def test_attachment_preview_rejects_spoofed_and_active_content(
    auth_client: TestClient,
):
    part_id = create_attachment_part(auth_client)
    spoofed_pdf = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={
            "file": (
                "fake.pdf",
                b"<html><script>alert(1)</script></html>",
                "application/pdf",
            )
        },
    )
    assert spoofed_pdf.status_code == 201, spoofed_pdf.text
    assert spoofed_pdf.json()["previewable"] is False
    fake_preview = auth_client.get(f"/api/v1/attachments/{spoofed_pdf.json()['id']}/preview")
    assert fake_preview.status_code == 415
    assert fake_preview.json()["code"] == "preview_not_supported"
    fake_download = auth_client.get(f"/api/v1/attachments/{spoofed_pdf.json()['id']}/download")
    assert fake_download.status_code == 200
    assert "attachment" in fake_download.headers["content-disposition"]

    text = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={"file": ("notes.txt", b"<script>alert(1)</script>", "text/plain")},
    )
    assert text.status_code == 201
    assert text.json()["previewable"] is False
    assert auth_client.get(f"/api/v1/attachments/{text.json()['id']}/preview").status_code == 415

    disguised_png = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        files={
            "file": (
                "photo.jpg",
                b"%PDF-1.4\nactual pdf disguised as jpg\n",
                "image/jpeg",
            )
        },
    )
    assert disguised_png.status_code == 201, disguised_png.text
    assert disguised_png.json()["previewable"] is True
    disguised_preview = auth_client.get(f"/api/v1/attachments/{disguised_png.json()['id']}/preview")
    assert disguised_preview.status_code == 200
    assert disguised_preview.headers["content-type"].startswith("application/pdf")

    link = auth_client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={"title": "External", "url": "https://example.com/resource.pdf"},
    )
    assert link.status_code == 201
    assert link.json()["previewable"] is False
    link_preview = auth_client.get(f"/api/v1/attachments/{link.json()['id']}/preview")
    assert link_preview.status_code == 404

    listed = auth_client.get(f"/api/v1/parts/{part_id}/attachments").json()
    by_id = {item["id"]: item for item in listed}
    assert by_id[spoofed_pdf.json()["id"]]["previewable"] is False
    assert by_id[disguised_png.json()["id"]]["previewable"] is True


def test_attachment_preview_recognizes_supported_raster_signatures(
    auth_client: TestClient,
):
    part_id = create_attachment_part(auth_client)
    files = {
        "scan.jpg": (b"\xff\xd8\xff\xe0" + b"0" * 20, "image/jpeg", "image/jpeg"),
        "scan.gif": (b"GIF89a" + b"0" * 20, "image/gif", "image/gif"),
        "scan.webp": (
            b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"0" * 20,
            "image/webp",
            "image/webp",
        ),
        "scan.bmp": (b"BM" + b"0" * 20, "image/bmp", "image/bmp"),
    }
    for filename, (content, upload_mime, expected_mime) in files.items():
        upload = auth_client.post(
            f"/api/v1/parts/{part_id}/attachments",
            files={"file": (filename, content, upload_mime)},
        )
        assert upload.status_code == 201, upload.text
        assert upload.json()["previewable"] is True
        preview = auth_client.get(f"/api/v1/attachments/{upload.json()['id']}/preview")
        assert preview.status_code == 200, preview.text
        assert preview.headers["content-type"].startswith(expected_mime)
