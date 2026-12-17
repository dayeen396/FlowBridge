"""Tests for the GitHub OAuth login/callback/session/logout flow (HTTP mocked)."""
from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import itsdangerous
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.config import DEFAULT_SECRET_KEY
from app.csrf import SESSION_COOKIE_NAME
from app.database import User, get_db
from app.main import app
from app.rate_limit import reset_rate_limiter


@pytest.fixture(autouse=True)
def oauth_env(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("GITHUB_REDIRECT_URI", "http://localhost:8000/api/auth/github/callback")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_STORAGE", "memory")
    reset_rate_limiter()
    yield
    reset_rate_limiter()


class _UserDB:
    def __init__(self, existing: User | None = None, *, fail_commit: bool = False):
        self.users: dict[object, User] = {}
        self.existing = existing
        if existing is not None:
            self.users[existing.id] = existing
        self.added: list[User] = []
        self.committed = False
        self.rolled_back = False
        self.fail_commit = fail_commit

    def scalar(self, _query):
        return self.existing

    def get(self, model, key):
        if model is User:
            return self.users.get(key)
        return None

    def add(self, record):
        self.added.append(record)

    def commit(self):
        if self.fail_commit:
            raise SQLAlchemyError("db unavailable")
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def refresh(self, record):
        if record.id is None:
            record.id = uuid4()
        self.users[record.id] = record


def _mock_github_http(monkeypatch, handler):
    original_client = httpx.Client

    def client_factory(**kwargs):
        return original_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.main.httpx.Client", client_factory)


def _start_login(client: TestClient) -> str:
    login_resp = client.get("/api/auth/github/login", follow_redirects=False)
    assert login_resp.status_code == 302
    query = parse_qs(urlparse(login_resp.headers["location"]).query)
    return query["state"][0]


def test_github_oauth_creates_new_user_authenticates_and_logs_out(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL("https://github.com/login/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "gho_new_user_token"})
        if request.url == httpx.URL("https://api.github.com/user"):
            assert request.headers["Authorization"] == "Bearer gho_new_user_token"
            return httpx.Response(
                200,
                json={
                    "id": 1001,
                    "login": "octocat",
                    "name": "The Octocat",
                    "email": "octo@example.com",
                    "avatar_url": "https://avatars.example.com/1001",
                },
            )
        raise AssertionError(f"Unexpected URL: {request.url}")

    _mock_github_http(monkeypatch, handler)
    db = _UserDB()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        state = _start_login(client)

        cb = client.get(
            "/api/auth/github/callback",
            params={"code": "valid-code", "state": state},
            follow_redirects=False,
        )
        assert cb.status_code == 303
        assert cb.headers["location"] == "http://localhost:5173"
        assert len(db.added) == 1
        assert db.added[0].github_id == 1001
        assert db.committed is True

        me_resp = client.get("/api/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["login"] == "octocat"
        assert me_resp.json()["github_id"] == 1001

        logout_resp = client.post("/api/auth/logout", headers={"Origin": "http://localhost:5173"})
        assert logout_resp.status_code == 204

        after_logout = client.get("/api/me")
        assert after_logout.status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_github_oauth_updates_existing_user_profile(monkeypatch):
    existing = User(
        id=uuid4(),
        github_id=2002,
        login="old-login",
        name="Old Name",
        email="old@example.com",
        avatar_url="https://avatars.example.com/old",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": "gho_existing_token"})
        return httpx.Response(
            200,
            json={
                "id": 2002,
                "login": "new-login",
                "name": "New Name",
                "email": "new@example.com",
                "avatar_url": "https://avatars.example.com/new",
            },
        )

    _mock_github_http(monkeypatch, handler)
    db = _UserDB(existing=existing)
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        state = _start_login(client)
        cb = client.get(
            "/api/auth/github/callback",
            params={"code": "ok", "state": state},
            follow_redirects=False,
        )
        assert cb.status_code == 303
        assert db.added == []
        assert existing.login == "new-login"
        assert existing.name == "New Name"
        assert existing.email == "new@example.com"
        assert existing.avatar_url == "https://avatars.example.com/new"

        me_resp = client.get("/api/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["id"] == str(existing.id)
        assert me_resp.json()["login"] == "new-login"
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"code": "only-code"},
        {"state": "only-state"},
    ],
)
def test_github_callback_rejects_missing_code_or_state(params):
    response = TestClient(app).get("/api/auth/github/callback", params=params)
    assert response.status_code == 400
    assert "authorization code and state" in response.json()["error"]["message"]


def test_github_callback_rejects_bad_or_missing_session_state():
    client = TestClient(app)
    no_session = client.get("/api/auth/github/callback", params={"code": "c", "state": "s"})
    assert no_session.status_code == 400
    assert no_session.json()["error"]["message"] == "OAuth state validation failed"

    _start_login(client)
    mismatch = client.get("/api/auth/github/callback", params={"code": "c", "state": "wrong"})
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["message"] == "OAuth state validation failed"


@pytest.mark.parametrize("failure_mode", ["token_500", "token_connect", "profile_500", "missing_token"])
def test_github_callback_handles_github_http_errors(monkeypatch, failure_mode):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            if failure_mode == "token_500":
                return httpx.Response(500, text="github error")
            if failure_mode == "token_connect":
                raise httpx.ConnectError("network failure")
            if failure_mode == "missing_token":
                return httpx.Response(200, json={"error": "bad_verification_code"})
            return httpx.Response(200, json={"access_token": "tok"})
        if failure_mode == "profile_500":
            return httpx.Response(502, text="bad gateway")
        return httpx.Response(200, json={"id": 1, "login": "ok"})

    _mock_github_http(monkeypatch, handler)
    db = _UserDB()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        state = _start_login(client)
        cb = client.get("/api/auth/github/callback", params={"code": "c", "state": state})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert cb.status_code == 502
    assert cb.json()["error"]["code"] == "OAUTH_ERROR"


@pytest.mark.parametrize(
    "case",
    ["token_bad_json", "profile_bad_json", "profile_missing_login", "profile_bool_id"],
)
def test_github_callback_rejects_invalid_json_and_invalid_profile(monkeypatch, case):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            if case == "token_bad_json":
                return httpx.Response(200, content=b"not-json")
            return httpx.Response(200, json={"access_token": "tok"})
        if case == "profile_bad_json":
            return httpx.Response(200, content=b"<html>oops</html>")
        if case == "profile_missing_login":
            return httpx.Response(200, json={"id": 42})
        return httpx.Response(200, json={"id": True, "login": "bool-id"})

    _mock_github_http(monkeypatch, handler)
    db = _UserDB()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        state = _start_login(client)
        cb = client.get("/api/auth/github/callback", params={"code": "c", "state": state})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert cb.status_code == 502
    assert cb.json()["error"]["code"] == "OAUTH_ERROR"


def test_github_callback_returns_503_when_database_commit_fails(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(200, json={"id": 77, "login": "db-fail"})

    _mock_github_http(monkeypatch, handler)
    db = _UserDB(fail_commit=True)
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        state = _start_login(client)
        cb = client.get("/api/auth/github/callback", params={"code": "c", "state": state})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert cb.status_code == 503
    assert db.rolled_back is True


def test_session_cookie_with_invalid_or_unknown_user_id_returns_401():
    def _cookie(data: dict) -> str:
        payload = base64.b64encode(json.dumps(data).encode())
        return itsdangerous.TimestampSigner(DEFAULT_SECRET_KEY).sign(payload).decode()

    db = _UserDB()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        bad_uuid = client.get("/api/me", headers={"Cookie": f"{SESSION_COOKIE_NAME}={_cookie({'user_id': 'not-a-uuid'})}"})
        missing_user = client.get("/api/me", headers={"Cookie": f"{SESSION_COOKIE_NAME}={_cookie({'user_id': str(uuid4())})}"})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert bad_uuid.status_code == 401
    assert missing_user.status_code == 401
