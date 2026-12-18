"""API token lifecycle and bearer-token authentication.

Raw tokens are generated with 256 bits of randomness and shown exactly once.
Only a SHA-256 digest, a short display prefix, and metadata are persisted. A
token never grants more than the owning user's current role permissions; role
changes and account disabling take effect on the next request.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import (
    ConflictError,
    DomainValidationError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security import generate_token, sha256_hex
from app.models import ApiToken, User
from app.modules.audit.service import record_audit
from app.modules.auth.models import ROLE_ADMIN
from app.modules.auth.permissions import permissions_for_roles
from app.modules.auth.schemas import (
    ApiTokenCreate,
    ApiTokenCreated,
    ApiTokenView,
)
from app.modules.auth.scopes import (
    API_SCOPES,
    scopes_grantable_for_permissions,
)
from app.modules.auth.service import AuthContext, user_to_view

logger = logging.getLogger("partstow.auth.tokens")

MAX_ACTIVE_TOKENS_PER_USER = 100
LAST_USED_UPDATE_INTERVAL_SECONDS = 60
_TOKEN_PREFIX_LENGTH = 12


def _token_status(token: ApiToken, now: datetime) -> str:
    if token.revoked_at is not None:
        return "revoked"
    if token.expires_at is not None and token.expires_at <= now:
        return "expired"
    return "active"


class ApiTokenService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ views
    @staticmethod
    def _view(token: ApiToken, now: datetime) -> ApiTokenView:
        return ApiTokenView(
            id=token.id,
            user_id=token.user_id,
            username=token.user.username if token.user is not None else "",
            name=token.name,
            token_prefix=token.token_prefix,
            scopes=list(token.scopes_json or []),
            status=_token_status(token, now),
            expires_at=token.expires_at,
            last_used_at=token.last_used_at,
            revoked_at=token.revoked_at,
            created_by=token.created_by,
            created_by_username=(token.creator.username if token.creator is not None else None),
            created_at=token.created_at,
            updated_at=token.updated_at,
        )

    def _load(self, session, token_id: str) -> ApiToken | None:  # type: ignore[no-untyped-def]
        return session.scalar(
            select(ApiToken)
            .where(ApiToken.id == token_id)
            .options(
                selectinload(ApiToken.user),
                selectinload(ApiToken.creator),
            )
        )

    # ------------------------------------------------------------------ management
    def list_tokens(
        self,
        auth: AuthContext,
        *,
        all_tokens: bool = False,
        user_id: str | None = None,
    ) -> list[ApiTokenView]:
        if all_tokens and ROLE_ADMIN not in auth.user.roles:
            raise ForbiddenError("admin_required", "Only administrators can list all API tokens")
        target_user_id = user_id
        if target_user_id is not None and target_user_id != auth.user.id:
            if ROLE_ADMIN not in auth.user.roles:
                raise ForbiddenError(
                    "admin_required", "Only administrators can list other users' tokens"
                )
        if not all_tokens:
            target_user_id = target_user_id or auth.user.id
        now = datetime.now(UTC)
        with self.db.session() as session:
            statement = (
                select(ApiToken)
                .options(selectinload(ApiToken.user), selectinload(ApiToken.creator))
                .order_by(ApiToken.created_at.desc(), ApiToken.id.desc())
                .limit(500)
            )
            if target_user_id is not None:
                statement = statement.where(ApiToken.user_id == target_user_id)
            rows = session.scalars(statement).all()
            return [self._view(row, now) for row in rows]

    def create_token(
        self, ctx: ServiceContext, auth: AuthContext, payload: ApiTokenCreate
    ) -> ApiTokenCreated:
        target_user_id = payload.user_id or auth.user.id
        if target_user_id != auth.user.id and ROLE_ADMIN not in auth.user.roles:
            raise ForbiddenError(
                "admin_required", "Only administrators can create tokens for other users"
            )
        name = payload.name.strip()
        if not name or len(name) > 100:
            raise DomainValidationError(
                "Token name must be 1-100 characters", code="invalid_token_name"
            )
        scopes: list[str] = []
        for raw_scope in payload.scopes:
            scope = raw_scope.strip()
            if scope and scope not in scopes:
                scopes.append(scope)
        if not scopes:
            raise DomainValidationError("At least one scope is required", code="invalid_scope")
        unknown = [scope for scope in scopes if scope not in API_SCOPES]
        if unknown:
            raise DomainValidationError(
                "Unknown API token scope", code="invalid_scope", details={"scopes": unknown}
            )
        scopes.sort(key=API_SCOPES.index)
        now = datetime.now(UTC)
        expires_at = (
            now + timedelta(days=payload.expires_in_days)
            if payload.expires_in_days is not None
            else None
        )
        raw_token = "pst_" + generate_token(32)

        def operation(session) -> ApiToken:  # type: ignore[no-untyped-def]
            user = session.scalar(
                select(User)
                .where(User.id == target_user_id)
                .options(selectinload(User.roles), selectinload(User.identities))
            )
            if user is None:
                raise NotFoundError("User not found", code="user_not_found")
            if user.status != "active":
                raise ConflictError("user_disabled", "Cannot create API tokens for a disabled user")
            permissions = permissions_for_roles([role.name for role in user.roles])
            allowed = scopes_grantable_for_permissions(permissions)
            disallowed = [scope for scope in scopes if scope not in allowed]
            if disallowed:
                raise DomainValidationError(
                    "Requested scopes exceed the user's permissions",
                    code="scope_not_allowed",
                    details={"scopes": disallowed},
                )
            active_count = (
                session.scalar(
                    select(func.count())
                    .select_from(ApiToken)
                    .where(
                        ApiToken.user_id == user.id,
                        ApiToken.revoked_at.is_(None),
                    )
                )
                or 0
            )
            if active_count >= MAX_ACTIVE_TOKENS_PER_USER:
                raise ConflictError(
                    "token_limit_reached",
                    "The user already has the maximum number of active API tokens",
                )
            token = ApiToken(
                user_id=user.id,
                name=name,
                token_hash=sha256_hex(raw_token),
                token_prefix=raw_token[:_TOKEN_PREFIX_LENGTH],
                scopes_json=scopes,
                expires_at=expires_at,
                created_by=ctx.actor_id or auth.user.id,
            )
            session.add(token)
            session.flush()
            record_audit(
                session,
                ctx,
                action="api_token.create",
                target_type="api_token",
                target_id=token.id,
                summary=f"Created API token {name} for {user.username}",
                details={
                    "name": name,
                    "user_id": user.id,
                    "scopes": scopes,
                    "expires_at": expires_at.isoformat() if expires_at else None,
                },
            )
            return token

        created = self.db.run_write(operation)
        with self.db.session() as session:
            loaded = self._load(session, created.id)
            if loaded is None:
                raise NotFoundError("API token not found", code="token_not_found")
            view = self._view(loaded, now)
        return ApiTokenCreated(**view.model_dump(), token=raw_token)

    def revoke_token(self, ctx: ServiceContext, auth: AuthContext, token_id: str) -> ApiTokenView:
        now = datetime.now(UTC)

        def operation(session) -> ApiToken:  # type: ignore[no-untyped-def]
            token = self._load(session, token_id)
            if token is None:
                raise NotFoundError("API token not found", code="token_not_found")
            if token.user_id != auth.user.id and ROLE_ADMIN not in auth.user.roles:
                raise NotFoundError("API token not found", code="token_not_found")
            if token.revoked_at is None:
                token.revoked_at = now
                record_audit(
                    session,
                    ctx,
                    action="api_token.revoke",
                    target_type="api_token",
                    target_id=token.id,
                    summary=f"Revoked API token {token.name}",
                    details={"user_id": token.user_id, "name": token.name},
                )
                session.flush()
            return token

        token = self.db.run_write(operation)
        return self._view(token, now)

    # ------------------------------------------------------------------ authentication
    def _parse_authorization(self, authorization: str) -> str:
        parts = authorization.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise UnauthorizedError(
                "invalid_token", "API token is missing, invalid, expired, or revoked"
            )
        raw = parts[1].strip()
        if not raw or len(raw) > 512 or any(character.isspace() for character in raw):
            raise UnauthorizedError(
                "invalid_token", "API token is missing, invalid, expired, or revoked"
            )
        return raw

    def resolve_authorization(self, authorization: str) -> AuthContext:
        raw_token = self._parse_authorization(authorization)
        token_hash = sha256_hex(raw_token)
        now = datetime.now(UTC)
        with self.db.session() as session:
            token = session.scalar(
                select(ApiToken)
                .where(ApiToken.token_hash == token_hash)
                .options(
                    selectinload(ApiToken.user).selectinload(User.roles),
                    selectinload(ApiToken.user).selectinload(User.identities),
                )
            )
            if token is None:
                raise UnauthorizedError(
                    "invalid_token", "API token is missing, invalid, expired, or revoked"
                )
            if token.revoked_at is not None:
                raise UnauthorizedError(
                    "invalid_token", "API token is missing, invalid, expired, or revoked"
                )
            if token.expires_at is not None and token.expires_at <= now:
                raise UnauthorizedError(
                    "invalid_token", "API token is missing, invalid, expired, or revoked"
                )
            user = token.user
            if user is None or user.status != "active":
                raise UnauthorizedError(
                    "invalid_token", "API token is missing, invalid, expired, or revoked"
                )
            token_id = token.id
            last_used_at = token.last_used_at
            scopes = frozenset(str(scope) for scope in (token.scopes_json or []))
            user_view = user_to_view(user)

        if (
            last_used_at is None
            or (now - last_used_at).total_seconds() >= LAST_USED_UPDATE_INTERVAL_SECONDS
        ):

            def touch(session) -> None:  # type: ignore[no-untyped-def]
                row = session.get(ApiToken, token_id)
                if row is not None and row.revoked_at is None:
                    row.last_used_at = now

            try:
                self.db.run_write(touch)
            except Exception as exc:
                logger.warning(
                    "api_token_last_used_update_failed",
                    extra={"error_type": type(exc).__name__},
                )
        return AuthContext(
            user=user_view,
            session_id="",
            csrf_token="",
            auth_method="token",
            token_id=token_id,
            token_scopes=scopes,
        )
