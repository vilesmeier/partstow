from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import create_engine, inspect, text

from tests.test_migrations import run_alembic

V02_HEAD = "f93d81d608cb"
V1_HEAD = "b1e4f7a9c2d3"
V11_HEAD = "d5f8a2c9e1b7"
V12_HEAD = "9e4c2a7b1f63"
NEW_TABLES = {"api_tokens", "external_data_records"}
V11_TABLES = {
    "ai_jobs",
    "ai_extraction_candidates",
    "webhook_subscriptions",
    "webhook_events",
    "webhook_deliveries",
}

V02_SEED_SQL = """
INSERT INTO users (id, username, display_name, status)
VALUES ('11111111-1111-1111-1111-111111111111', 'legacyadmin', 'Legacy Admin', 'active');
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
VALUES ('44444444-4444-4444-4444-444444444444', 'LEG-LOC', 'Legacy Location',
        'active', 'normal', 0);
INSERT INTO stock_lots (id, part_id, lot_code, received_at, status)
VALUES ('55555555-5555-5555-5555-555555555555',
        '33333333-3333-3333-3333-333333333333', 'LEG-LOT', CURRENT_TIMESTAMP, 'active');
INSERT INTO stock_items (id, lot_id, location_id, quantity, revision)
VALUES ('66666666-6666-6666-6666-666666666666',
        '55555555-5555-5555-5555-555555555555',
        '44444444-4444-4444-4444-444444444444', 10, 1);
INSERT INTO stock_movements (
    id, stock_item_id, type, delta_qty, before_qty, after_qty, group_id,
    actor_id, occurred_at
)
VALUES ('77777777-7777-7777-7777-777777777777',
        '66666666-6666-6666-6666-666666666666', 'receive', 10, 0, 10,
        '88888888-8888-8888-8888-888888888888',
        '11111111-1111-1111-1111-111111111111', CURRENT_TIMESTAMP);
INSERT INTO attachments (
    id, kind, title, storage_key, filename, mime, size_bytes, sha256, state, created_by
)
VALUES ('99999999-9999-9999-9999-999999999999', 'file', 'Legacy attachment',
        'aa/legacy-key', 'legacy.pdf', 'application/pdf', 14,
        'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
        'available', '11111111-1111-1111-1111-111111111111');
INSERT INTO part_attachments (id, part_id, attachment_id)
VALUES ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
        '33333333-3333-3333-3333-333333333333',
        '99999999-9999-9999-9999-999999999999');
INSERT INTO projects (id, code, name, status, owner_id)
VALUES ('12121212-1212-1212-1212-121212121212', 'LEG-P', 'Legacy Project', 'active',
        '11111111-1111-1111-1111-111111111111');
INSERT INTO boms (id, project_id, code, name)
VALUES ('13131313-1313-1313-1313-131313131313', '12121212-1212-1212-1212-121212121212',
        'MAIN', 'Legacy BOM');
INSERT INTO bom_versions (id, bom_id, version, state, created_by)
VALUES ('14141414-1414-1414-1414-141414141414', '13131313-1313-1313-1313-131313131313',
        'A', 'released', '11111111-1111-1111-1111-111111111111');
INSERT INTO bom_items (
    id, bom_version_id, part_id, designators, quantity, quantity_scale, unit, sort_order
)
VALUES ('15151515-1515-1515-1515-151515151515', '14141414-1414-1414-1414-141414141414',
        '33333333-3333-3333-3333-333333333333', 'R1', 8, 0, 'pcs', 0);
INSERT INTO suppliers (id, name, normalized_name, status)
VALUES ('16161616-1616-1616-1616-161616161616', 'Legacy Supplier', 'legacy supplier', 'active');
INSERT INTO purchase_requests (
    id, part_id, source_type, source_demand_qty, requested_qty, state
)
VALUES ('17171717-1717-1717-1717-171717171717', '33333333-3333-3333-3333-333333333333',
        'manual', 5, 5, 'confirmed');
INSERT INTO purchase_orders (id, supplier_id, order_no, state)
VALUES ('18181818-1818-1818-1818-181818181818', '16161616-1616-1616-1616-161616161616',
        'LEG-ORDER', 'partially_received');
INSERT INTO purchase_items (
    id, purchase_order_id, part_id, qty_ordered, qty_cancelled, qty_received, sort_order
)
VALUES ('19191919-1919-1919-1919-191919191919', '18181818-1818-1818-1818-181818181818',
        '33333333-3333-3333-3333-333333333333', 10, 0, 4, 0);
INSERT INTO receipts (id, purchase_order_id, state, confirmed_by, confirmed_at)
VALUES ('20202020-2020-2020-2020-202020202020', '18181818-1818-1818-1818-181818181818',
        'confirmed', '11111111-1111-1111-1111-111111111111', CURRENT_TIMESTAMP);
INSERT INTO receipt_items (
    id, receipt_id, purchase_item_id, disposition, quantity, lot_id, location_id
)
VALUES ('21212121-2121-2121-2121-212121212121', '20202020-2020-2020-2020-202020202020',
        '19191919-1919-1919-1919-191919191919', 'qualified', 4,
        '55555555-5555-5555-5555-555555555555',
        '44444444-4444-4444-4444-444444444444');
INSERT INTO app_settings (key, value_json, updated_at)
VALUES ('timezone', '"Asia/Shanghai"', CURRENT_TIMESTAMP);
"""


def seed_v02_sqlite(database_path: Path) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.executescript(V02_SEED_SQL)
        connection.commit()


def seed_v02_postgres(target_uri: str) -> None:
    with psycopg.connect(target_uri) as connection:
        for statement in V02_SEED_SQL.split(";"):
            if statement.strip():
                connection.execute(statement)
        connection.commit()


def verify_v1_upgrade(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert NEW_TABLES <= tables
        indexes = {index["name"] for index in inspect(engine).get_indexes("parts")}
        assert "ix_parts_status" in indexes
        movement_indexes = {
            index["name"] for index in inspect(engine).get_indexes("stock_movements")
        }
        assert "ix_stock_movements_occurred_at" in movement_indexes
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == V1_HEAD
            )
            assert connection.execute(text("SELECT internal_code, name FROM parts")).all() == [
                ("LEG-1", "Legacy Part")
            ]
            assert connection.execute(text("SELECT quantity FROM stock_items")).all() == [(10,)]
            assert (
                connection.execute(text("SELECT lot_code FROM stock_lots")).scalar_one()
                == "LEG-LOT"
            )
            assert connection.execute(
                text("SELECT state, version FROM bom_versions JOIN boms ON boms.id = bom_id")
            ).all() == [("released", "A")]
            assert connection.execute(text("SELECT quantity FROM bom_items")).scalar_one() == 8
            assert (
                connection.execute(text("SELECT count(*) FROM purchase_requests")).scalar_one() == 1
            )
            assert (
                connection.execute(text("SELECT state FROM purchase_orders")).scalar_one()
                == "partially_received"
            )
            assert connection.execute(
                text("SELECT quantity, disposition FROM receipt_items")
            ).all() == [(4, "qualified")]
            assert connection.execute(
                text("SELECT value_json FROM app_settings WHERE key = 'timezone'")
            ).scalar_one() in ('"Asia/Shanghai"', "'Asia/Shanghai'", "Asia/Shanghai")
            assert connection.execute(text("SELECT title FROM attachments")).all() == [
                ("Legacy attachment",)
            ]
            # New tables accept data after the upgrade.
            connection.execute(
                text(
                    "INSERT INTO api_tokens (id, user_id, name, token_hash, token_prefix, "
                    "scopes_json, created_at, updated_at) VALUES "
                    "('31313131-3131-3131-3131-313131313131', "
                    "'11111111-1111-1111-1111-111111111111', 'migration token', "
                    "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', "
                    "'pst_migratio', '[\"materials:read\"]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO external_data_records (id, part_id, provider, external_id, "
                    "queried_at, applied_at, action, applied_fields_json, created_at, updated_at) "
                    "VALUES ('32323232-3232-3232-3232-323232323232', "
                    "'33333333-3333-3333-3333-333333333333', 'digikey', '311-10.0KHRCT-ND', "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'update', '[\"mpn\"]', "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
            )
            connection.commit()
    finally:
        engine.dispose()


def test_v02_database_upgrades_to_v1_preserving_workflow_data(tmp_path: Path):
    data_dir = tmp_path / "data"
    database_path = tmp_path / "v02.db"
    database_url = f"sqlite:///{database_path}"
    initial = run_alembic(database_url, data_dir, "upgrade", V02_HEAD)
    assert initial.returncode == 0, initial.stderr
    seed_v02_sqlite(database_path)

    upgraded = run_alembic(database_url, data_dir, "upgrade", V1_HEAD)
    assert upgraded.returncode == 0, upgraded.stderr
    verify_v1_upgrade(database_url)

    downgraded = run_alembic(database_url, data_dir, "downgrade", V02_HEAD)
    assert downgraded.returncode == 0, downgraded.stderr
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert not (NEW_TABLES & tables)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM parts")).scalar_one() == 1
    finally:
        engine.dispose()


def test_postgresql_v02_database_upgrades_to_v1_preserving_workflow_data(
    database_backend: str, postgres_uri: str | None, tmp_path: Path
):
    if database_backend != "postgres":
        pytest.skip("PostgreSQL migration test runs in the --db=postgres matrix")
    assert postgres_uri is not None
    database_name = "partstow_v1_migration_" + uuid4().hex[:12]
    with psycopg.connect(postgres_uri, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{database_name}"')
    target_uri = postgres_uri.replace("/postgres?", f"/{database_name}?")
    data_dir = tmp_path / "pg-data"
    try:
        initial = run_alembic(target_uri, data_dir, "upgrade", V02_HEAD)
        assert initial.returncode == 0, initial.stderr
        seed_v02_postgres(target_uri)
        upgraded = run_alembic(target_uri, data_dir, "upgrade", V1_HEAD)
        assert upgraded.returncode == 0, upgraded.stderr
        verify_v1_upgrade(target_uri)
    finally:
        with psycopg.connect(postgres_uri, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (database_name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{database_name}"')


def verify_v11_upgrade(database_url: str, *, data_dir: Path) -> None:
    engine = create_engine(database_url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert NEW_TABLES <= tables
        assert V11_TABLES <= tables
        indexes = {index["name"] for index in inspect(engine).get_indexes("ai_jobs")}
        assert {"ix_ai_jobs_status_created", "ix_ai_jobs_actor_created"} <= indexes
        delivery_indexes = {
            index["name"] for index in inspect(engine).get_indexes("webhook_deliveries")
        }
        assert "ix_webhook_deliveries_status_next" in delivery_indexes
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == V11_HEAD
            )
            assert connection.execute(text("SELECT internal_code, name FROM parts")).all() == [
                ("LEG-1", "Legacy Part")
            ]
            assert connection.execute(text("SELECT quantity FROM stock_items")).all() == [(10,)]
            assert connection.execute(text("SELECT quantity FROM bom_items")).scalar_one() == 8
            assert connection.execute(
                text("SELECT quantity, disposition FROM receipt_items")
            ).all() == [(4, "qualified")]
            assert connection.execute(text("SELECT title FROM attachments")).all() == [
                ("Legacy attachment",)
            ]
            assert connection.execute(text("SELECT count(*) FROM api_tokens")).scalar_one() == 1
            assert (
                connection.execute(text("SELECT count(*) FROM external_data_records")).scalar_one()
                == 1
            )
            assert connection.execute(
                text("SELECT value_json FROM app_settings WHERE key='timezone'")
            ).scalar_one() in ('"Asia/Shanghai"', "'Asia/Shanghai'", "Asia/Shanghai")
            # New v1.1 tables accept data on both database backends.
            connection.execute(
                text(
                    "INSERT INTO ai_jobs (id, kind, status, provider, task, "
                    "created_at, updated_at) "
                    "VALUES ('41414141-4141-4141-4141-414141414141', 'part_candidate', "
                    "'completed', 'openai_compatible', 'part_candidate', CURRENT_TIMESTAMP, "
                    "CURRENT_TIMESTAMP)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO webhook_subscriptions (id, name, url, event_types_json, "
                    "filter_json, secret_encrypted, timeout_seconds, max_attempts, "
                    "retry_backoff_seconds, enabled, created_at, updated_at) VALUES "
                    "('42424242-4242-4242-4242-424242424242', 'migration webhook', "
                    "'https://example.com/hook', '[\"material.created\"]', '{}', 'encrypted', "
                    "10, 5, 30, TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                )
            )
            connection.commit()
    finally:
        engine.dispose()
    assert data_dir.exists()


def test_v1_database_upgrades_to_v1_1_preserving_data(tmp_path: Path):
    data_dir = tmp_path / "data"
    database_path = tmp_path / "v11.db"
    database_url = f"sqlite:///{database_path}"
    initial = run_alembic(database_url, data_dir, "upgrade", V02_HEAD)
    assert initial.returncode == 0, initial.stderr
    seed_v02_sqlite(database_path)
    to_v1 = run_alembic(database_url, data_dir, "upgrade", V1_HEAD)
    assert to_v1.returncode == 0, to_v1.stderr
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO api_tokens (id, user_id, name, token_hash, token_prefix, scopes_json, "
            "created_at, updated_at) VALUES ('31313131-3131-3131-3131-313131313131', "
            "'11111111-1111-1111-1111-111111111111', 'migration token', "
            "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', "
            "'pst_migratio', '[\"materials:read\"]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO external_data_records (id, part_id, provider, external_id, queried_at, "
            "applied_at, action, applied_fields_json, created_at, updated_at) VALUES "
            "('32323232-3232-3232-3232-323232323232', "
            "'33333333-3333-3333-3333-333333333333', 'digikey', '311-10.0KHRCT-ND', "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'update', '[\"mpn\"]', CURRENT_TIMESTAMP, "
            "CURRENT_TIMESTAMP)"
        )
        connection.commit()
    upgraded = run_alembic(database_url, data_dir, "upgrade", V11_HEAD)
    assert upgraded.returncode == 0, upgraded.stderr
    verify_v11_upgrade(database_url, data_dir=data_dir)
    downgraded = run_alembic(database_url, data_dir, "downgrade", V1_HEAD)
    assert downgraded.returncode == 0, downgraded.stderr
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == V1_HEAD
            )
            tables = set(inspect(engine).get_table_names())
            assert not (V11_TABLES & tables)
            assert connection.execute(text("SELECT count(*) FROM parts")).scalar_one() == 1
    finally:
        engine.dispose()


def test_postgresql_v1_database_upgrades_to_v1_1_preserving_data(
    database_backend: str, postgres_uri: str | None, tmp_path: Path
):
    if database_backend != "postgres":
        pytest.skip("PostgreSQL migration test runs in the --db=postgres matrix")
    assert postgres_uri is not None
    database_name = "partstow_v11_migration_" + uuid4().hex[:12]
    with psycopg.connect(postgres_uri, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{database_name}"')
    target_uri = postgres_uri.replace("/postgres?", f"/{database_name}?")
    data_dir = tmp_path / "pg-data"
    try:
        initial = run_alembic(target_uri, data_dir, "upgrade", V02_HEAD)
        assert initial.returncode == 0, initial.stderr
        seed_v02_postgres(target_uri)
        to_v1 = run_alembic(target_uri, data_dir, "upgrade", V1_HEAD)
        assert to_v1.returncode == 0, to_v1.stderr
        with psycopg.connect(target_uri) as connection:
            connection.execute(
                "INSERT INTO api_tokens (id, user_id, name, token_hash, token_prefix, "
                "scopes_json, created_at, updated_at) VALUES "
                "('31313131-3131-3131-3131-313131313131', "
                "'11111111-1111-1111-1111-111111111111', 'migration token', "
                "'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', "
                "'pst_migratio', '[\"materials:read\"]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
            connection.execute(
                "INSERT INTO external_data_records (id, part_id, provider, external_id, "
                "queried_at, applied_at, action, applied_fields_json, created_at, updated_at) "
                "VALUES ('32323232-3232-3232-3232-323232323232', "
                "'33333333-3333-3333-3333-333333333333', 'digikey', '311-10.0KHRCT-ND', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'update', '[\"mpn\"]', CURRENT_TIMESTAMP, "
                "CURRENT_TIMESTAMP)"
            )
            connection.commit()
        upgraded = run_alembic(target_uri, data_dir, "upgrade", V11_HEAD)
        assert upgraded.returncode == 0, upgraded.stderr
        verify_v11_upgrade(target_uri, data_dir=data_dir)
        downgraded = run_alembic(target_uri, data_dir, "downgrade", V1_HEAD)
        assert downgraded.returncode == 0, downgraded.stderr
        with psycopg.connect(target_uri) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
                V1_HEAD,
            )
            assert connection.execute("SELECT count(*) FROM parts").fetchone() == (1,)
    finally:
        with psycopg.connect(postgres_uri, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (database_name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{database_name}"')


V1_EXTRA_SQL = """
INSERT INTO api_tokens (id, user_id, name, token_hash, token_prefix, scopes_json,
                        created_at, updated_at)
VALUES ('31313131-3131-3131-3131-313131313131',
        '11111111-1111-1111-1111-111111111111', 'migration token',
        'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
        'pst_migratio', '["materials:read"]', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
INSERT INTO external_data_records (id, part_id, provider, external_id, queried_at, applied_at,
                                   action, applied_fields_json, created_at, updated_at)
VALUES ('32323232-3232-3232-3232-323232323232',
        '33333333-3333-3333-3333-333333333333', 'digikey', '311-10.0KHRCT-ND',
        CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'update', '["mpn"]',
        CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
"""

V11_EXTRA_SQL = """
INSERT INTO ai_jobs (id, kind, status, provider, task, created_at, updated_at)
VALUES ('41414141-4141-4141-4141-414141414141', 'part_candidate', 'completed',
        'openai_compatible', 'part_candidate', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
INSERT INTO webhook_subscriptions (id, name, url, event_types_json, filter_json,
                                   secret_encrypted, timeout_seconds, max_attempts,
                                   retry_backoff_seconds, enabled, created_at, updated_at)
VALUES ('42424242-4242-4242-4242-424242424242', 'migration webhook',
        'https://example.com/hook', '["material.created"]', '{}', 'encrypted',
        10, 5, 30, TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
"""


def _exec_script_sqlite(database_path: Path, script: str) -> None:
    with sqlite3.connect(database_path) as connection:
        connection.executescript(script)
        connection.commit()


def _exec_script_postgres(target_uri: str, script: str) -> None:
    with psycopg.connect(target_uri) as connection:
        for statement in script.split(";"):
            if statement.strip():
                connection.execute(statement)
        connection.commit()


def verify_v12_upgrade(database_url: str, *, data_dir: Path) -> None:
    engine = create_engine(database_url)
    try:
        bom_item_columns = {column["name"] for column in inspect(engine).get_columns("bom_items")}
        assert {
            "dnp",
            "enabled",
            "note",
            "raw_description",
            "source",
            "line_no",
            "origin_item_id",
            "raw_supplier",
            "raw_supplier_sku",
            "child_bom_version_id",
            "child_snapshot_json",
        } <= bom_item_columns
        bom_version_columns = {
            column["name"] for column in inspect(engine).get_columns("bom_versions")
        }
        assert {
            "note",
            "previous_version_id",
            "design_revision",
            "doc_url",
            "revision",
        } <= bom_version_columns
        bom_columns = {column["name"] for column in inspect(engine).get_columns("boms")}
        assert {
            "description",
            "bom_type",
            "design_revision",
            "pcb_revision",
            "git_url",
            "eda_url",
            "doc_url",
            "maintainer_id",
            "created_by",
            "status",
        } <= bom_columns
        tables = set(inspect(engine).get_table_names())
        assert "import_templates" in tables
        bom_indexes = {index["name"] for index in inspect(engine).get_indexes("bom_items")}
        assert {
            "ix_bom_items_child_bom_version_id",
            "ix_bom_items_origin_item_id",
        } <= bom_indexes
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == V12_HEAD
            )
            assert connection.execute(text("SELECT internal_code FROM parts")).all() == [("LEG-1",)]
            assert connection.execute(text("SELECT quantity FROM stock_items")).all() == [(10,)]
            legacy = connection.execute(
                text(
                    "SELECT dnp, enabled, note, raw_description, source, line_no, "
                    "origin_item_id, raw_supplier, raw_supplier_sku, "
                    "child_bom_version_id, child_snapshot_json FROM bom_items "
                    "WHERE id = '15151515-1515-1515-1515-151515151515'"
                )
            ).one()
            assert bool(legacy[0]) is False
            assert bool(legacy[1]) is True
            assert legacy[2] is None
            assert legacy[3] is None
            assert legacy[4] is None
            assert legacy[5] is None
            assert legacy[6] == "15151515-1515-1515-1515-151515151515"
            assert legacy[7] is None
            assert legacy[8] is None
            assert legacy[9] is None
            assert legacy[10] is None
            legacy_bom = connection.execute(
                text(
                    "SELECT bom_type, status, description FROM boms "
                    "WHERE id = '13131313-1313-1313-1313-131313131313'"
                )
            ).one()
            assert legacy_bom == ("generic", "active", None)
            legacy_version = connection.execute(
                text(
                    "SELECT note, revision, previous_version_id FROM bom_versions "
                    "WHERE id = '14141414-1414-1414-1414-141414141414'"
                )
            ).one()
            assert legacy_version == (None, 1, None)
            assert connection.execute(text("SELECT count(*) FROM api_tokens")).scalar_one() == 1
            assert (
                connection.execute(text("SELECT count(*) FROM external_data_records")).scalar_one()
                == 1
            )
            assert connection.execute(text("SELECT count(*) FROM ai_jobs")).scalar_one() == 1
            assert (
                connection.execute(text("SELECT count(*) FROM webhook_subscriptions")).scalar_one()
                == 1
            )
            assert connection.execute(
                text("SELECT value_json FROM app_settings WHERE key='timezone'")
            ).scalar_one() in ('"Asia/Shanghai"', "'Asia/Shanghai'", "Asia/Shanghai")

            # v1.2 columns accept DNP, notes and sub-BOM references.
            connection.execute(
                text(
                    "UPDATE bom_versions SET note = 'released baseline' "
                    "WHERE id = '14141414-1414-1414-1414-141414141414'"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO bom_versions (id, bom_id, version, state, created_by, "
                    "created_at, updated_at) VALUES "
                    "('51515151-5151-5151-5151-515151515151', "
                    "'13131313-1313-1313-1313-131313131313', 'B', 'released', "
                    "'11111111-1111-1111-1111-111111111111', CURRENT_TIMESTAMP, "
                    "CURRENT_TIMESTAMP)"
                )
            )
            connection.execute(
                text(
                    "UPDATE bom_items SET dnp = TRUE "
                    "WHERE id = '15151515-1515-1515-1515-151515151515'"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO bom_items (id, bom_version_id, part_id, designators, "
                    "quantity, quantity_scale, unit, sort_order, dnp, child_bom_version_id, "
                    "created_at, updated_at) VALUES "
                    "('52525252-5252-5252-5252-525252525252', "
                    "'14141414-1414-1414-1414-141414141414', NULL, 'U9', 1, 0, 'pcs', 1, "
                    "FALSE, '51515151-5151-5151-5151-515151515151', CURRENT_TIMESTAMP, "
                    "CURRENT_TIMESTAMP)"
                )
            )
            connection.commit()
            row = connection.execute(
                text(
                    "SELECT note FROM bom_versions "
                    "WHERE id = '14141414-1414-1414-1414-141414141414'"
                )
            ).scalar_one()
            assert row == "released baseline"
            child = connection.execute(
                text(
                    "SELECT child_bom_version_id FROM bom_items "
                    "WHERE id = '52525252-5252-5252-5252-525252525252'"
                )
            ).scalar_one()
            assert child == "51515151-5151-5151-5151-515151515151"
            legacy_dnp = connection.execute(
                text("SELECT dnp FROM bom_items WHERE id = '15151515-1515-1515-1515-151515151515'")
            ).scalar_one()
            assert bool(legacy_dnp) is True
    finally:
        engine.dispose()
    assert data_dir.exists()


def test_v11_database_upgrades_to_v1_2_preserving_data(tmp_path: Path):
    data_dir = tmp_path / "data"
    database_path = tmp_path / "v12.db"
    database_url = f"sqlite:///{database_path}"
    assert run_alembic(database_url, data_dir, "upgrade", V02_HEAD).returncode == 0
    seed_v02_sqlite(database_path)
    assert run_alembic(database_url, data_dir, "upgrade", V1_HEAD).returncode == 0
    _exec_script_sqlite(database_path, V1_EXTRA_SQL)
    assert run_alembic(database_url, data_dir, "upgrade", V11_HEAD).returncode == 0
    _exec_script_sqlite(database_path, V11_EXTRA_SQL)
    upgraded = run_alembic(database_url, data_dir, "upgrade", V12_HEAD)
    assert upgraded.returncode == 0, upgraded.stderr
    verify_v12_upgrade(database_url, data_dir=data_dir)
    downgraded = run_alembic(database_url, data_dir, "downgrade", V11_HEAD)
    assert downgraded.returncode == 0, downgraded.stderr
    engine = create_engine(database_url)
    try:
        columns = {column["name"] for column in inspect(engine).get_columns("bom_items")}
        assert not (
            {
                "dnp",
                "enabled",
                "note",
                "raw_description",
                "source",
                "line_no",
                "origin_item_id",
                "child_bom_version_id",
                "child_snapshot_json",
            }
            & columns
        )
        version_columns = {column["name"] for column in inspect(engine).get_columns("bom_versions")}
        assert not ({"note", "revision", "previous_version_id"} & version_columns)
        bom_columns = {column["name"] for column in inspect(engine).get_columns("boms")}
        assert not ({"bom_type", "status", "created_by"} & bom_columns)
        assert "import_templates" not in inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == V11_HEAD
            )
            assert connection.execute(text("SELECT count(*) FROM parts")).scalar_one() == 1
            assert connection.execute(text("SELECT count(*) FROM bom_items")).scalar_one() == 2
            assert connection.execute(text("SELECT count(*) FROM api_tokens")).scalar_one() == 1
            assert connection.execute(text("SELECT count(*) FROM ai_jobs")).scalar_one() == 1
    finally:
        engine.dispose()


def test_postgresql_v11_database_upgrades_to_v1_2_preserving_data(
    database_backend: str, postgres_uri: str | None, tmp_path: Path
):
    if database_backend != "postgres":
        pytest.skip("PostgreSQL migration test runs in the --db=postgres matrix")
    assert postgres_uri is not None
    database_name = "partstow_v12_migration_" + uuid4().hex[:12]
    with psycopg.connect(postgres_uri, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{database_name}"')
    target_uri = postgres_uri.replace("/postgres?", f"/{database_name}?")
    data_dir = tmp_path / "pg-data"
    try:
        assert run_alembic(target_uri, data_dir, "upgrade", V02_HEAD).returncode == 0
        seed_v02_postgres(target_uri)
        assert run_alembic(target_uri, data_dir, "upgrade", V1_HEAD).returncode == 0
        _exec_script_postgres(target_uri, V1_EXTRA_SQL)
        assert run_alembic(target_uri, data_dir, "upgrade", V11_HEAD).returncode == 0
        _exec_script_postgres(target_uri, V11_EXTRA_SQL)
        upgraded = run_alembic(target_uri, data_dir, "upgrade", V12_HEAD)
        assert upgraded.returncode == 0, upgraded.stderr
        verify_v12_upgrade(target_uri, data_dir=data_dir)
        downgraded = run_alembic(target_uri, data_dir, "downgrade", V11_HEAD)
        assert downgraded.returncode == 0, downgraded.stderr
        with psycopg.connect(target_uri) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
                V11_HEAD,
            )
            assert connection.execute("SELECT count(*) FROM parts").fetchone() == (1,)
            assert connection.execute("SELECT count(*) FROM bom_items").fetchone() == (2,)
    finally:
        with psycopg.connect(postgres_uri, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                (database_name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{database_name}"')
