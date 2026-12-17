"""Consistent database + attachment backup archives and restore command support."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from app import __version__
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError

BACKUP_FORMAT = "partstow-backup-v1"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _plain_pg_url(settings: Settings) -> str:
    url = make_url(settings.database_url).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


def _find_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise DomainValidationError(
            f"{name} was not found on PATH; install PostgreSQL client tools",
            code="backup_tool_missing",
        )
    return path


class BackupService:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def _schema_revision(self) -> str | None:
        with self.db.engine.connect() as connection:
            try:
                return connection.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                ).scalar_one_or_none()
            except Exception:
                return None

    def _attachment_files(self) -> list[tuple[str, Path]]:
        root = self.settings.data_dir / "attachments"
        if not root.exists():
            return []
        files: list[tuple[str, Path]] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if relative.parts and relative.parts[0] == ".tmp":
                continue
            files.append((relative.as_posix(), path))
        return files

    def _dump_sqlite(self, destination: Path) -> None:
        url = make_url(self.settings.database_url)
        source_path = Path(url.database or "")
        if not source_path.is_file():
            raise DomainValidationError(
                "SQLite database file does not exist", code="backup_database_missing"
            )
        source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
            target.commit()
        finally:
            target.close()
            source.close()

    def _dump_postgres(self, destination: Path) -> None:
        tool = _find_tool("pg_dump")
        completed = subprocess.run(
            [
                tool,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file",
                str(destination),
                _plain_pg_url(self.settings),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise DomainValidationError(
                "PostgreSQL backup failed: " + completed.stderr.strip()[:500],
                code="backup_failed",
            )

    def create(self, output_path: Path, *, force: bool = False) -> Path:
        output_path = output_path.expanduser().resolve()
        if output_path.exists() and not force:
            raise ConflictError(
                "backup_exists",
                "Backup destination already exists; pass --force to overwrite",
            )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        database_type = self.db.dialect_name
        with tempfile.TemporaryDirectory(prefix="partstow-backup-") as temp_name:
            temp = Path(temp_name)
            if database_type == "sqlite":
                database_file = "database.sqlite"
                self._dump_sqlite(temp / database_file)
            elif database_type == "postgresql":
                database_file = "database.dump"
                self._dump_postgres(temp / database_file)
            else:
                raise DomainValidationError(
                    "Unsupported database type for backup",
                    code="backup_unsupported_database",
                )
            attachments_dir = temp / "attachments"
            attachments_dir.mkdir(parents=True, exist_ok=True)
            attachment_entries = []
            for relative, path in self._attachment_files():
                destination = attachments_dir / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                attachment_entries.append(
                    {
                        "path": relative,
                        "size": destination.stat().st_size,
                        "sha256": _sha256_file(destination),
                    }
                )
            manifest = {
                "format": BACKUP_FORMAT,
                "app_version": __version__,
                "database_type": database_type,
                "created_at": datetime.now(UTC).isoformat(),
                "schema_revision": self._schema_revision(),
                "database_file": database_file,
                "database_sha256": _sha256_file(temp / database_file),
                "attachments": attachment_entries,
            }
            (temp / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            temp_output = output_path.with_name(output_path.name + ".partial-" + uuid4_hex())
            try:
                with tarfile.open(temp_output, "w:gz") as archive:
                    for name in ("manifest.json", database_file):
                        archive.add(temp / name, arcname=name)
                    for entry in attachment_entries:
                        archive.add(
                            attachments_dir / entry["path"],
                            arcname="attachments/" + entry["path"],
                        )
                os.replace(temp_output, output_path)
            finally:
                temp_output.unlink(missing_ok=True)
        return output_path

    def restore(self, archive_path: Path, *, force: bool = False) -> dict[str, Any]:
        archive_path = archive_path.expanduser().resolve()
        if not archive_path.is_file():
            raise DomainValidationError("Backup archive does not exist", code="backup_not_found")
        with tempfile.TemporaryDirectory(prefix="partstow-restore-") as temp_name:
            temp = Path(temp_name)
            try:
                with tarfile.open(archive_path, "r:gz") as archive:
                    for member in archive.getmembers():
                        if (
                            member.name.startswith("/")
                            or ".." in Path(member.name).parts
                            or member.issym()
                            or member.islnk()
                            or member.isdev()
                        ):
                            raise DomainValidationError(
                                "Backup archive contains an unsafe path",
                                code="invalid_backup_archive",
                            )
                    archive.extractall(temp, filter="data")
            except (tarfile.TarError, OSError) as exc:
                raise DomainValidationError(
                    "Backup archive could not be extracted",
                    code="invalid_backup_archive",
                ) from exc
            manifest_path = temp / "manifest.json"
            if not manifest_path.is_file():
                raise DomainValidationError(
                    "Backup archive is missing its manifest",
                    code="invalid_backup_archive",
                )
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (ValueError, OSError) as exc:
                raise DomainValidationError(
                    "Backup manifest is invalid", code="invalid_backup_archive"
                ) from exc
            if manifest.get("format") != BACKUP_FORMAT:
                raise DomainValidationError(
                    "Unsupported backup format", code="invalid_backup_archive"
                )
            if manifest.get("app_version") != __version__:
                raise DomainValidationError(
                    "Backup was created by a different PartStow version",
                    code="backup_version_mismatch",
                )
            if manifest.get("database_type") != self.db.dialect_name:
                raise DomainValidationError(
                    "Backup database type does not match the configured database",
                    code="backup_database_type_mismatch",
                )
            database_name = str(manifest.get("database_file") or "")
            if database_name not in {"database.sqlite", "database.dump"}:
                raise DomainValidationError(
                    "Backup manifest has an invalid database file name",
                    code="invalid_backup_archive",
                )
            database_file = temp / database_name
            if not database_file.is_file() or _sha256_file(database_file) != manifest.get(
                "database_sha256"
            ):
                raise DomainValidationError(
                    "Backup database file failed its integrity check",
                    code="invalid_backup_archive",
                )
            for entry in manifest.get("attachments", []):
                relative = Path(str(entry.get("path") or ""))
                if not relative.as_posix() or relative.is_absolute() or ".." in relative.parts:
                    raise DomainValidationError(
                        "Backup manifest has an unsafe attachment path",
                        code="invalid_backup_archive",
                    )
                path = temp / "attachments" / relative
                if not path.resolve().is_relative_to((temp / "attachments").resolve()):
                    raise DomainValidationError(
                        "Backup manifest has an unsafe attachment path",
                        code="invalid_backup_archive",
                    )
                if (
                    not path.is_file()
                    or path.stat().st_size != entry.get("size")
                    or _sha256_file(path) != entry.get("sha256")
                ):
                    raise DomainValidationError(
                        "Backup attachments failed their integrity check",
                        code="invalid_backup_archive",
                    )

            self._assert_restore_target(force=force)
            self.db.dispose()
            if self.db.dialect_name == "sqlite":
                self._restore_sqlite(database_file)
            else:
                self._restore_postgres(database_file)
            target_attachments = self.settings.data_dir / "attachments"
            if target_attachments.exists():
                shutil.rmtree(target_attachments)
            target_attachments.mkdir(parents=True, exist_ok=True)
            source_attachments = temp / "attachments"
            if source_attachments.exists():
                for entry in manifest.get("attachments", []):
                    relative = Path(entry["path"])
                    source = source_attachments / relative
                    destination = target_attachments / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
            return {
                "app_version": manifest["app_version"],
                "database_type": manifest["database_type"],
                "created_at": manifest["created_at"],
                "attachments": len(manifest.get("attachments", [])),
            }

    def _assert_restore_target(self, *, force: bool) -> None:
        has_data = False
        if self.db.dialect_name == "sqlite":
            url = make_url(self.settings.database_url)
            database_path = Path(url.database or "")
            has_data = database_path.is_file() and database_path.stat().st_size > 0
        else:
            inspector = inspect(self.db.engine)
            tables = set(inspector.get_table_names())
            has_data = bool(tables - {"alembic_version"})
        attachments = self.settings.data_dir / "attachments"
        if attachments.exists():
            for path in attachments.rglob("*"):
                if path.is_file() and ".tmp" not in path.parts:
                    has_data = True
                    break
        if has_data and not force:
            raise ConflictError(
                "restore_target_not_empty",
                "Restore target already contains data; pass --force to replace it",
            )

    def _restore_sqlite(self, database_file: Path) -> None:
        url = make_url(self.settings.database_url)
        database_path = Path(url.database or "")
        database_path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            Path(str(database_path) + suffix).unlink(missing_ok=True)
        shutil.copy2(database_file, database_path)

    def _restore_postgres(self, database_file: Path) -> None:
        tool = _find_tool("pg_restore")
        completed = subprocess.run(
            [
                tool,
                "--clean",
                "--if-exists",
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                "--single-transaction",
                "--dbname",
                _plain_pg_url(self.settings),
                str(database_file),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise DomainValidationError(
                "PostgreSQL restore failed: " + completed.stderr.strip()[:500],
                code="restore_failed",
            )


def uuid4_hex() -> str:
    import uuid

    return uuid.uuid4().hex
