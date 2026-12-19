from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SECRET = "migration-secret-" + "x" * 32


def run_alembic(database_url: str, data_dir: Path, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update(
        {
            "PARTSTOW_SECRET_KEY": SECRET,
            "PARTSTOW_DATA_DIR": str(data_dir),
            "PARTSTOW_DATABASE_URL": database_url,
        }
    )
    for key in (
        "PARTSTOW_OIDC_ENABLED",
        "PARTSTOW_OIDC_ISSUER_URL",
        "PARTSTOW_OIDC_CLIENT_ID",
        "PARTSTOW_OIDC_CLIENT_SECRET",
    ):
        env.pop(key, None)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def verify_migrated_database(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {
            "roles",
            "users",
            "parts",
            "stock_items",
            "idempotency_keys",
            "projects",
            "boms",
            "bom_versions",
            "bom_items",
            "alternative_parts",
            "purchase_requests",
            "purchase_orders",
            "purchase_items",
            "purchase_allocations",
            "receipts",
            "receipt_items",
            "api_tokens",
            "external_data_records",
            "ai_jobs",
            "ai_extraction_candidates",
            "webhook_subscriptions",
            "webhook_events",
            "webhook_deliveries",
        } <= tables
        with engine.connect() as connection:
            roles = {row[0] for row in connection.execute(text("SELECT name FROM roles")).all()}
            assert roles == {"Admin", "Editor", "Operator", "Viewer"}
            sequences = connection.execute(
                text("SELECT name, next_value FROM code_sequences")
            ).all()
            assert sequences == [("part", 1)]
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            assert version == "9e4c2a7b1f63"
    finally:
        engine.dispose()


def test_sqlite_migrations_upgrade_and_downgrade(tmp_path: Path):
    data_dir = tmp_path / "data"
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    upgrade = run_alembic(database_url, data_dir, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    verify_migrated_database(database_url)
    downgrade = run_alembic(database_url, data_dir, "downgrade", "base")
    assert downgrade.returncode == 0, downgrade.stderr
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert "parts" not in tables
    finally:
        engine.dispose()
    reupgrade = run_alembic(database_url, data_dir, "upgrade", "head")
    assert reupgrade.returncode == 0, reupgrade.stderr
    verify_migrated_database(database_url)


def test_postgresql_migrations_upgrade(
    database_backend: str, postgres_uri: str | None, tmp_path: Path
):
    if database_backend != "postgres":
        pytest.skip("PostgreSQL migration test runs in the --db=postgres matrix")
    assert postgres_uri is not None
    database_name = "partstow_migration_" + uuid4().hex[:12]
    with psycopg.connect(postgres_uri, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{database_name}"')
    target_uri = postgres_uri.replace("/postgres?", f"/{database_name}?")
    data_dir = tmp_path / "pg-data"
    try:
        upgrade = run_alembic(target_uri, data_dir, "upgrade", "head")
        assert upgrade.returncode == 0, upgrade.stderr
        verify_migrated_database(target_uri)
    finally:
        with psycopg.connect(postgres_uri, autocommit=True) as admin:
            admin.execute(
                """
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = %s AND pid <> pg_backend_pid()
                """,
                (database_name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{database_name}"')
