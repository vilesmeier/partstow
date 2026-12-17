from __future__ import annotations

from contextlib import contextmanager

from fastapi.testclient import TestClient


def login(client: TestClient, username: str, password: str) -> dict:
    response = client.post(
        "/api/v1/auth/local/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["X-CSRF-Token"] = body["csrf_token"]
    return body


def create_local_user(
    admin_client: TestClient, username: str, role: str, password: str = "User-password-123"
) -> dict:
    response = admin_client.post(
        "/api/v1/users",
        json={
            "username": username,
            "display_name": username.title(),
            "password": password,
            "role": role,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


@contextmanager
def logged_in_client(app, username: str, password: str):
    with TestClient(app) as client:
        login(client, username, password)
        yield client


def test_unauthenticated_requests_are_rejected(client: TestClient):
    response = client.get("/api/v1/parts")
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "invalid_session"
    assert body["request_id"]


def test_login_me_csrf_and_logout(app, admin_credentials):
    with TestClient(app) as client:
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 401
        response = client.post(
            "/api/v1/auth/local/login",
            json={
                "username": admin_credentials.username,
                "password": admin_credentials.password,
            },
        )
        assert response.status_code == 200
        set_cookie = " ".join(response.headers.get_list("set-cookie"))
        assert "HttpOnly" in set_cookie
        assert "SameSite=lax" in set_cookie or "samesite=lax" in set_cookie
        body = response.json()
        client.headers.pop("X-CSRF-Token", None)
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["roles"] == ["Admin"]
        assert "system.admin" in me.json()["user"]["permissions"]
        no_csrf = client.post("/api/v1/categories", json={"code": "CSRF", "name": "CSRF"})
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "csrf_failed"
        client.headers["X-CSRF-Token"] = body["csrf_token"]
        ok = client.post("/api/v1/categories", json={"code": "CSRF", "name": "CSRF"})
        assert ok.status_code == 201
        logout = client.post("/api/v1/auth/logout")
        assert logout.status_code == 200
        assert logout.json()["logout_url"] is None
        assert client.get("/api/v1/auth/me").status_code == 401


def test_role_permission_matrix(auth_client: TestClient, app):
    auth_client.post("/api/v1/categories", json={"code": "MASTER", "name": "Master"})
    create_local_user(auth_client, "viewer1", "Viewer")
    create_local_user(auth_client, "operator1", "Operator")
    create_local_user(auth_client, "editor1", "Editor")

    with logged_in_client(app, "viewer1", "User-password-123") as viewer:
        assert viewer.get("/api/v1/parts").status_code == 200
        assert (
            viewer.post("/api/v1/categories", json={"code": "V1", "name": "V1"}).status_code == 403
        )
        assert viewer.post("/api/v1/inventory/receive", json={}).status_code == 403

    with logged_in_client(app, "operator1", "User-password-123") as operator:
        assert (
            operator.post("/api/v1/categories", json={"code": "O1", "name": "O1"}).status_code
            == 403
        )
        receive = operator.post(
            "/api/v1/inventory/receive",
            json={
                "part_id": "missing",
                "location_id": "missing",
                "lot_code": "L",
                "quantity": "1",
            },
        )
        assert receive.status_code == 404
        assert (
            operator.post(
                "/api/v1/parts",
                json={
                    "name": "X",
                    "category_id": "missing",
                    "base_unit": "pcs",
                },
            ).status_code
            == 403
        )

    with logged_in_client(app, "editor1", "User-password-123") as editor:
        assert (
            editor.post("/api/v1/categories", json={"code": "E1", "name": "E1"}).status_code == 201
        )
        assert editor.get("/api/v1/settings").status_code == 403
        assert (
            editor.post(
                "/api/v1/users",
                json={
                    "username": "newuser",
                    "display_name": "New User",
                    "password": "User-password-123",
                    "role": "Viewer",
                },
            ).status_code
            == 403
        )


def test_disabled_user_cannot_login_or_keep_session(auth_client: TestClient, app):
    user = create_local_user(auth_client, "disabled1", "Editor")
    with TestClient(app) as user_client:
        login(user_client, "disabled1", "User-password-123")
        assert user_client.get("/api/v1/auth/me").status_code == 200
        disable = auth_client.patch(f"/api/v1/users/{user['id']}", json={"status": "disabled"})
        assert disable.status_code == 200, disable.text
        assert user_client.get("/api/v1/auth/me").status_code == 401
        relogin = user_client.post(
            "/api/v1/auth/local/login",
            json={"username": "disabled1", "password": "User-password-123"},
        )
        assert relogin.status_code == 403
        assert relogin.json()["code"] == "account_disabled"


def test_last_admin_self_disable_is_rejected(auth_client: TestClient):
    response = auth_client.patch(
        f"/api/v1/users/{auth_client.get('/api/v1/auth/me').json()['user']['id']}",
        json={"status": "disabled"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "cannot_disable_self"


def test_login_throttle_returns_429(app, admin_credentials):
    with TestClient(app) as client:
        for _ in range(5):
            response = client.post(
                "/api/v1/auth/local/login",
                json={
                    "username": admin_credentials.username,
                    "password": "wrong-password",
                },
            )
            assert response.status_code == 401
        blocked = client.post(
            "/api/v1/auth/local/login",
            json={
                "username": admin_credentials.username,
                "password": "wrong-password",
            },
        )
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After")
        assert blocked.json()["code"] == "too_many_requests"


def test_user_validation_and_audit_do_not_store_secrets(auth_client: TestClient):
    short = auth_client.post(
        "/api/v1/users",
        json={
            "username": "shortpw",
            "display_name": "Short",
            "password": "short",
            "role": "Viewer",
        },
    )
    assert short.status_code == 422
    created = create_local_user(auth_client, "audited1", "Viewer")
    duplicate = auth_client.post(
        "/api/v1/users",
        json={
            "username": "audited1",
            "display_name": "Duplicate",
            "password": "User-password-123",
            "role": "Viewer",
        },
    )
    assert duplicate.status_code == 409
    logs = auth_client.get("/api/v1/audit-logs", params={"page_size": 100})
    assert logs.status_code == 200, logs.text
    serialized = logs.text
    assert "Admin-password-123" not in serialized
    assert "User-password-123" not in serialized
    assert "csrf" not in serialized.lower()
    assert created["username"] == "audited1"


def test_password_change_revokes_other_sessions(auth_client: TestClient, app):
    with TestClient(app) as other:
        login(other, "admin", "Admin-password-123")
        changed = auth_client.post(
            "/api/v1/auth/password",
            json={
                "current_password": "Admin-password-123",
                "new_password": "Admin-password-456",
            },
        )
        assert changed.status_code == 204, changed.text
        assert other.get("/api/v1/auth/me").status_code == 401
        assert auth_client.get("/api/v1/auth/me").status_code == 200
