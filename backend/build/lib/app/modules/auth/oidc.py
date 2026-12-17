"""Native OIDC Authorization Code + PKCE login."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ForbiddenError
from app.core.security import generate_token, sha256_hex, sign_cookie_value, unsign_cookie_value
from app.models import OidcState
from app.modules.audit.service import record_audit
from app.modules.auth.schemas import LoginResult
from app.modules.auth.service import AuthService, SessionIssue, user_to_view
from app.modules.system.service import get_oidc_role_mappings

_ALLOWED_ID_TOKEN_ALGORITHMS = {
    "RS256",
    "RS384",
    "RS512",
    "ES256",
    "ES384",
    "ES512",
    "PS256",
    "PS384",
    "PS512",
    "EdDSA",
}


class OidcFlowError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class OidcBeginResult:
    authorization_url: str
    state_cookie_value: str


@dataclass(frozen=True)
class OidcCallbackResult:
    payload: LoginResult
    issue: SessionIssue


@dataclass(frozen=True)
class _StoredState:
    nonce: str
    code_verifier: str
    redirect_uri: str


class OidcService:
    def __init__(self, db: Database, settings: Settings, auth_service: AuthService) -> None:
        self.db = db
        self.settings = settings
        self.auth = auth_service
        self._discovery: dict[str, Any] | None = None
        self._discovery_fetched_at = 0.0
        self._jwk_client: jwt.PyJWKClient | None = None
        self._jwk_uri: str | None = None

    @property
    def enabled(self) -> bool:
        return self.settings.oidc_enabled

    def _require_enabled(self) -> None:
        if not self.enabled:
            raise OidcFlowError("oidc_disabled", "OIDC is not enabled")

    def _discover(self) -> dict[str, Any]:
        self._require_enabled()
        now = time.monotonic()
        if self._discovery is not None and now - self._discovery_fetched_at < 300:
            return self._discovery
        issuer = (self.settings.oidc_issuer_url or "").rstrip("/")
        try:
            response = httpx.get(issuer + "/.well-known/openid-configuration", timeout=10.0)
            response.raise_for_status()
            document = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise OidcFlowError(
                "oidc_discovery_failed", "Unable to load the identity provider configuration"
            ) from exc
        discovered_issuer = str(document.get("issuer", "")).rstrip("/")
        if discovered_issuer != issuer:
            raise OidcFlowError(
                "oidc_issuer_mismatch", "Identity provider issuer does not match configuration"
            )
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not document.get(key):
                raise OidcFlowError(
                    "oidc_discovery_invalid", "Identity provider discovery is incomplete"
                )
        self._discovery = document
        self._discovery_fetched_at = now
        return document

    def _jwk_client_for(self, discovery: dict[str, Any]) -> jwt.PyJWKClient:
        jwk_uri = str(discovery["jwks_uri"])
        if self._jwk_client is None or self._jwk_uri != jwk_uri:
            self._jwk_client = jwt.PyJWKClient(jwk_uri, cache_keys=True, lifespan=300)
            self._jwk_uri = jwk_uri
        return self._jwk_client

    def begin_login(self) -> OidcBeginResult:
        discovery = self._discover()
        state = generate_token(32)
        nonce = generate_token(32)
        verifier = generate_token(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        redirect_uri = self.settings.oidc_redirect_uri
        expires_at = datetime.now(UTC) + timedelta(minutes=10)

        def operation(session) -> None:  # type: ignore[no-untyped-def]
            session.execute(delete(OidcState).where(OidcState.expires_at < datetime.now(UTC)))
            session.add(
                OidcState(
                    state_hash=sha256_hex(state),
                    nonce=nonce,
                    code_verifier=verifier,
                    redirect_uri=redirect_uri,
                    expires_at=expires_at,
                )
            )

        self.db.run_write(operation)
        params = {
            "response_type": "code",
            "client_id": self.settings.oidc_client_id or "",
            "redirect_uri": redirect_uri,
            "scope": self.settings.oidc_scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        authorization_url = (
            str(discovery["authorization_endpoint"])
            + ("&" if "?" in str(discovery["authorization_endpoint"]) else "?")
            + urlencode(params)
        )
        return OidcBeginResult(
            authorization_url=authorization_url,
            state_cookie_value=sign_cookie_value(
                self.settings.secret_key or "", "oidc_state", state
            ),
        )

    def handle_callback(
        self,
        *,
        code: str | None,
        state: str | None,
        state_cookie: str | None,
        ip_address: str | None,
        request_id: str | None,
    ) -> OidcCallbackResult:
        ctx = ServiceContext(actor_id=None, request_id=request_id, ip_address=ip_address)
        try:
            return self._handle_callback(
                code=code,
                state=state,
                state_cookie=state_cookie,
                ctx=ctx,
            )
        except OidcFlowError as exc:
            self._record_failure(ctx, exc.code)
            raise

    def _consume_state(self, state: str, state_cookie: str | None) -> _StoredState:
        if not state or not state_cookie:
            raise OidcFlowError("oidc_state_invalid", "OIDC state is missing")
        cookie_state = unsign_cookie_value(
            self.settings.secret_key or "", "oidc_state", state_cookie
        )
        if not cookie_state or not secrets.compare_digest(cookie_state, state):
            raise OidcFlowError("oidc_state_invalid", "OIDC state does not match")

        def operation(session) -> _StoredState:  # type: ignore[no-untyped-def]
            row = session.scalar(select(OidcState).where(OidcState.state_hash == sha256_hex(state)))
            if row is None:
                raise OidcFlowError("oidc_state_invalid", "OIDC state is unknown or used")
            if row.expires_at <= datetime.now(UTC):
                session.delete(row)
                raise OidcFlowError("oidc_state_expired", "OIDC state has expired")
            stored = _StoredState(
                nonce=row.nonce,
                code_verifier=row.code_verifier,
                redirect_uri=row.redirect_uri,
            )
            session.delete(row)
            return stored

        return self.db.run_write(operation)

    def _exchange_code(
        self,
        discovery: dict[str, Any],
        code: str,
        code_verifier: str,
        redirect_uri: str,
    ) -> dict[str, Any]:
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }
        auth = None
        if self.settings.oidc_token_auth_method == "client_secret_post":
            data["client_id"] = self.settings.oidc_client_id or ""
            data["client_secret"] = self.settings.oidc_client_secret or ""
        else:
            auth = (
                self.settings.oidc_client_id or "",
                self.settings.oidc_client_secret or "",
            )
        try:
            response = httpx.post(
                str(discovery["token_endpoint"]),
                data=data,
                auth=auth,
                timeout=10.0,
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            token_response = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise OidcFlowError(
                "oidc_token_exchange_failed", "Token exchange with the identity provider failed"
            ) from exc
        if not isinstance(token_response, dict) or not token_response.get("id_token"):
            raise OidcFlowError(
                "oidc_token_exchange_failed", "Identity provider did not return an ID token"
            )
        return token_response

    def _verify_id_token(
        self,
        discovery: dict[str, Any],
        id_token: str,
        expected_nonce: str,
    ) -> dict[str, Any]:
        advertised = discovery.get("id_token_signing_alg_values_supported") or ["RS256"]
        algorithms = [
            algorithm for algorithm in advertised if algorithm in _ALLOWED_ID_TOKEN_ALGORITHMS
        ]
        if not algorithms:
            raise OidcFlowError(
                "oidc_invalid_token", "Identity provider uses unsupported signing algorithms"
            )
        try:
            signing_key = self._jwk_client_for(discovery).get_signing_key_from_jwt(id_token)
            claims = jwt.decode(
                id_token,
                signing_key.key,
                algorithms=algorithms,
                audience=self.settings.oidc_client_id,
                issuer=(self.settings.oidc_issuer_url or "").rstrip("/"),
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
                leeway=30,
            )
        except (jwt.PyJWTError, jwt.PyJWKClientError, ValueError) as exc:
            raise OidcFlowError("oidc_invalid_token", "ID token validation failed") from exc
        nonce = claims.get("nonce")
        if not isinstance(nonce, str) or not secrets.compare_digest(nonce, expected_nonce):
            raise OidcFlowError("oidc_nonce_invalid", "ID token nonce validation failed")
        azp = claims.get("azp")
        if azp is not None and azp != self.settings.oidc_client_id:
            raise OidcFlowError("oidc_invalid_token", "ID token authorized party mismatch")
        return claims

    def _handle_callback(
        self,
        *,
        code: str | None,
        state: str | None,
        state_cookie: str | None,
        ctx: ServiceContext,
    ) -> OidcCallbackResult:
        self._require_enabled()
        if not code:
            raise OidcFlowError("oidc_authorization_failed", "Authorization code is missing")
        if not state:
            raise OidcFlowError("oidc_state_invalid", "OIDC state is missing")
        stored = self._consume_state(state, state_cookie)
        discovery = self._discover()
        token_response = self._exchange_code(
            discovery, code, stored.code_verifier, stored.redirect_uri
        )
        claims = self._verify_id_token(discovery, str(token_response["id_token"]), stored.nonce)
        issuer = (self.settings.oidc_issuer_url or "").rstrip("/")
        subject = str(claims.get("sub") or "")
        if not subject:
            raise OidcFlowError("oidc_invalid_token", "ID token subject is missing")
        raw_groups = claims.get(self.settings.oidc_group_claim)
        if isinstance(raw_groups, str):
            groups = [raw_groups]
        elif isinstance(raw_groups, list):
            groups = [str(group) for group in raw_groups]
        else:
            groups = []
        with self.db.session() as session:
            mappings = get_oidc_role_mappings(session)
        mapped_roles = sorted({mappings[group] for group in groups if group in mappings})
        if not mapped_roles:
            raise OidcFlowError(
                "oidc_unmapped_user",
                "No configured group-to-role mapping applies to this user",
            )
        username_hint = claims.get("preferred_username") or claims.get("email")
        display_name_hint = claims.get("name") or claims.get("preferred_username")
        email = claims.get("email")

        def operation(session) -> OidcCallbackResult:
            try:
                user = self.auth.find_or_create_oidc_user(
                    session,
                    issuer=issuer,
                    subject=subject,
                    username_hint=str(username_hint) if username_hint else None,
                    display_name_hint=str(display_name_hint) if display_name_hint else None,
                    email=str(email) if email else None,
                    role_names=mapped_roles,
                    ctx=ctx,
                )
            except ForbiddenError as exc:
                raise OidcFlowError(exc.code, exc.message) from exc
            issue = self.auth.issue_session(session, user, "oidc")
            record_audit(
                session,
                ServiceContext(
                    actor_id=user.id, request_id=ctx.request_id, ip_address=ctx.ip_address
                ),
                action="auth.oidc_login_success",
                target_type="user",
                target_id=user.id,
                summary="OIDC login succeeded",
                details={"issuer": issuer, "subject": subject, "roles": mapped_roles},
            )
            session.flush()
            return OidcCallbackResult(
                payload=LoginResult(
                    user=user_to_view(user),
                    csrf_token=issue.csrf_token,
                    auth_method="oidc",
                    expires_at=issue.expires_at,
                ),
                issue=issue,
            )

        return self.db.run_write(operation)

    def _record_failure(self, ctx: ServiceContext, code: str) -> None:
        def operation(session) -> None:  # type: ignore[no-untyped-def]
            record_audit(
                session,
                ctx,
                action="auth.oidc_login_failed",
                target_type="auth",
                result="failure",
                summary="OIDC login failed",
                details={"code": code},
            )

        try:
            self.db.run_write(operation)
        except Exception:
            # Audit failure must not replace the original authentication failure.
            pass

    def end_session_url(self) -> str | None:
        if not self.enabled:
            return None
        try:
            discovery = self._discover()
        except OidcFlowError:
            return None
        endpoint = discovery.get("end_session_endpoint")
        if not endpoint:
            return None
        params = {
            "client_id": self.settings.oidc_client_id or "",
            "post_logout_redirect_uri": self.settings.base_url + "/login",
        }
        return str(endpoint) + ("&" if "?" in str(endpoint) else "?") + urlencode(params)
