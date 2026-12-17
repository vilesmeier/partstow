"""SQLAlchemy base classes and the database/Unit-of-Work infrastructure."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from time import sleep
from typing import TypeVar
from uuid import uuid4

from sqlalchemy import MetaData, String, create_engine, event, func, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import Settings
from app.core.errors import RetryableTransaction
from app.core.types import UTCDateTime, utcnow

T = TypeVar("T")


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


def ensure_data_dirs(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "attachments").mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "imports" / "temporary").mkdir(parents=True, exist_ok=True)
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        Path(url.database).expanduser().parent.mkdir(parents=True, exist_ok=True)


def _create_engine(settings: Settings) -> Engine:
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite":
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.execute("PRAGMA synchronous=NORMAL")
                if url.database != ":memory:":
                    cursor.execute("PRAGMA journal_mode=WAL")
            finally:
                cursor.close()

        return engine
    return create_engine(url, pool_pre_ping=True)


def _is_retryable_db_error(exc: OperationalError) -> bool:
    orig = exc.orig
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate in {"40001", "40P01"}:
        return True
    if orig is not None and type(orig).__name__ in {
        "SerializationFailure",
        "DeadlockDetected",
        "LockNotAvailable",
    }:
        return True
    message = str(exc).lower()
    return any(
        fragment in message
        for fragment in (
            "database is locked",
            "database is busy",
            "deadlock",
            "could not serialize",
            "serialization failure",
            "try again",
        )
    )


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        ensure_data_dirs(settings)
        self.engine = _create_engine(settings)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )

    @property
    def dialect_name(self) -> str:
        return self.engine.dialect.name

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
        finally:
            session.close()

    def run_write(self, operation: Callable[[Session], T], *, retries: int = 5) -> T:
        """Run one business transaction, retrying only transient database conflicts."""
        for attempt in range(retries + 1):
            session = self.session_factory()
            try:
                result = operation(session)
                session.commit()
                return result
            except RetryableTransaction:
                session.rollback()
                if attempt >= retries:
                    raise
            except OperationalError as exc:
                session.rollback()
                if attempt >= retries or not _is_retryable_db_error(exc):
                    raise
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()
            sleep(0.05 * (attempt + 1))
        raise RuntimeError("transaction retry loop exhausted")

    def ping(self) -> bool:
        with self.engine.connect() as connection:
            connection.execute(select(1))
        return True

    def dispose(self) -> None:
        self.engine.dispose()
