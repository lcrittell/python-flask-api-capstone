from app import create_app
from config import TestConfig
from db import db
from tests.conftest import bearer


def test_register_and_login(client):
    resp = client.post("/register", json={"username": "alice", "password": "correct-horse"})
    assert resp.status_code == 201

    resp = client.post("/register", json={"username": "alice", "password": "correct-horse"})
    assert resp.status_code == 409

    resp = client.post("/login", json={"username": "alice", "password": "correct-horse"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["access_token"] and body["refresh_token"]


def test_register_rejects_weak_password(client):
    resp = client.post("/register", json={"username": "bob", "password": "short"})
    assert resp.status_code == 422


def test_login_with_bad_password(client, user_tokens):
    resp = client.post("/login", json={"username": "operator", "password": "wrong"})
    assert resp.status_code == 401


def test_protected_endpoint_requires_token(client):
    resp = client.get("/asset")
    assert resp.status_code == 401
    assert resp.get_json()["error"] == "authorization_required"


def test_me_reports_role(client, auth, admin_auth):
    assert client.get("/me", headers=auth).get_json()["is_admin"] is False
    assert client.get("/me", headers=admin_auth).get_json()["is_admin"] is True


def test_logout_revokes_access_token(client, auth):
    assert client.post("/logout", headers=auth).status_code == 200
    resp = client.get("/environment", headers=auth)
    assert resp.status_code == 401
    assert resp.get_json()["error"] == "token_revoked"


def test_refresh_rotates_tokens(client, user_tokens):
    refresh = bearer(user_tokens["refresh_token"])
    resp = client.post("/refresh", headers=refresh)
    assert resp.status_code == 200
    new = resp.get_json()

    # Old refresh token is single-use.
    assert client.post("/refresh", headers=refresh).status_code == 401
    # New access token works but is not fresh.
    assert client.get("/environment", headers=bearer(new["access_token"])).status_code == 200


def test_non_fresh_token_cannot_create_asset(client, user_tokens, environment):
    new = client.post("/refresh", headers=bearer(user_tokens["refresh_token"])).get_json()
    resp = client.post(
        "/asset",
        json={"hostname": "x", "ip_address": "10.0.0.1", "environment_id": environment["id"]},
        headers=bearer(new["access_token"]),
    )
    assert resp.status_code == 401
    assert resp.get_json()["error"] == "fresh_token_required"


def test_user_admin_endpoints_require_admin(client, auth, admin_auth):
    assert client.get("/user", headers=auth).status_code == 403
    assert client.get("/user", headers=admin_auth).status_code == 200
    assert client.delete("/user/1", headers=auth).status_code == 403


def test_login_is_rate_limited():
    class LimitedConfig(TestConfig):
        AUTH_RATE_LIMIT = "3 per minute"

    app = create_app(LimitedConfig)
    with app.app_context():
        db.create_all()
        client = app.test_client()
        codes = [
            client.post("/login", json={"username": "x", "password": "y"}).status_code
            for _ in range(4)
        ]
        db.drop_all()
    assert codes[:3] == [401, 401, 401]
    assert codes[3] == 429
