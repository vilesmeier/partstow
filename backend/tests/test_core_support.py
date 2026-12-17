from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import Database
from app.core.security import (
    generate_token,
    hash_password,
    sign_cookie_value,
    unsign_cookie_value,
    validate_password_policy,
    verify_password,
)
from app.core.types import UTCDateTime
from app.core.units import format_scaled, parse_scaled

SECRET = "s" * 32


def test_password_hash_roundtrip_and_rejection():
    password_hash = hash_password("correct horse battery staple")
    assert password_hash != "correct horse battery staple"
    assert verify_password(password_hash, "correct horse battery staple")
    assert not verify_password(password_hash, "wrong password")
    assert not verify_password(None, "anything")


def test_password_policy_requires_length_and_distinct_username():
    validate_password_policy("long-enough-password", username="alice")
    with pytest.raises(ValueError, match="at least 12"):
        validate_password_policy("too-short")
    with pytest.raises(ValueError, match="must not equal"):
        validate_password_policy("same-username", username="same-username")


def test_cookie_signing_rejects_tampering():
    token = generate_token()
    signed = sign_cookie_value(SECRET, "session", token)
    assert unsign_cookie_value(SECRET, "session", signed) == token
    assert unsign_cookie_value(SECRET, "session", signed + "x") is None
    assert unsign_cookie_value(SECRET, "other-purpose", signed) is None
    assert unsign_cookie_value(SECRET, "session", None) is None


def test_utc_type_normalizes_naive_and_aware_values():
    converter = UTCDateTime()
    naive = datetime(2026, 1, 1, 12, 0)
    aware = datetime(2026, 1, 1, 20, 0, tzinfo=UTC)
    assert converter.process_bind_param(naive, None) == naive
    assert converter.process_bind_param(aware, None) == aware.replace(tzinfo=None)
    assert converter.process_result_value(naive, None).tzinfo == UTC


def test_database_writes_and_reads_sqlite(tmp_path):
    settings = Settings(
        _env_file=None,
        secret_key=SECRET,
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'db.sqlite'}",
    )
    database = Database(settings)
    try:
        assert database.dialect_name == "sqlite"
        assert database.ping()
        with database.session() as session:
            assert session.execute(select(1)).scalar_one() == 1
    finally:
        database.dispose()


def test_scaled_roundtrip_keeps_fixed_precision():
    value = parse_scaled("0.000001", 6)
    assert value == 1
    assert format_scaled(value, 6) == "0.000001"
