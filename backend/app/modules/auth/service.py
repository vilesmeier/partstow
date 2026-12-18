"""Authentication, sessions, user management, and RBAC."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import (
    ConflictError,
    DomainValidationError,
    ForbiddenError,
    NotFoundError,
    TooManyRequestsError,
    UnauthorizedError,
)
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.security import (
    generate_token,
    hash_password,
    sha256_hex,
    sign_cookie_value,
    unsign_cookie_value,
    validate_password_policy,
    verify_password,
)
from app.models import Role, User, UserIdentity, UserSession
from app.modules.audit.service import record_audit
from app.modules.auth.models import (
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_NAMES,
    ROLE_OPERATOR,
    ROLE_VIEWER,
)
from app.modules.auth.permissions import ROLE_DESCRIPTIONS, permissions_for_roles
from app.modules.auth.schemas import (
    LoginResult,
    PasswordChange,
    UserCreate,
    UserUpdate,
    UserView,
)
from app.modules.auth.throttle import LoginThrottle

ROLE_IDS = {
    ROLE_ADMIN: "00000000-0000-0000-0000-000000000001",
    ROLE_EDITOR: "00000000-0000-0000-0000-000000000002",
    ROLE_OPERATOR: "00000000-0000-0000-0000-000000000003",
    ROLE_VIEWER: "00000000-0000-0000-0000-000000000004",
}

_USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")


def seed_roles(session: Session) -> None:
    """Create built-in roles if they are missing (used by tests and fresh installs)."""
    existing = set(session.scalars(select(Role.name)).all())
    for name in ROLE_NAMES:
        if name not in existing:
            session.add(
                Role(
                    id=ROLE_IDS[name],
                    name=name,
                    description=ROLE_DESCRIPTIONS[name],
                )
            )


def normalize_username(username: str) -> str:
    value = username.strip().lower()
    if not _USERNAME_PATTERN.fullmatch(value):
        raise DomainValidationError(
            "username must be 3-64 characters using lowercase letters, digits, '.', '_' or '-'",
            code="invalid_username",
        )
    return value


def normalize_display_name(display_name: str) -> str:
    value = display_name.strip()
    if not value:
        raise DomainValidationError("display_name must not be empty", code="invalid_display_name")
    if len(value) > 120:
        raise DomainValidationError(
            "display_name must be at most 120 characters", code="invalid_display_name"
        )
    return value


def user_to_view(user: User) -> UserView:
    role_names = sorted(
        (role.name for role in user.roles),
        key=lambda name: ROLE_NAMES.index(name) if name in ROLE_NAMES else 99,
    )
    permissions = permissions_for_roles(role_names)
    return UserView(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        status=user.status,
        roles=role_names,
        permissions=sorted(permissions),
        has_password=bool(user.password_hash),
        is_oidc=bool(user.identities),
        last_login_at=user.last_login_at,
    )


@dataclass(frozen=True)
class AuthContext:
    user: UserView
    session_id: str
    csrf_token: str
    auth_method: str
    token_id: str | None = None
    token_scopes: frozenset[str] = frozenset()

    @property
    def is_api_token(self) -> bool:
        return self.auth_method == "token"


@dataclass(frozen=True)
class SessionIssue:
    cookie_value: str
    csrf_token: str
    expires_at: datetime


class AuthService:
    USER_SORTABLE = {
        "username": User.username,
        "display_name": User.display_name,
        "created_at": User.created_at,
    }

    def __init__(
        self,
        db: Database,
        settings: Settings,
        throttle: LoginThrottle | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.throttle = throttle or LoginThrottle()

    # ------------------------------------------------------------------ sessions
    def issue_session(
        self, session: Session, user: User, auth_method: str = "local"
    ) -> SessionIssue:
        raw_token = generate_token(32)
        csrf_token = generate_token(32)
        expires_at = datetime.now(UTC) + timedelta(hours=self.settings.session_ttl_hours)
        session.add(
            UserSession(
                user_id=user.id,
                token_hash=sha256_hex(raw_token),
                csrf_token=csrf_token,
                auth_method=auth_method,
                expires_at=expires_at,
            )
        )
        cookie_value = sign_cookie_value(self.settings.secret_key or "", "session", raw_token)
        return SessionIssue(cookie_value=cookie_value, csrf_token=csrf_token, expires_at=expires_at)

    def resolve_session(self, cookie_value: str | None) -> AuthContext:
        raw_token = unsign_cookie_value(self.settings.secret_key or "", "session", cookie_value)
        if not raw_token:
            raise UnauthorizedError("invalid_session", "Session is missing or invalid")
        token_hash = sha256_hex(raw_token)
        with self.db.session() as session:
            row = session.execute(
                select(UserSession, User)
                .join(User, User.id == UserSession.user_id)
                .where(UserSession.token_hash == token_hash)
                .options(selectinload(User.roles), selectinload(User.identities))
            ).first()
            if row is None:
                raise UnauthorizedError("invalid_session", "Session is missing or invalid")
            user_session, user = row
            if user_session.expires_at <= datetime.now(UTC):
                raise UnauthorizedError("invalid_session", "Session has expired")
            if user.status != "active":
                raise UnauthorizedError("invalid_session", "Account is disabled")
            return AuthContext(
                user=user_to_view(user),
                session_id=user_session.id,
                csrf_token=user_session.csrf_token,
                auth_method=user_session.auth_method,
            )

    def logout(self, auth: AuthContext, ctx: ServiceContext) -> None:
        def operation(session: Session) -> None:
            record = session.get(UserSession, auth.session_id)
            if record is not None and record.user_id == auth.user.id:
                session.delete(record)
            record_audit(
                session,
                ctx,
                action="auth.logout",
                target_type="user",
                target_id=auth.user.id,
                summary="User logged out",
            )

        self.db.run_write(operation)

    # ------------------------------------------------------------------ local login
    def login_local(
        self,
        username: str,
        password: str,
        *,
        ip_address: str | None,
        request_id: str | None,
    ) -> tuple[LoginResult, SessionIssue]:
        """Local login that returns both the JSON payload and the signed cookie."""
        normalized = username.strip().lower()
        throttle_key = f"{normalized}|{ip_address or '-'}"
        retry_after = self.throttle.retry_after(throttle_key)
        if retry_after is not None:
            raise TooManyRequestsError(
                "Too many failed login attempts; try again later", retry_after
            )
        with self.db.session() as session:
            user = session.scalar(
                select(User)
                .where(User.username == normalized)
                .options(selectinload(User.roles), selectinload(User.identities))
            )
            valid_password = bool(user and verify_password(user.password_hash, password))
            user_id = user.id if user is not None else None
            disabled = bool(user is not None and user.status != "active")
        ctx = ServiceContext(actor_id=user_id, request_id=request_id, ip_address=ip_address)
        if user is None or not valid_password:
            self.throttle.register_failure(throttle_key)
            self._record_login_failure(
                ctx, user_id=user_id, username=normalized, reason="invalid_credentials"
            )
            raise UnauthorizedError("invalid_credentials", "Invalid username or password")
        if disabled:
            self.throttle.register_failure(throttle_key)
            self._record_login_failure(
                ctx, user_id=user_id, username=normalized, reason="account_disabled"
            )
            raise ForbiddenError("account_disabled", "This account is disabled")

        def operation(session: Session) -> tuple[LoginResult, SessionIssue]:
            current = session.get(User, user_id)
            if current is None or current.status != "active":
                raise ForbiddenError("account_disabled", "This account is disabled")
            issue = self.issue_session(session, current, "local")
            current.last_login_at = datetime.now(UTC)
            record_audit(
                session,
                ServiceContext(actor_id=current.id, request_id=request_id, ip_address=ip_address),
                action="auth.login_success",
                target_type="user",
                target_id=current.id,
                summary="Local login succeeded",
            )
            session.flush()
            return (
                LoginResult(
                    user=user_to_view(current),
                    csrf_token=issue.csrf_token,
                    auth_method="local",
                    expires_at=issue.expires_at,
                ),
                issue,
            )

        try:
            result, issue = self.db.run_write(operation)
        except Exception:
            self.throttle.register_failure(throttle_key)
            raise
        self.throttle.reset(throttle_key)
        return result, issue

    def _record_login_failure(
        self,
        ctx: ServiceContext,
        *,
        user_id: str | None,
        username: str,
        reason: str,
    ) -> None:
        def operation(session: Session) -> None:
            record_audit(
                session,
                ctx,
                action="auth.login_failed",
                target_type="user",
                target_id=user_id,
                result="failure",
                summary="Local login failed",
                details={"username": username, "reason": reason},
                actor_id=user_id,
            )

        self.db.run_write(operation)

    # ------------------------------------------------------------------ user management
    def list_users(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        status: str | None = None,
        sort: str | None = None,
    ) -> Page[UserView]:
        column, descending = resolve_sort(sort, self.USER_SORTABLE, "username")
        with self.db.session() as session:
            conditions = []
            if q:
                pattern = f"%{q.strip().lower()}%"
                conditions.append(
                    func.lower(User.username).like(pattern)
                    | func.lower(User.display_name).like(pattern)
                )
            if status:
                if status not in {"active", "disabled"}:
                    raise DomainValidationError("status must be active or disabled")
                conditions.append(User.status == status)
            total = session.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
            order = column.desc() if descending else column.asc()
            users = session.scalars(
                select(User)
                .where(*conditions)
                .order_by(order, User.id)
                .options(selectinload(User.roles), selectinload(User.identities))
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            return make_page(
                [user_to_view(user) for user in users],
                total,
                page.page,
                page.page_size,
            )

    def get_user(self, user_id: str) -> UserView:
        with self.db.session() as session:
            user = self._load_user(session, user_id)
            return user_to_view(user)

    def create_local_user(self, ctx: ServiceContext, payload: UserCreate) -> UserView:
        username = normalize_username(payload.username)
        display_name = normalize_display_name(payload.display_name)
        try:
            validate_password_policy(payload.password, username=username)
        except ValueError as exc:
            raise DomainValidationError(str(exc), code="invalid_password") from exc
        if payload.role not in ROLE_NAMES:
            raise DomainValidationError("Unknown role", code="invalid_role")

        def operation(session: Session) -> UserView:
            if session.scalar(select(User.id).where(User.username == username)):
                raise ConflictError("username_exists", "Username is already in use")
            role = session.scalar(select(Role).where(Role.name == payload.role))
            if role is None:
                raise DomainValidationError("Role does not exist", code="invalid_role")
            user = User(
                username=username,
                display_name=display_name,
                status="active",
                password_hash=hash_password(payload.password),
            )
            user.roles = [role]
            session.add(user)
            session.flush()
            record_audit(
                session,
                ctx,
                action="user.create",
                target_type="user",
                target_id=user.id,
                summary=f"Created local user {username}",
                details={"username": username, "role": payload.role},
            )
            return user_to_view(user)

        return self.db.run_write(operation)

    def update_user(self, ctx: ServiceContext, user_id: str, payload: UserUpdate) -> UserView:
        fields = payload.model_fields_set
        if not fields:
            return self.get_user(user_id)
        if "display_name" in fields and payload.display_name is not None:
            display_name = normalize_display_name(payload.display_name)
        else:
            display_name = None
        if "password" in fields and payload.password is not None:
            try:
                validate_password_policy(payload.password)
            except ValueError as exc:
                raise DomainValidationError(str(exc), code="invalid_password") from exc

        def operation(session: Session) -> UserView:
            user = self._load_user(session, user_id)
            is_oidc = bool(user.identities)
            current_roles = [role.name for role in user.roles]
            if payload.role is not None and is_oidc and payload.role not in current_roles:
                raise ConflictError(
                    "oidc_role_managed_by_mapping",
                    "Roles for OIDC users are managed by the configured group mapping",
                )
            changes: list[str] = []
            new_status = payload.status if "status" in fields else None
            new_role = payload.role if "role" in fields else None
            if "status" in fields and payload.status is None:
                raise DomainValidationError("status must not be null")
            if "role" in fields and payload.role is None:
                raise DomainValidationError("role must not be null")

            removes_admin = ROLE_ADMIN in current_roles and (
                (new_role is not None and new_role != ROLE_ADMIN) or (new_status == "disabled")
            )
            if user.id == ctx.actor_id and new_status == "disabled":
                raise ConflictError("cannot_disable_self", "You cannot disable your own account")
            if removes_admin:
                other_admins = (
                    session.scalar(
                        select(func.count(func.distinct(User.id)))
                        .select_from(User)
                        .join(User.roles)
                        .where(
                            Role.name == ROLE_ADMIN,
                            User.status == "active",
                            User.id != user.id,
                        )
                    )
                    or 0
                )
                if other_admins == 0:
                    raise ConflictError(
                        "last_admin_required",
                        "At least one active Admin account must remain",
                    )

            if display_name is not None and display_name != user.display_name:
                user.display_name = display_name
                changes.append("display_name")
            if new_status is not None and new_status != user.status:
                user.status = new_status
                changes.append("status")
                if new_status == "disabled":
                    session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            if new_role is not None and new_role not in current_roles:
                role = session.scalar(select(Role).where(Role.name == new_role))
                if role is None:
                    raise DomainValidationError("Role does not exist", code="invalid_role")
                user.roles = [role]
                changes.append("role")
            if payload.password is not None:
                user.password_hash = hash_password(payload.password)
                changes.append("password")
                session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            if not changes:
                return user_to_view(user)
            record_audit(
                session,
                ctx,
                action="user.update",
                target_type="user",
                target_id=user.id,
                summary=f"Updated user {user.username}",
                details={"changed": changes},
            )
            session.flush()
            return user_to_view(user)

        return self.db.run_write(operation)

    def change_password(
        self, auth: AuthContext, ctx: ServiceContext, payload: PasswordChange
    ) -> None:
        try:
            validate_password_policy(payload.new_password)
        except ValueError as exc:
            raise DomainValidationError(str(exc), code="invalid_password") from exc
        with self.db.session() as session:
            user = self._load_user(session, auth.user.id)
            if not verify_password(user.password_hash, payload.current_password):
                raise ForbiddenError("invalid_current_password", "Current password is incorrect")
        new_hash = hash_password(payload.new_password)

        def operation(session: Session) -> None:
            user = self._load_user(session, auth.user.id)
            if not verify_password(user.password_hash, payload.current_password):
                raise ForbiddenError("invalid_current_password", "Current password is incorrect")
            user.password_hash = new_hash
            session.execute(
                delete(UserSession).where(
                    UserSession.user_id == user.id,
                    UserSession.id != auth.session_id,
                )
            )
            record_audit(
                session,
                ctx,
                action="auth.password_changed",
                target_type="user",
                target_id=user.id,
                summary="User changed local password",
            )

        self.db.run_write(operation)

    def reset_local_admin_password(
        self,
        *,
        username: str,
        new_password: str,
    ) -> UserView:
        """Controlled CLI recovery path for a local Admin account."""
        normalized = username.strip().lower()
        try:
            validate_password_policy(new_password, username=normalized)
        except ValueError as exc:
            raise DomainValidationError(str(exc), code="invalid_password") from exc

        def operation(session: Session) -> UserView:
            user = session.scalar(
                select(User)
                .where(User.username == normalized)
                .options(selectinload(User.roles), selectinload(User.identities))
            )
            if user is None:
                raise NotFoundError("User not found", code="user_not_found")
            if ROLE_ADMIN not in {role.name for role in user.roles}:
                raise ConflictError(
                    "not_local_admin",
                    "Only an Admin account can be reset from the recovery command",
                )
            user.password_hash = hash_password(new_password)
            session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            record_audit(
                session,
                ServiceContext(actor_id=None, request_id=None, ip_address=None),
                action="auth.admin_password_reset",
                target_type="user",
                target_id=user.id,
                summary="Local admin password reset via CLI recovery command",
            )
            session.flush()
            return user_to_view(user)

        return self.db.run_write(operation)

    def _load_user(self, session: Session, user_id: str) -> User:
        user = session.scalar(
            select(User)
            .where(User.id == user_id)
            .options(selectinload(User.roles), selectinload(User.identities))
        )
        if user is None:
            raise NotFoundError("User not found", code="user_not_found")
        return user

    def role_by_name(self, session: Session, name: str) -> Role:
        role = session.scalar(select(Role).where(Role.name == name))
        if role is None:
            raise DomainValidationError(f"Role {name!r} does not exist", code="invalid_role")
        return role

    def find_or_create_oidc_user(
        self,
        session: Session,
        *,
        issuer: str,
        subject: str,
        username_hint: str | None,
        display_name_hint: str | None,
        email: str | None,
        role_names: list[str],
        ctx: ServiceContext,
    ) -> User:
        """Resolve an OIDC identity without ever merging by email or display name."""
        identity = session.scalar(
            select(UserIdentity)
            .where(UserIdentity.issuer == issuer, UserIdentity.subject == subject)
            .options(selectinload(UserIdentity.user).selectinload(User.roles))
        )
        roles = [
            self.role_by_name(session, name)
            for name in sorted(
                set(role_names),
                key=lambda name: ROLE_NAMES.index(name) if name in ROLE_NAMES else 99,
            )
        ]
        if identity is not None:
            user = identity.user
            if user.status != "active":
                raise ForbiddenError("oidc_user_disabled", "This account is disabled")
            user.roles = roles
            if display_name_hint and not user.display_name:
                user.display_name = display_name_hint[:120]
            user.last_login_at = datetime.now(UTC)
            return user

        candidate = _sanitize_oidc_username(username_hint) or _sanitize_oidc_username(subject)
        base = candidate
        suffix = 1
        while session.scalar(select(User.id).where(User.username == candidate)):
            suffix += 1
            tail = f"-{suffix}"
            candidate = (base[: 64 - len(tail)] + tail).rstrip("._-")
        user = User(
            id=str(uuid4()),
            username=candidate,
            display_name=(display_name_hint or username_hint or candidate)[:120],
            email=(email or None),
            status="active",
        )
        user.roles = roles
        session.add(user)
        session.flush()
        session.add(UserIdentity(user_id=user.id, issuer=issuer, subject=subject))
        session.flush()
        return user


def _sanitize_oidc_username(value: str | None) -> str:
    if not value:
        return ""
    candidate = re.sub(r"[^a-z0-9._-]+", "-", value.strip().lower())
    candidate = re.sub(r"-+", "-", candidate).strip("._-")
    if len(candidate) < 3:
        return ""
    if not candidate[0].isalnum():
        candidate = "u" + candidate
    return candidate[:64]
