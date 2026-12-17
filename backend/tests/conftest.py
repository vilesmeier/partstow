from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Base, Database
from app.main import create_app
from app.models import CodeSequence
from app.modules.auth.schemas import UserCreate
from app.modules.auth.service import AuthService, seed_roles


def pytest_addoption(parser):
    parser.addoption(
        "--db",
        action="store",
        default=os.environ.get("PARTSTOW_TEST_DB", "sqlite"),
        choices=["sqlite", "postgres"],
        help="Database backend for integration tests",
    )


@pytest.fixture(scope="session")
def database_backend(pytestconfig) -> str:
    return pytestconfig.getoption("--db")


@pytest.fixture(scope="session")
def postgres_uri(database_backend: str) -> Iterator[str | None]:
    if database_backend != "postgres":
        yield None
        return
    import pgserver

    pgdata = tempfile.mkdtemp(prefix="partstow-pg-")
    server = pgserver.get_server(pgdata)
    try:
        yield server.get_uri()
    finally:
        server.cleanup()


@pytest.fixture()
def settings(tmp_path: Path, database_backend: str, postgres_uri: str | None) -> Settings:
    data_dir = tmp_path / "data"
    if database_backend == "postgres":
        assert postgres_uri is not None
        database_url = postgres_uri
    else:
        database_url = f"sqlite:///{tmp_path / 'partstow-test.db'}"
    return Settings(
        _env_file=None,
        secret_key="test-secret-" + "x" * 32,
        data_dir=data_dir,
        database_url=database_url,
        base_url="http://testserver",
        log_level="WARNING",
        frontend_dist=None,
        upload_max_size=2 * 1024 * 1024,
        import_max_rows=200,
    )


@pytest.fixture()
def db(settings: Settings) -> Iterator[Database]:
    database = Database(settings)
    if database.dialect_name == "postgresql":
        Base.metadata.drop_all(database.engine)
    Base.metadata.create_all(database.engine)
    with database.session() as session:
        if database.dialect_name == "postgresql":
            from sqlalchemy import text

            session.execute(text("TRUNCATE TABLE roles CASCADE"))
        seed_roles(session)
        session.add(CodeSequence(name="part", next_value=1))
        session.commit()
    try:
        yield database
    finally:
        database.dispose()


@dataclass(frozen=True)
class AdminCredentials:
    username: str
    password: str


@pytest.fixture()
def admin_credentials(db: Database) -> AdminCredentials:
    username = "admin"
    password = "Admin-password-123"
    AuthService(db, db.settings).create_local_user(
        ServiceContext(actor_id=None, request_id=None, ip_address=None),
        UserCreate(
            username=username,
            display_name="Administrator",
            password=password,
            role="Admin",
        ),
    )
    return AdminCredentials(username=username, password=password)


@pytest.fixture()
def app(settings: Settings, admin_credentials: AdminCredentials):
    return create_app(settings)


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth_client(client: TestClient, admin_credentials: AdminCredentials) -> TestClient:
    response = client.post(
        "/api/v1/auth/local/login",
        json={
            "username": admin_credentials.username,
            "password": admin_credentials.password,
        },
    )
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return client


@pytest.fixture()
def service_ctx() -> ServiceContext:
    return ServiceContext(actor_id=None, request_id="test-request", ip_address="127.0.0.1")
