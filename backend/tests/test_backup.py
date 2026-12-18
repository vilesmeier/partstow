from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import ConflictError
from app.models import (
    ApiToken,
    Attachment,
    BomItem,
    BomVersion,
    ExternalDataRecord,
    Part,
    Project,
    PurchaseOrder,
    PurchaseRequest,
    StockItem,
    User,
)
from app.modules.system.backup import BackupService


def seed_backup_source(auth_client: TestClient, db: Database) -> dict:
    category = auth_client.post("/api/v1/categories", json={"code": "BAK", "name": "Backup"})
    assert category.status_code == 201, category.text
    part = auth_client.post(
        "/api/v1/parts",
        json={
            "internal_code": "BAK-1",
            "name": "Backup Part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201, part.text
    location = auth_client.post(
        "/api/v1/locations", json={"code": "BAK-LOC", "name": "Backup Location"}
    )
    assert location.status_code == 201, location.text
    receive = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part.json()["id"],
            "location_id": location.json()["id"],
            "lot_code": "BAK-LOT",
            "quantity": "7",
        },
    )
    assert receive.status_code == 200, receive.text
    project = auth_client.post("/api/v1/projects", json={"code": "BAK-P", "name": "Backup Project"})
    assert project.status_code == 201, project.text
    bom = auth_client.post(
        f"/api/v1/projects/{project.json()['id']}/boms",
        json={"code": "MAIN", "name": "Backup BOM"},
    )
    assert bom.status_code == 201, bom.text
    version = auth_client.post(f"/api/v1/boms/{bom.json()['id']}/versions", json={"version": "A"})
    assert version.status_code == 201, version.text
    item = auth_client.post(
        f"/api/v1/bom-versions/{version.json()['id']}/items",
        json={
            "part_id": part.json()["id"],
            "designators": "Q1",
            "quantity": "1",
            "unit": "pcs",
        },
    )
    assert item.status_code == 201, item.text
    released = auth_client.post(f"/api/v1/bom-versions/{version.json()['id']}/release")
    assert released.status_code == 200, released.text
    request = auth_client.post(
        "/api/v1/purchase-requests",
        json={"part_id": part.json()["id"], "quantity": "2"},
    )
    assert request.status_code == 201, request.text
    confirmed_request = auth_client.post(
        f"/api/v1/purchase-requests/{request.json()['id']}/confirm"
    )
    assert confirmed_request.status_code == 200, confirmed_request.text
    supplier = auth_client.post("/api/v1/suppliers", json={"name": "Backup Supplier"})
    assert supplier.status_code == 201, supplier.text
    order = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier.json()["id"],
            "order_no": "BAK-ORDER",
            "items": [{"part_id": part.json()["id"], "quantity": "2"}],
        },
    )
    assert order.status_code == 201, order.text
    confirmed_order = auth_client.post(
        f"/api/v1/purchase-orders/{order.json()['id']}/confirm", json={}
    )
    assert confirmed_order.status_code == 200, confirmed_order.text
    upload = auth_client.post(
        f"/api/v1/parts/{part.json()['id']}/attachments",
        data={"title": "Backup file"},
        files={"file": ("backup.txt", b"backup-content", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    token = auth_client.post(
        "/api/v1/api-tokens",
        json={"name": "backup-token", "scopes": ["materials:read"]},
    )
    assert token.status_code == 200, token.text
    with db.session() as session:
        session.add(
            ExternalDataRecord(
                part_id=part.json()["id"],
                provider="digikey",
                external_id="311-10.0KHRCT-ND",
                source_url="https://www.digikey.com/en/products/detail/example",
                queried_at=datetime.now(UTC),
                applied_at=datetime.now(UTC),
                applied_by=session.scalar(select(User.id).where(User.username == "admin")),
                action="update",
                applied_fields_json=["mpn", "package"],
            )
        )
        session.commit()
    return {
        "part_id": part.json()["id"],
        "attachment_id": upload.json()["id"],
        "project_id": project.json()["id"],
        "bom_version_id": version.json()["id"],
        "request_id": request.json()["id"],
        "order_id": order.json()["id"],
        "token_id": token.json()["id"],
        "token_prefix": token.json()["token_prefix"],
        "token": token.json()["token"],
    }


def test_sqlite_backup_and_restore_roundtrip(
    auth_client: TestClient, db: Database, tmp_path: Path, admin_credentials
):
    if db.dialect_name != "sqlite":
        pytest.skip("SQLite backup test runs in the --db=sqlite matrix")
    ids = seed_backup_source(auth_client, db)
    source_settings = db.settings
    archive = tmp_path / "partstow-backup.tar.gz"
    created = BackupService(source_settings, db).create(archive)
    assert created == archive
    assert archive.stat().st_size > 0

    target_data = tmp_path / "target-data"
    target_database = tmp_path / "target.db"
    target_settings = Settings(
        _env_file=None,
        **{
            **source_settings.model_dump(),
            "data_dir": target_data,
            "database_url": f"sqlite:///{target_database}",
        },
    )
    target_db = Database(target_settings)
    summary = BackupService(target_settings, target_db).restore(archive)
    assert summary["database_type"] == "sqlite"
    assert summary["attachments"] == 1
    again = BackupService(target_settings, target_db)
    with pytest.raises(ConflictError):
        again.restore(archive)
    assert again.restore(archive, force=True)["attachments"] == 1
    restored_db = Database(target_settings)
    try:
        with restored_db.session() as session:
            assert session.scalar(select(func.count()).select_from(Part)) == 1
            assert session.scalar(select(func.count()).select_from(Project)) == 1
            assert session.scalar(select(func.count()).select_from(BomVersion)) == 1
            assert session.scalar(select(func.count()).select_from(BomItem)) == 1
            assert session.scalar(select(func.count()).select_from(PurchaseRequest)) == 1
            assert session.scalar(select(func.count()).select_from(PurchaseOrder)) == 1
            assert session.scalar(select(func.count()).select_from(ApiToken)) == 1
            assert session.scalar(select(func.count()).select_from(ExternalDataRecord)) == 1
            restored_order = session.get(PurchaseOrder, ids["order_id"])
            assert restored_order is not None and restored_order.state == "ordered"
            restored_request = session.get(PurchaseRequest, ids["request_id"])
            assert restored_request is not None and restored_request.state == "confirmed"
            item = session.scalar(select(StockItem))
            assert item is not None and item.quantity == 7
            attachment = session.get(Attachment, ids["attachment_id"])
            assert attachment is not None and attachment.kind == "file"
            assert attachment.storage_key is not None
            stored = (
                target_data / "attachments" / attachment.storage_key[:2] / attachment.storage_key
            )
            assert stored.read_bytes() == b"backup-content"
            restored_token = session.get(ApiToken, ids["token_id"])
            assert restored_token is not None
            assert restored_token.token_prefix == ids["token_prefix"]
            provenance = session.scalar(select(ExternalDataRecord))
            assert provenance is not None
            assert provenance.applied_fields_json == ["mpn", "package"]
    finally:
        restored_db.dispose()
    from app.main import create_app

    with TestClient(create_app(target_settings)) as restored_client:
        login = restored_client.post(
            "/api/v1/auth/local/login",
            json={
                "username": admin_credentials.username,
                "password": admin_credentials.password,
            },
        )
        assert login.status_code == 200, login.text
        parts = restored_client.get(
            "/api/v1/parts",
            headers={"Authorization": f"Bearer {ids['token']}"},
        )
        assert parts.status_code == 200, parts.text
        assert parts.json()["total"] == 1
        detail = restored_client.get(f"/api/v1/parts/{ids['part_id']}").json()
        assert detail["external_sources"][0]["provider"] == "digikey"


def test_postgresql_backup_and_restore_roundtrip(
    auth_client: TestClient,
    db: Database,
    postgres_uri: str | None,
    tmp_path: Path,
    monkeypatch,
):
    if db.dialect_name != "postgresql":
        pytest.skip("PostgreSQL backup test runs in the --db=postgres matrix")
    assert postgres_uri is not None
    import pgserver

    pg_bin = Path(pgserver.__file__).parent / "pginstall" / "bin"
    monkeypatch.setenv("PATH", f"{pg_bin}{os.pathsep}{os.environ.get('PATH', '')}")
    seed_backup_source(auth_client, db)
    archive = tmp_path / "partstow-backup-pg.tar.gz"
    BackupService(db.settings, db).create(archive)
    assert archive.stat().st_size > 0

    target_name = "partstow_restore_" + uuid4().hex[:12]
    with psycopg.connect(postgres_uri, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{target_name}"')
    target_uri = postgres_uri.replace("/postgres?", f"/{target_name}?")
    try:
        target_settings = Settings(
            _env_file=None,
            **{
                **db.settings.model_dump(),
                "data_dir": tmp_path / "pg-target-data",
                "database_url": target_uri,
            },
        )
        target_db = Database(target_settings)
        summary = BackupService(target_settings, target_db).restore(archive)
        assert summary["database_type"] == "postgresql"
        assert summary["attachments"] == 1
        restored_db = Database(target_settings)
        try:
            with restored_db.session() as session:
                assert session.scalar(select(func.count()).select_from(Part)) == 1
                assert session.scalar(select(func.count()).select_from(Project)) == 1
                assert session.scalar(select(func.count()).select_from(BomVersion)) == 1
                assert session.scalar(select(func.count()).select_from(PurchaseRequest)) == 1
                assert session.scalar(select(func.count()).select_from(PurchaseOrder)) == 1
                item = session.scalar(select(StockItem))
                assert item is not None and item.quantity == 7
                assert session.scalar(select(func.count()).select_from(Attachment)) == 1
                assert session.scalar(select(func.count()).select_from(ApiToken)) == 1
                assert session.scalar(select(func.count()).select_from(ExternalDataRecord)) == 1
        finally:
            restored_db.dispose()
    finally:
        with psycopg.connect(postgres_uri, autocommit=True) as admin:
            admin.execute(
                """
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = %s AND pid <> pg_backend_pid()
                """,
                (target_name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{target_name}"')
