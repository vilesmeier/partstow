from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import Database
from app.main import create_app
from app.models import AppSetting, User, UserIdentity


def _b64url_uint(value: int) -> str:
    length = max(1, (value.bit_length() + 7) // 8)
    return base64.urlsafe_b64encode(value.to_bytes(length, "big")).rstrip(b"=").decode()


class FakeIdp:
    def __init__(self) -> None:
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.other_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        numbers = self.private_key.public_key().public_numbers()
        self.jwks = {
            "keys": [
                {
                    "kty": "RSA",
                    "kid": "test-key",
                    "use": "sig",
                    "alg": "RS256",
                    "n": _b64url_uint(numbers.n),
                    "e": _b64url_uint(numbers.e),
                }
            ]
        }
        self.nonce = ""
        self.subject = "subject-1"
        self.username = "oidcuser"
        self.groups: list[str] = ["engineers"]
        self.claim_overrides: dict = {}
        self.expected_challenge: str | None = None
        self.use_wrong_signing_key = False
        self.token_requests = 0
        idp = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                return

            def _json(self, status: int, payload: dict) -> None:
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                if parsed.path == "/.well-known/openid-configuration":
                    self._json(
                        200,
                        {
                            "issuer": idp.issuer,
                            "authorization_endpoint": idp.issuer + "/authorize",
                            "token_endpoint": idp.issuer + "/token",
                            "jwks_uri": idp.issuer + "/jwks",
                            "end_session_endpoint": idp.issuer + "/logout",
                            "id_token_signing_alg_values_supported": ["RS256"],
                            "response_types_supported": ["code"],
                            "subject_types_supported": ["public"],
                        },
                    )
                elif parsed.path == "/jwks":
                    self._json(200, idp.jwks)
                else:
                    self._json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                if parsed.path != "/token":
                    self._json(404, {"error": "not_found"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                form = parse_qs(self.rfile.read(length).decode())
                verifier = (form.get("code_verifier") or [""])[0]
                challenge = (
                    base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                    .rstrip(b"=")
                    .decode()
                )
                if idp.expected_challenge and challenge != idp.expected_challenge:
                    self._json(400, {"error": "invalid_grant"})
                    return
                idp.token_requests += 1
                now = int(time.time())
                claims = {
                    "iss": idp.issuer,
                    "aud": idp.client_id,
                    "sub": idp.subject,
                    "iat": now,
                    "exp": now + 300,
                    "nonce": idp.nonce,
                    "preferred_username": idp.username,
                    "name": "OIDC Test User",
                    "email": "oidc@example.com",
                    "groups": idp.groups,
                }
                claims.update(idp.claim_overrides)
                signing_key = (
                    idp.other_private_key if idp.use_wrong_signing_key else idp.private_key
                )
                token = jwt.encode(
                    claims, signing_key, algorithm="RS256", headers={"kid": "test-key"}
                )
                self._json(
                    200,
                    {
                        "id_token": token,
                        "access_token": "not-used",
                        "token_type": "Bearer",
                        "expires_in": 300,
                    },
                )

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.issuer = f"http://127.0.0.1:{self.port}"
        self.client_id = "partstow-test"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> None:
        if not self.thread.is_alive() and not self.thread.ident:
            self.thread.start()

    def stop(self) -> None:
        if self.thread.is_alive():
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)


@pytest.fixture()
def fake_idp():
    idp = FakeIdp()
    idp.start()
    try:
        yield idp
    finally:
        idp.stop()


def oidc_settings(db: Database, idp: FakeIdp) -> Settings:
    base = db.settings.model_dump()
    base.update(
        {
            "oidc_enabled": True,
            "oidc_issuer_url": idp.issuer,
            "oidc_client_id": idp.client_id,
            "oidc_client_secret": "client-secret",
            "oidc_group_claim": "groups",
        }
    )
    return Settings(_env_file=None, **base)


def set_role_mapping(db: Database, mapping: dict[str, str]) -> None:
    with db.session() as session:
        row = session.get(AppSetting, "oidc_group_role_mappings")
        if row is None:
            session.add(AppSetting(key="oidc_group_role_mappings", value_json=mapping))
        else:
            row.value_json = mapping
        session.commit()


def start_oidc(client: TestClient, idp: FakeIdp) -> tuple[str, str]:
    response = client.get("/api/v1/auth/oidc/start", follow_redirects=False)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(idp.issuer + "/authorize?")
    query = parse_qs(urlparse(location).query)
    idp.nonce = query["nonce"][0]
    idp.expected_challenge = query["code_challenge"][0]
    return query["state"][0], location


def test_oidc_login_identity_mapping_and_logout(db: Database, fake_idp: FakeIdp):
    set_role_mapping(db, {"engineers": "Editor"})
    settings = oidc_settings(db, fake_idp)
    with TestClient(create_app(settings)) as client:
        state, location = start_oidc(client, fake_idp)
        query = parse_qs(urlparse(location).query)
        assert query["client_id"][0] == fake_idp.client_id
        assert query["code_challenge_method"][0] == "S256"
        assert query["redirect_uri"][0] == "http://testserver/api/v1/auth/oidc/callback"
        assert "openid" in query["scope"][0]
        callback = client.get(
            "/api/v1/auth/oidc/callback",
            params={"code": "code-1", "state": state},
            follow_redirects=False,
        )
        assert callback.status_code == 302, callback.text
        assert callback.headers["location"] == "http://testserver/"
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200, me.text
        body = me.json()
        assert body["user"]["username"] == "oidcuser"
        assert body["user"]["roles"] == ["Editor"]
        assert body["user"]["is_oidc"] is True
        assert body["auth_method"] == "oidc"
        client.headers["X-CSRF-Token"] = body["csrf_token"]
        logout = client.post("/api/v1/auth/logout")
        assert logout.status_code == 200
        assert logout.json()["logout_url"].startswith(fake_idp.issuer + "/logout?")
        assert client.get("/api/v1/auth/me").status_code == 401
    with db.session() as session:
        users = session.query(User).all()
        assert len(users) == 1
        identity = session.query(UserIdentity).one()
        assert identity.issuer == fake_idp.issuer
        assert identity.subject == fake_idp.subject

    # A second login with the same issuer+subject reuses the same identity and user.
    with TestClient(create_app(settings)) as client:
        state, _ = start_oidc(client, fake_idp)
        callback = client.get(
            "/api/v1/auth/oidc/callback",
            params={"code": "code-2", "state": state},
            follow_redirects=False,
        )
        assert callback.status_code == 302
        assert callback.headers["location"] == "http://testserver/"
    with db.session() as session:
        assert session.query(User).count() == 1
        assert session.query(UserIdentity).count() == 1


def test_oidc_rejects_unmapped_user_and_invalid_issuer_nonce_state(db: Database, fake_idp: FakeIdp):
    set_role_mapping(db, {"engineers": "Editor"})

    def try_callback(
        *,
        groups: list[str] | None = None,
        overrides: dict | None = None,
        state_override: str | None = None,
        wrong_signing_key: bool = False,
    ) -> tuple[str, TestClient]:
        settings = oidc_settings(db, fake_idp)
        client = TestClient(create_app(settings))
        client.__enter__()
        state, _ = start_oidc(client, fake_idp)
        fake_idp.groups = groups if groups is not None else ["engineers"]
        fake_idp.claim_overrides = overrides or {}
        fake_idp.use_wrong_signing_key = wrong_signing_key
        callback = client.get(
            "/api/v1/auth/oidc/callback",
            params={
                "code": "code",
                "state": state_override if state_override is not None else state,
            },
            follow_redirects=False,
        )
        return callback.headers.get("location", ""), client

    location, client = try_callback(groups=["unmapped"])
    assert "oidc_error=oidc_unmapped_user" in location
    assert client.get("/api/v1/auth/me").status_code == 401
    client.__exit__(None, None, None)

    location, client = try_callback(overrides={"iss": "https://wrong-issuer.example"})
    assert "oidc_error=oidc_invalid_token" in location
    assert client.get("/api/v1/auth/me").status_code == 401
    client.__exit__(None, None, None)

    location, client = try_callback(overrides={"aud": "some-other-client"})
    assert "oidc_error=oidc_invalid_token" in location
    client.__exit__(None, None, None)

    location, client = try_callback(overrides={"exp": int(time.time()) - 3600})
    assert "oidc_error=oidc_invalid_token" in location
    client.__exit__(None, None, None)

    location, client = try_callback(wrong_signing_key=True)
    assert "oidc_error=oidc_invalid_token" in location
    client.__exit__(None, None, None)

    location, client = try_callback(overrides={"nonce": "wrong-nonce"})
    assert "oidc_error=oidc_nonce_invalid" in location
    client.__exit__(None, None, None)

    location, client = try_callback(state_override="wrong-state")
    assert "oidc_error=oidc_state_invalid" in location
    client.__exit__(None, None, None)


def test_oidc_disabled_start_is_not_found(auth_client: TestClient):
    response = auth_client.get("/api/v1/auth/oidc/start", follow_redirects=False)
    assert response.status_code == 404
    assert response.json()["code"] == "oidc_disabled"


def test_local_admin_still_logs_in_when_oidc_enabled(
    db: Database, fake_idp: FakeIdp, admin_credentials
):
    settings = oidc_settings(db, fake_idp)
    fake_idp.stop()
    with TestClient(create_app(settings)) as client:
        oidc_start = client.get("/api/v1/auth/oidc/start", follow_redirects=False)
        assert oidc_start.status_code == 404
        response = client.post(
            "/api/v1/auth/local/login",
            json={
                "username": admin_credentials.username,
                "password": admin_credentials.password,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["user"]["roles"] == ["Admin"]
