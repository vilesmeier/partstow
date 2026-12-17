"""PartStow command-line entry points."""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from app import __version__
from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import AppError
from app.modules.auth.schemas import UserCreate
from app.modules.auth.service import AuthService, normalize_display_name, normalize_username
from app.modules.system.backup import BackupService


def _read_password(confirm: bool) -> str:
    if confirm:
        first = getpass.getpass("Password: ")
        second = getpass.getpass("Repeat password: ")
        if first != second:
            raise SystemExit("Passwords do not match")
        return first
    return getpass.getpass("New password: ")


def _read_stdin_password() -> str:
    value = sys.stdin.readline()
    if not value:
        raise SystemExit("No password received on stdin")
    return value.rstrip("\r\n")


def _cmd_admin_create(args: argparse.Namespace) -> int:
    settings = Settings()
    password = _read_stdin_password() if args.password_stdin else _read_password(True)
    db = Database(settings)
    try:
        username = normalize_username(args.username)
        display_name = normalize_display_name(args.display_name or args.username)
        service = AuthService(db, settings)
        user = service.create_local_user(
            ServiceContext(actor_id=None, request_id=None, ip_address=None),
            UserCreate(
                username=username,
                display_name=display_name,
                password=password,
                role="Admin",
            ),
        )
        print(f"Created local Admin user {user.username}")
        return 0
    finally:
        db.dispose()


def _cmd_admin_reset(args: argparse.Namespace) -> int:
    settings = Settings()
    password = _read_stdin_password() if args.password_stdin else _read_password(True)
    db = Database(settings)
    try:
        service = AuthService(db, settings)
        user = service.reset_local_admin_password(username=args.username, new_password=password)
        print(f"Password reset for Admin user {user.username}")
        return 0
    finally:
        db.dispose()


def _cmd_backup_create(args: argparse.Namespace) -> int:
    settings = Settings()
    db = Database(settings)
    try:
        output = BackupService(settings, db).create(Path(args.output), force=args.force)
        print(f"Backup written to {output}")
        return 0
    finally:
        db.dispose()


def _cmd_backup_restore(args: argparse.Namespace) -> int:
    settings = Settings()
    db = Database(settings)
    try:
        summary = BackupService(settings, db).restore(Path(args.archive), force=args.force)
        print(
            "Restore complete: "
            f"database={summary['database_type']}, "
            f"attachments={summary['attachments']}, "
            f"backup_created_at={summary['created_at']}"
        )
        return 0
    finally:
        db.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="partstow", description="PartStow administration commands"
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    admin = subparsers.add_parser("admin", help="local administrator recovery commands")
    admin_sub = admin.add_subparsers(dest="admin_command", required=True)

    create = admin_sub.add_parser("create", help="create a local Admin account")
    create.add_argument("username")
    create.add_argument("--display-name")
    create.add_argument("--password-stdin", action="store_true")
    create.set_defaults(func=_cmd_admin_create)

    reset = admin_sub.add_parser("reset-password", help="reset an existing local Admin password")
    reset.add_argument("username")
    reset.add_argument("--password-stdin", action="store_true")
    reset.set_defaults(func=_cmd_admin_reset)

    backup = subparsers.add_parser("backup", help="backup and restore commands")
    backup_sub = backup.add_subparsers(dest="backup_command", required=True)
    backup_create = backup_sub.add_parser(
        "create", help="create a consistent database and attachment archive"
    )
    backup_create.add_argument("--output", required=True)
    backup_create.add_argument("--force", action="store_true")
    backup_create.set_defaults(func=_cmd_backup_create)
    backup_restore = backup_sub.add_parser(
        "restore", help="restore a backup archive into this installation"
    )
    backup_restore.add_argument("archive")
    backup_restore.add_argument("--force", action="store_true")
    backup_restore.set_defaults(func=_cmd_backup_restore)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except AppError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
