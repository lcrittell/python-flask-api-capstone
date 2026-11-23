import pytest
from passlib.hash import pbkdf2_sha256

from app import create_app
from config import TestConfig
from db import db
from models import UserModel


class _Config(TestConfig):
    AUTH_RATE_LIMIT = "1000 per minute"


@pytest.fixture
def app():
    app = create_app(_Config)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _make_user(username, password, is_admin=False):
    user = UserModel(
        username=username, password=pbkdf2_sha256.hash(password), is_admin=is_admin
    )
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, username, password):
    resp = client.post("/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


@pytest.fixture
def user_tokens(app, client):
    _make_user("operator", "operator-pass")
    return _login(client, "operator", "operator-pass")


@pytest.fixture
def admin_tokens(app, client):
    _make_user("admin", "admin-pass-123", is_admin=True)
    return _login(client, "admin", "admin-pass-123")


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth(user_tokens):
    return bearer(user_tokens["access_token"])


@pytest.fixture
def admin_auth(admin_tokens):
    return bearer(admin_tokens["access_token"])


@pytest.fixture
def environment(client, auth):
    resp = client.post("/environment", json={"name": "staging", "region": "eu-west-1"}, headers=auth)
    assert resp.status_code == 201
    return resp.get_json()


@pytest.fixture
def asset(client, auth, environment):
    resp = client.post(
        "/asset",
        json={
            "hostname": "web-01.staging.internal",
            "ip_address": "10.1.0.5",
            "port": 443,
            "os": "ubuntu-24.04",
            "environment_id": environment["id"],
        },
        headers=auth,
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()
