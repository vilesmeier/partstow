from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import create_engine, inspect

from tests.test_migrations import run_alembic

V01_HEAD = "372e7769954c"
WORKFLOW_TABLES = {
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
}


V01_SEED_SQL = """
            INSERT INTO users (id, username, display_name, status)
            VALUES (
                '11111111-1111-1111-1111-111111111111', 'legacyadmin',
                'Legacy Admin', 'active'
            );
            INSERT INTO user_roles (user_id, role_id)
            VALUES ('11111111-1111-1111-1111-111111111111', '00000000-0000-0000-0000-000000000001');
            INSERT INTO categories (id, code, name, status, sort_order)
            VALUES ('22222222-2222-2222-2222-222222222222', 'LEG', 'Legacy Category', 'active', 0);
            INSERT INTO parts (
                id, internal_code, name, category_id, base_unit, quantity_scale,
                min_stock, status, revision
            )
            VALUES (
                '33333333-3333-3333-3333-333333333333', 'LEG-1', 'Legacy Part',
                '22222222-2222-2222-2222-222222222222', 'pcs', 0, 5, 'active', 1
            );
            INSERT INTO locations (id, code, name, status, availability, sort_order)
            VALUES (
                '44444444-4444-4444-4444-444444444444', 'LEG-LOC',
                'Legacy Location', 'active', 'normal', 0
            );
            INSERT INTO stock_lots (id, part_id, lot_code, received_at, status)
            VALUES (
                '55555555-5555-5555-5555-555555555555',
                '33333333-3333-3333-3333-333333333333', 'LEG-LOT', CURRENT_TIMESTAMP, 'active'
            );
            INSERT INTO stock_items (id, lot_id, location_id, quantity, revision)
            VALUES (
                '66666666-6666-6666-6666-666666666666',
                '55555555-5555-5555-5555-555555555555',
                '44444444-4444-4444-4444-444444444444', 10, 1
            );
            INSERT INTO stock_movements (
                id, stock_item_id, type, delta_qty, before_qty, after_qty, group_id,
                actor_id, occurred_at
            )
            VALUES (
                '77777777-7777-7777-7777-777777777777',
                '66666666-6666-6666-6666-666666666666', 'receive', 10, 0, 10,
                '88888888-8888-8888-8888-888888888888',
                '11111111-1111-1111-1111-111111111111', CURRENT_TIMESTAMP
            );
            INSERT INTO attachments (
                id, kind, title, storage_key, filename, mime, size_bytes, sha256, state, created_by
            )
            VALUES (
                '99999999-9999-9999-9999-999999999999', 'file', 'Legacy attachment',
                'aa/legacy-key', 'legacy.pdf', 'application/pdf', 14,
                'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'available',
                '11111111-1111-1111-1111-111111111111'
            );
            INSERT INTO part_attachments (id, part_id, attachment_id)
            VALUES (
                'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
                '33333333-3333-3333-3333-333333333333',
                '99999999-9999-9999-9999-999999999999'
            );
            INSERT INTO import_jobs (
                id, type, status, source_hash, original_filename, file_path,
                policy_json, actor_id
            )
            VALUES (
                'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'parts', 'previewed',
                'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
                'legacy-parts.csv', 'imports/temporary/legacy-parts.csv', '{}',
                '11111111-1111-1111-1111-111111111111'
            );
            """


def seed_v01_data(database_path: Path) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.executescript(V01_SEED_SQL)
        connection.commit()


def seed_v01_data_postgres(target_uri: str) -> None:
    with psycopg.connect(target_uri) as connection:
        for statement in V01_SEED_SQL.split(";"):
            if statement.strip():
                connection.execute(statement)
        connection.commit()


def test_v01_database_upgrades_to_workflow_schema_preserving_data(tmp_path: Path):
    data_dir = tmp_path / "data"
    database_path = tmp_path / "legacy.db"
    database_url = f"sqlite:///{database_path}"
    initial = run_alembic(database_url, data_dir, "upgrade", V01_HEAD)
    assert initial.returncode == 0, initial.stderr
    seed_v01_data(database_path)

    upgraded = run_alembic(database_url, data_dir, "upgrade", "head")
    assert upgraded.returncode == 0, upgraded.stderr

    engine = create_engine(database_url)
    try:
        assert WORKFLOW_TABLES <= set(inspect(engine).get_table_names())
        columns = {column["name"] for column in inspect(engine).get_columns("stock_movements")}
        assert {"project_id", "bom_version_id", "receipt_item_id"} <= columns
    finally:
        engine.dispose()

    with sqlite3.connect(database_path) as connection:
        assert connection.execute("SELECT id, username, status FROM users").fetchall() == [
            ("11111111-1111-1111-1111-111111111111", "legacyadmin", "active")
        ]
        assert connection.execute(
            "SELECT internal_code, name, base_unit FROM parts"
        ).fetchall() == [("LEG-1", "Legacy Part", "pcs")]
        assert connection.execute("SELECT code FROM categories").fetchall() == [("LEG",)]
        assert connection.execute("SELECT role_id FROM user_roles").fetchall() == [
            ("00000000-0000-0000-0000-000000000001",)
        ]
        assert connection.execute("SELECT lot_code FROM stock_lots").fetchall() == [("LEG-LOT",)]
        assert connection.execute("SELECT quantity FROM stock_items").fetchall() == [(10,)]
        assert connection.execute(
            "SELECT type, delta_qty, project_id, bom_version_id, receipt_item_id "
            "FROM stock_movements"
        ).fetchall() == [("receive", 10, None, None, None)]
        assert connection.execute("SELECT title FROM attachments").fetchall() == [
            ("Legacy attachment",)
        ]
        assert connection.execute("SELECT type FROM import_jobs").fetchall() == [("parts",)]
        # The upgraded import type constraint must accept the new BOM import.
        connection.execute(
            """
            INSERT INTO import_jobs (
                id, type, status, source_hash, original_filename, file_path,
                policy_json, actor_id
            )
            VALUES (
                'dddddddd-dddd-dddd-dddd-dddddddddddd', 'bom', 'previewed',
                'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee',
                'bom.csv', 'imports/temporary/bom.csv', '{}',
                '11111111-1111-1111-1111-111111111111'
            )
            """
        )
        connection.commit()


def test_postgresql_v01_database_upgrades_to_workflow_schema_preserving_data(
    database_backend: str, postgres_uri: str | None, tmp_path: Path
):
    if database_backend != "postgres":
        pytest.skip("PostgreSQL migration test runs in the --db=postgres matrix")
    assert postgres_uri is not None
    database_name = "partstow_workflow_migration_" + uuid4().hex[:12]
    with psycopg.connect(postgres_uri, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{database_name}"')
    target_uri = postgres_uri.replace("/postgres?", f"/{database_name}?")
    data_dir = tmp_path / "pg-data"
    try:
        initial = run_alembic(target_uri, data_dir, "upgrade", V01_HEAD)
        assert initial.returncode == 0, initial.stderr
        seed_v01_data_postgres(target_uri)
        upgraded = run_alembic(target_uri, data_dir, "upgrade", "head")
        assert upgraded.returncode == 0, upgraded.stderr

        engine = create_engine(target_uri)
        try:
            assert WORKFLOW_TABLES <= set(inspect(engine).get_table_names())
            columns = {column["name"] for column in inspect(engine).get_columns("stock_movements")}
            assert {"project_id", "bom_version_id", "receipt_item_id"} <= columns
        finally:
            engine.dispose()
        with psycopg.connect(target_uri) as connection:
            assert connection.execute("SELECT id, username, status FROM users").fetchall() == [
                (
                    "11111111-1111-1111-1111-111111111111",
                    "legacyadmin",
                    "active",
                )
            ]
            assert connection.execute(
                "SELECT internal_code, name, base_unit FROM parts"
            ).fetchall() == [("LEG-1", "Legacy Part", "pcs")]
            assert connection.execute("SELECT code FROM categories").fetchall() == [("LEG",)]
            assert connection.execute("SELECT role_id FROM user_roles").fetchall() == [
                ("00000000-0000-0000-0000-000000000001",)
            ]
            assert connection.execute(
                "SELECT type, delta_qty, project_id, bom_version_id, receipt_item_id "
                "FROM stock_movements"
            ).fetchall() == [("receive", 10, None, None, None)]
            assert connection.execute("SELECT title FROM attachments").fetchall() == [
                ("Legacy attachment",)
            ]
            connection.execute(
                """
                INSERT INTO import_jobs (
                    id, type, status, source_hash, original_filename, file_path,
                    policy_json, actor_id
                )
                VALUES (
                    'dddddddd-dddd-dddd-dddd-dddddddddddd', 'bom', 'previewed',
                    'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee',
                    'bom.csv', 'imports/temporary/bom.csv', '{}',
                    '11111111-1111-1111-1111-111111111111'
                )
                """
            )
            connection.commit()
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
