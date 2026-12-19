"""QA-03 full backup/restore drill in isolated data directories.

Uses the real `partstow backup create` / `partstow backup restore` commands,
seeds realistic v1.0.0 data through the HTTP API, restores into a brand-new
data directory, verifies authentication, business data, attachments, tokens,
settings and writes a JSON report of the measured result.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app import __version__  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.context import ServiceContext  # noqa: E402
from app.core.db import Database  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import (  # noqa: E402
    ExternalDataRecord,
    User,
    UserIdentity,
)
from app.modules.auth.schemas import UserCreate  # noqa: E402
from app.modules.auth.service import AuthService  # noqa: E402

SECRET_KEY = "backup-drill-secret-" + "y" * 32
ADMIN_USERNAME = "drilladmin"
ADMIN_PASSWORD = "Drill-admin-password-123"
EDITOR_USERNAME = "drilleditor"
EDITOR_PASSWORD = "Drill-editor-password-123"
TABLES = [
    "users",
    "user_roles",
    "user_identities",
    "categories",
    "parameter_definitions",
    "parameter_values",
    "manufacturers",
    "suppliers",
    "supplier_parts",
    "parts",
    "locations",
    "stock_lots",
    "stock_items",
    "stock_movements",
    "projects",
    "boms",
    "bom_versions",
    "bom_items",
    "purchase_requests",
    "purchase_orders",
    "purchase_items",
    "receipts",
    "receipt_items",
    "attachments",
    "part_attachments",
    "app_settings",
    "api_tokens",
    "external_data_records",
    "ai_jobs",
    "ai_extraction_candidates",
    "webhook_subscriptions",
    "webhook_events",
    "webhook_deliveries",
    "import_jobs",
    "audit_logs",
]


def make_settings(data_dir: Path, database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        secret_key=SECRET_KEY,
        data_dir=data_dir,
        database_url=database_url,
        base_url="http://testserver",
        log_level="WARNING",
        frontend_dist=None,
        upload_max_size=2 * 1024 * 1024,
        import_max_rows=2000,
    )


def cli_env(settings: Settings) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PARTSTOW_SECRET_KEY": SECRET_KEY,
            "PARTSTOW_DATA_DIR": str(settings.data_dir),
            "PARTSTOW_DATABASE_URL": settings.database_url,
            "PARTSTOW_BASE_URL": settings.base_url,
            "PARTSTOW_LOG_LEVEL": "WARNING",
        }
    )
    for key in (
        "PARTSTOW_OIDC_ENABLED",
        "PARTSTOW_OIDC_ISSUER_URL",
        "PARTSTOW_OIDC_CLIENT_ID",
        "PARTSTOW_OIDC_CLIENT_SECRET",
    ):
        env.pop(key, None)
    return env


def run_cli(settings: Settings, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "app.cli", *args],
        cwd=BACKEND_ROOT,
        env=cli_env(settings),
        capture_output=True,
        text=True,
        check=False,
    )


def run_alembic(settings: Settings, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_ROOT,
        env=cli_env(settings),
        capture_output=True,
        text=True,
        check=False,
    )


def count_tables(settings: Settings) -> dict[str, int]:
    database = Database(settings)
    try:
        counts: dict[str, int] = {}
        with database.engine.connect() as connection:
            for table in TABLES:
                try:
                    counts[table] = int(
                        connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
                    )
                except Exception:
                    counts[table] = -1
        return counts
    finally:
        database.dispose()


def seed_data(settings: Settings) -> dict[str, object]:
    database = Database(settings)
    try:
        admin = AuthService(database, settings).create_local_user(
            ServiceContext(actor_id=None, request_id=None, ip_address=None),
            UserCreate(
                username=ADMIN_USERNAME,
                display_name="Drill Admin",
                password=ADMIN_PASSWORD,
                role="Admin",
            ),
        )
        with database.session() as session:
            session.add(
                UserIdentity(
                    user_id=admin.id,
                    issuer="https://auth.example.test",
                    subject="drill-subject-1",
                )
            )
            session.commit()
    finally:
        database.dispose()

    app = create_app(settings)
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/local/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
        )
        if login.status_code != 200:
            raise RuntimeError(f"seed login failed: {login.text}")
        client.headers["X-CSRF-Token"] = login.json()["csrf_token"]

        editor = client.post(
            "/api/v1/users",
            json={
                "username": EDITOR_USERNAME,
                "display_name": "Drill Editor",
                "password": EDITOR_PASSWORD,
                "role": "Editor",
            },
        )
        if editor.status_code != 201:
            raise RuntimeError(editor.text)
        category = client.post(
            "/api/v1/categories", json={"code": "DRILL", "name": "Drill Category"}
        )
        category_id = category.json()["id"]
        defs: dict[str, str] = {}
        for definition in (
            {
                "key": "resistance",
                "label": "Resistance",
                "data_type": "number",
                "unit_family": "resistance",
                "base_unit": "ohm",
                "scale": 2,
            },
            {"key": "note", "label": "Note", "data_type": "text"},
        ):
            response = client.post(f"/api/v1/categories/{category_id}/parameters", json=definition)
            if response.status_code != 201:
                raise RuntimeError(response.text)
            defs[definition["key"]] = response.json()["id"]
        manufacturer = client.post("/api/v1/manufacturers", json={"name": "Drill Maker"})
        manufacturer_id = manufacturer.json()["id"]
        supplier = client.post("/api/v1/suppliers", json={"name": "Drill Supplier"})
        supplier_id = supplier.json()["id"]
        part = client.post(
            "/api/v1/parts",
            json={
                "internal_code": "DRILL-1",
                "name": "Drill resistor",
                "category_id": category_id,
                "manufacturer_id": manufacturer_id,
                "mpn": "DRILL-MPN-10K",
                "package": "0603",
                "base_unit": "pcs",
                "quantity_scale": 0,
                "min_stock": "2",
                "parameters": [
                    {
                        "definition_id": defs["resistance"],
                        "value": "10",
                        "unit": "kohm",
                    },
                    {"definition_id": defs["note"], "value": "seeded before backup"},
                ],
            },
        )
        if part.status_code != 201:
            raise RuntimeError(part.text)
        part_id = part.json()["id"]
        channel = client.post(
            f"/api/v1/parts/{part_id}/supplier-parts",
            json={
                "supplier_id": supplier_id,
                "sku": "DRILL-SKU-1",
                "url": "https://example.test/product",
            },
        )
        if channel.status_code != 201:
            raise RuntimeError(channel.text)
        location = client.post(
            "/api/v1/locations",
            json={"code": "DRILL-A", "name": "Drill Shelf", "availability": "normal"},
        )
        location_id = location.json()["id"]
        receive = client.post(
            "/api/v1/inventory/receive",
            json={
                "part_id": part_id,
                "location_id": location_id,
                "lot_code": "DRILL-LOT-1",
                "quantity": "7",
            },
        )
        if receive.status_code != 200:
            raise RuntimeError(receive.text)
        project = client.post(
            "/api/v1/projects",
            json={"code": "DRILL-P", "name": "Drill Project", "description": "restore check"},
        )
        project_id = project.json()["id"]
        bom = client.post(
            f"/api/v1/projects/{project_id}/boms",
            json={"code": "MAIN", "name": "Drill BOM"},
        )
        bom_id = bom.json()["id"]
        bom_patch = client.patch(
            f"/api/v1/boms/{bom_id}",
            json={
                "bom_type": "pcb",
                "description": "Drill v1.2 BOM",
                "design_revision": "REV-A",
                "pcb_revision": "PCB-01",
            },
        )
        if bom_patch.status_code != 200:
            raise RuntimeError(bom_patch.text)
        version = client.post(
            f"/api/v1/boms/{bom_id}/versions",
            json={
                "version": "A",
                "note": "drill v1.2 baseline",
                "design_revision": "REV-A",
                "doc_url": "https://example.com/drill-version",
            },
        )
        version_id = version.json()["id"]
        item = client.post(
            f"/api/v1/bom-versions/{version_id}/items",
            json={
                "part_id": part_id,
                "designators": "R1,R2",
                "quantity": "2",
                "unit": "pcs",
                "raw_description": "Drill resistor",
                "raw_supplier": "Drill Supplier",
                "raw_supplier_sku": "DRILL-SKU",
                "note": "drill item note",
                "source": "qa-drill",
                "line_no": 7,
            },
        )
        if item.status_code != 201:
            raise RuntimeError(item.text)
        dnp_item = client.post(
            f"/api/v1/bom-versions/{version_id}/items",
            json={
                "part_id": part_id,
                "designators": "R3",
                "quantity": "1",
                "unit": "pcs",
                "dnp": True,
            },
        )
        if dnp_item.status_code != 201:
            raise RuntimeError(dnp_item.text)
        release = client.post(f"/api/v1/bom-versions/{version_id}/release")
        if release.status_code != 200:
            raise RuntimeError(release.text)
        request = client.post(
            "/api/v1/purchase-requests",
            json={"part_id": part_id, "quantity": "3"},
        )
        request_id = request.json()["id"]
        confirmed_request = client.post(f"/api/v1/purchase-requests/{request_id}/confirm")
        if confirmed_request.status_code != 200:
            raise RuntimeError(confirmed_request.text)
        order = client.post(
            "/api/v1/purchase-orders",
            json={
                "supplier_id": supplier_id,
                "order_no": "DRILL-PO-1",
                "items": [{"part_id": part_id, "quantity": "5"}],
            },
        )
        order_id = order.json()["id"]
        confirm_order = client.post(f"/api/v1/purchase-orders/{order_id}/confirm", json={})
        if confirm_order.status_code != 200:
            raise RuntimeError(confirm_order.text)
        order_detail = client.get(f"/api/v1/purchase-orders/{order_id}").json()
        receipt = client.post(
            f"/api/v1/purchase-orders/{order_id}/receipts",
            json={
                "items": [
                    {
                        "purchase_item_id": order_detail["items"][0]["id"],
                        "disposition": "qualified",
                        "quantity": "4",
                        "location_id": location_id,
                        "lot_code": "DRILL-RECEIPT-LOT",
                    }
                ],
                "notes": "seed receipt",
            },
        )
        if receipt.status_code != 200:
            raise RuntimeError(receipt.text)
        attachment_content = b"drill attachment content - restore verification"
        upload = client.post(
            f"/api/v1/parts/{part_id}/attachments",
            data={"title": "Drill attachment"},
            files={"file": ("drill.txt", attachment_content, "text/plain")},
        )
        if upload.status_code != 201:
            raise RuntimeError(upload.text)
        attachment_id = upload.json()["id"]
        token = client.post(
            "/api/v1/api-tokens",
            json={"name": "drill-token", "scopes": ["materials:read", "inventory:read"]},
        )
        if token.status_code != 200:
            raise RuntimeError(token.text)
        raw_token = token.json()["token"]
        settings_update = client.patch(
            "/api/v1/settings",
            json={
                "timezone": "Asia/Shanghai",
                "oidc_group_role_mappings": {"drill-admins": "Admin"},
            },
        )
        if settings_update.status_code != 200:
            raise RuntimeError(settings_update.text)

    database = Database(settings)
    try:
        with database.session() as session:
            admin_id = session.scalar(select(User.id).where(User.username == ADMIN_USERNAME))
            session.add(
                ExternalDataRecord(
                    part_id=part_id,
                    provider="digikey",
                    external_id="DRILL-EXT-1",
                    source_url="https://example.test/external",
                    queried_at=datetime.now(UTC),
                    applied_at=datetime.now(UTC),
                    applied_by=admin_id,
                    action="update",
                    applied_fields_json=["mpn", "parameters:resistance"],
                )
            )
            session.commit()
    finally:
        database.dispose()
    return {
        "part_id": part_id,
        "attachment_id": attachment_id,
        "attachment_content": attachment_content,
        "attachment_filename": "drill.txt",
        "raw_token": raw_token,
        "project_id": project_id,
        "bom_id": bom_id,
        "version_id": version_id,
        "order_id": order_id,
        "request_id": request_id,
        "location_id": location_id,
        "category_id": category_id,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--keep-data", action="store_true")
    parser.add_argument(
        "--backend",
        choices=["sqlite", "postgres"],
        default="sqlite",
        help="Database backend for the isolated restore drill",
    )
    args = parser.parse_args()

    workdir = Path(tempfile.mkdtemp(prefix="partstow-restore-drill-"))
    source_data = workdir / "source-data"
    target_data = workdir / "target-data"
    archive = workdir / "partstow-drill-backup.tar.gz"
    pg_server = None
    if args.backend == "postgres":
        import pgserver

        pg_server = pgserver.get_server(str(workdir / "pgdata"))
        pg_bin = Path(pgserver.__file__).parent / "pginstall" / "bin"
        os.environ["PATH"] = f"{pg_bin}{os.pathsep}{os.environ.get('PATH', '')}"
        admin_uri = pg_server.get_uri()
        source_name = "partstow_drill_source_" + uuid4().hex[:10]
        target_name = "partstow_drill_target_" + uuid4().hex[:10]
        with psycopg.connect(admin_uri, autocommit=True) as admin:
            admin.execute(f'CREATE DATABASE "{source_name}"')
            admin.execute(f'CREATE DATABASE "{target_name}"')
        source_url = admin_uri.replace("/postgres?", f"/{source_name}?")
        target_url = admin_uri.replace("/postgres?", f"/{target_name}?")
    else:
        source_url = f"sqlite:///{workdir / 'source' / 'partstow.db'}"
        target_url = f"sqlite:///{workdir / 'target' / 'partstow.db'}"
    source_settings = make_settings(source_data, source_url)
    target_settings = make_settings(target_data, target_url)

    upgrade = run_alembic(source_settings, "upgrade", "head")
    if upgrade.returncode != 0:
        raise RuntimeError(f"alembic upgrade failed: {upgrade.stderr}")
    seeded = seed_data(source_settings)
    source_counts = count_tables(source_settings)

    started = time.perf_counter()
    backup = run_cli(source_settings, "backup", "create", "--output", str(archive))
    backup_seconds = round(time.perf_counter() - started, 2)
    if backup.returncode != 0:
        raise RuntimeError(f"backup create failed: {backup.stderr}")
    archive_size = archive.stat().st_size
    with tarfile.open(archive, "r:gz") as tar:
        manifest = json.loads(tar.extractfile("manifest.json").read().decode("utf-8"))  # type: ignore[union-attr]
    created_at = manifest["created_at"]

    started_restore = time.perf_counter()
    restore = run_cli(target_settings, "backup", "restore", str(archive))
    restore_seconds = round(time.perf_counter() - started_restore, 2)
    if restore.returncode != 0:
        raise RuntimeError(f"backup restore failed: {restore.stderr}")

    target_counts = count_tables(target_settings)
    checks: dict[str, bool] = {}
    checks["row_counts_match"] = source_counts == target_counts
    checks["schema_revision_recorded"] = manifest.get("schema_revision") == "9e4c2a7b1f63"
    checks["app_version_recorded"] = manifest.get("app_version") == __version__

    app = create_app(target_settings)
    started_verify = time.perf_counter()
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/local/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
        )
        checks["admin_login"] = login.status_code == 200
        if login.status_code == 200:
            client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        meta = client.get("/api/v1/meta")
        checks["version_ok"] = meta.status_code == 200 and meta.json()["version"] == __version__
        part = client.get(f"/api/v1/parts/{seeded['part_id']}")
        checks["part_data"] = (
            part.status_code == 200
            and part.json()["mpn"] == "DRILL-MPN-10K"
            and part.json()["available_stock"] == "11"
        )
        checks["provenance_restored"] = (
            part.status_code == 200
            and len(part.json()["external_sources"]) == 1
            and part.json()["external_sources"][0]["provider"] == "digikey"
        )
        parameters = (
            {item["key"]: item for item in part.json()["parameters"]}
            if part.status_code == 200
            else {}
        )
        checks["dynamic_parameters_restored"] = (
            parameters.get("resistance", {}).get("value") == "10000.00"
            and parameters.get("note", {}).get("value") == "seeded before backup"
        )
        movements = client.get(
            "/api/v1/movements", params={"part_id": seeded["part_id"], "page_size": 100}
        )
        checks["movement_history"] = movements.status_code == 200 and movements.json()["total"] >= 2
        project = client.get(f"/api/v1/projects/{seeded['project_id']}")
        checks["project_restored"] = project.status_code == 200
        bom_detail = client.get(
            f"/api/v1/boms/{seeded['bom_id']}",
            params={"version": seeded["version_id"]},
        )
        checks["bom_release_restored"] = bom_detail.status_code == 200 and any(
            version["id"] == seeded["version_id"] and version["state"] == "released"
            for version in bom_detail.json().get("versions", [])
        )
        bom_version = client.get(f"/api/v1/bom-versions/{seeded['version_id']}")
        bom_meta = client.get(f"/api/v1/boms/{seeded['bom_id']}")
        bom_version_body = bom_version.json()
        checks["bom_engineering_fields_restored"] = (
            bom_version.status_code == 200
            and bom_meta.status_code == 200
            and bom_meta.json().get("bom_type") == "pcb"
            and bom_meta.json().get("description") == "Drill v1.2 BOM"
            and bom_meta.json().get("design_revision") == "REV-A"
            and bom_version_body.get("note") == "drill v1.2 baseline"
            and bom_version_body.get("design_revision") == "REV-A"
            and bom_version_body.get("doc_url") == "https://example.com/drill-version"
            and any(
                item.get("designators") == "R1,R2"
                and item.get("raw_description") == "Drill resistor"
                and item.get("raw_supplier") == "Drill Supplier"
                and item.get("raw_supplier_sku") == "DRILL-SKU"
                and item.get("note") == "drill item note"
                and item.get("source") == "qa-drill"
                and item.get("line_no") == 7
                and item.get("origin_item_id") == item.get("id")
                for item in bom_version_body.get("items", [])
            )
            and any(
                item.get("designators") == "R3"
                and item.get("dnp") is True
                and item.get("designator_list") == ["R3"]
                for item in bom_version_body.get("items", [])
            )
        )
        order = client.get(f"/api/v1/purchase-orders/{seeded['order_id']}")
        checks["purchase_order_restored"] = (
            order.status_code == 200
            and order.json()["state"] == "partially_received"
            and len(order.json()["receipts"]) == 1
        )
        attachments = client.get(f"/api/v1/parts/{seeded['part_id']}/attachments")
        checks["attachment_metadata"] = (
            attachments.status_code == 200 and len(attachments.json()) == 1
        )
        download = client.get(f"/api/v1/attachments/{seeded['attachment_id']}/download")
        checks["attachment_bytes"] = (
            download.status_code == 200 and download.content == seeded["attachment_content"]
        )
        settings = client.get("/api/v1/settings")
        checks["settings_restored"] = (
            settings.status_code == 200
            and settings.json()["settings"]["timezone"] == "Asia/Shanghai"
            and settings.json()["settings"]["oidc_group_role_mappings"] == {"drill-admins": "Admin"}
        )
        users = client.get("/api/v1/users", params={"page_size": 100})
        usernames = (
            {user["username"] for user in users.json()["items"]}
            if users.status_code == 200
            else set()
        )
        checks["users_roles_restored"] = {ADMIN_USERNAME, EDITOR_USERNAME} <= usernames
        bearer = httpx_get_token(client, seeded["raw_token"], seeded["part_id"])
        checks["api_token_restored"] = bearer
        # Continue normal business after restore.
        new_part = client.post(
            "/api/v1/parts",
            json={
                "internal_code": "DRILL-2",
                "name": "Post-restore part",
                "category_id": seeded["category_id"],
                "base_unit": "pcs",
                "quantity_scale": 0,
            },
        )
        checks["continue_business"] = new_part.status_code == 201
    verify_seconds = round(time.perf_counter() - started_verify, 2)

    database = Database(target_settings)
    try:
        with database.session() as session:
            checks["oidc_identity_restored"] = (
                session.scalar(
                    select(UserIdentity).where(
                        UserIdentity.issuer == "https://auth.example.test",
                        UserIdentity.subject == "drill-subject-1",
                    )
                )
                is not None
            )
    finally:
        database.dispose()

    report = {
        "version": __version__,
        "generated_at": datetime.now(UTC).isoformat(),
        "database_type": args.backend,
        "backup": {
            "method": (
                "partstow backup create (pg_dump custom format + attachments, tar.gz)"
                if args.backend == "postgres"
                else "partstow backup create (SQLite online backup API + attachments, tar.gz)"
            ),
            "format": manifest.get("format"),
            "app_version": manifest.get("app_version"),
            "schema_revision": manifest.get("schema_revision"),
            "created_at": created_at,
            "archive_size_bytes": archive_size,
            "create_seconds": backup_seconds,
        },
        "restore": {
            "method": (
                "partstow backup restore (pg_restore) into a new empty database and data directory"
                if args.backend == "postgres"
                else "partstow backup restore into an empty data directory"
            ),
            "restore_seconds": restore_seconds,
            "verification_seconds": verify_seconds,
            "observed_rto_seconds": round(restore_seconds + verify_seconds, 2),
            "rpo_design_target": "<= 24 hours (backup schedule dependent)",
            "rto_design_target": "<= 2 hours (data-size dependent)",
            "source_counts": source_counts,
            "target_counts": target_counts,
        },
        "checks": checks,
        "passed": all(checks.values()),
    }
    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    if pg_server is not None:
        pg_server.cleanup()
    if not args.keep_data:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0 if report["passed"] else 1


def httpx_get_token(client: TestClient, token: str, part_id: str) -> bool:
    headers = {"Authorization": f"Bearer {token}"}
    # Authorization takes precedence over the session cookie.
    response = client.get("/api/v1/parts", headers=headers)
    detail = client.get(f"/api/v1/parts/{part_id}", headers=headers)
    return response.status_code == 200 and detail.status_code == 200


if __name__ == "__main__":
    raise SystemExit(main())
