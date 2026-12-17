"""Tests for CSRF Origin/Referer protection on cookie-authenticated API mutations."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from uuid import uuid4

import itsdangerous
import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_SECRET_KEY
from app.csrf import SESSION_COOKIE_NAME, normalize_origin
from app.database import User, WorkflowRecord, get_db
from app.main import app, get_current_user

VALID_WORKFLOW = {
    "schema_version": 1,
    "name": "CSRF Demo",
    "description": "",
    "nodes": [{"id": "trigger", "type": "manual_trigger", "name": "Manual"}],
    "edges": [],
}


def _signed_session_cookie(user_id: str, secret: str = DEFAULT_SECRET_KEY) -> str:
    payload = base64.b64encode(json.dumps({"user_id": user_id}).encode())
    return itsdangerous.TimestampSigner(secret).sign(payload).decode()


def _workflow_record(user_id, *, trigger_type: str = "manual_trigger") -> WorkflowRecord:
    now = datetime.now(timezone.utc)
    node = (
        {"id": "hook", "type": "webhook", "name": "Webhook", "params": {"http_method": "POST"}}
        if trigger_type == "webhook"
        else {"id": "trigger", "type": "manual_trigger", "name": "Manual"}
    )
    return WorkflowRecord(
        id=uuid4(),
        user_id=user_id,
        name="Demo",
        description="",
        definition={
            "schema_version": 1,
            "name": "Demo",
            "description": "",
            "nodes": [node],
            "edges": [],
        },
        schema_version=1,
        version=1,
        is_active=True,
        webhook_token="public-hook-token",
        created_at=now,
        updated_at=now,
    )


def test_normalize_origin_handles_ports_paths_and_invalid_values():
    assert normalize_origin("http://localhost:5173/workflows/1") == ("http", "localhost", 5173)
    assert normalize_origin("https://app.example.com:443/") == ("https", "app.example.com", 443)
    assert normalize_origin("https://app.example.com") == ("https", "app.example.com", 443)
    assert normalize_origin("http://app.example.com:80") == ("http", "app.example.com", 80)
    assert normalize_origin("null") is None
    assert normalize_origin("javascript:alert(1)") is None
    assert normalize_origin("") is None


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/auth/logout", None),
        ("POST", "/api/workflows", VALID_WORKFLOW),
        ("PUT", f"/api/workflows/{uuid4()}", {**VALID_WORKFLOW, "version": 1}),
        ("PATCH", f"/api/workflows/{uuid4()}/active", {"is_active": False}),
        ("DELETE", f"/api/workflows/{uuid4()}", None),
    ],
)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://evil.example.com"},
        {"Origin": "http://localhost:9999"},
        {"Origin": "https://localhost:5173"},
        {"Origin": "null"},
        {"Referer": "https://evil.example.com/attack"},
        {"Origin": "https://evil.example.com", "Referer": "http://localhost:5173/app"},
    ],
)
def test_cookie_authenticated_mutations_reject_missing_or_mismatched_origin(
    monkeypatch, method, path, body, headers
):
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    monkeypatch.delenv("FLOWBRIDGE_ALLOWED_ORIGINS", raising=False)
    user = User(id=uuid4(), github_id=1, login="alice")
    cookie = _signed_session_cookie(str(user.id))

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).request(
            method,
            path,
            json=body,
            headers={**headers, "Cookie": f"{SESSION_COOKIE_NAME}={cookie}"},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"


def test_cookie_authenticated_mutations_allow_matching_origin_and_referer(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "https://app.example.com/")
    monkeypatch.delenv("FLOWBRIDGE_ALLOWED_ORIGINS", raising=False)
    user = User(id=uuid4(), github_id=1, login="alice")
    cookie = _signed_session_cookie(str(user.id))

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        client = TestClient(app)
        by_origin = client.post(
            "/api/auth/logout",
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Origin": "https://app.example.com",
            },
        )
        by_default_port = client.post(
            "/api/auth/logout",
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Origin": "https://app.example.com:443",
            },
        )
        by_referer = client.post(
            "/api/auth/logout",
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Referer": "https://app.example.com/workflows/123",
            },
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert by_origin.status_code == 204
    assert by_default_port.status_code == 204
    assert by_referer.status_code == 204


def test_allowed_origins_env_permits_additional_configured_frontend_origins(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "https://app.example.com")
    monkeypatch.setenv("FLOWBRIDGE_ALLOWED_ORIGINS", "https://preview.example.com, http://localhost:5173")
    user = User(id=uuid4(), github_id=1, login="alice")
    cookie = _signed_session_cookie(str(user.id))

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).post(
            "/api/auth/logout",
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Origin": "https://preview.example.com",
            },
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 204


def test_safe_get_requests_are_not_blocked_by_csrf_check(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    user = User(id=uuid4(), github_id=1, login="alice")
    cookie = _signed_session_cookie(str(user.id))

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).get(
            "/api/me",
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Origin": "https://other.example.com",
            },
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 200
    assert response.json()["login"] == "alice"


def test_public_webhook_endpoint_is_exempt_from_csrf_origin_check(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    record = _workflow_record(uuid4(), trigger_type="webhook")
    queued = []

    class FakeDB:
        def scalar(self, _query):
            return record

        def add(self, execution):
            execution.id = uuid4()

        def commit(self):
            pass

        def refresh(self, _execution):
            pass

    monkeypatch.setattr("app.main.celery_app.send_task", lambda name, args: queued.append((name, args)))
    app.dependency_overrides[get_db] = lambda: (yield FakeDB())
    try:
        cookie = _signed_session_cookie(str(record.user_id))
        response = TestClient(app).post(
            "/api/hooks/public-hook-token",
            json={"event": "order.created"},
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Origin": "https://third-party-webhook.example.com",
            },
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 202
    assert len(queued) == 1


def test_real_session_cookie_e2e_flow_requires_and_accepts_frontend_origin(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    user = User(id=uuid4(), github_id=999999999, login="e2e-bot", name="E2E Bot")
    cookie = _signed_session_cookie(str(user.id))
    now = datetime.now(timezone.utc)

    class FakeDB:
        def __init__(self):
            self.record = None

        def get(self, model, key):
            if model is User and key == user.id:
                return user
            return None

        def add(self, record):
            self.record = record

        def commit(self):
            pass

        def refresh(self, record):
            record.id = uuid4()
            record.version = 1
            record.is_active = True
            record.created_at = now
            record.updated_at = now

    db = FakeDB()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)
        missing_origin = client.post(
            "/api/workflows",
            json=VALID_WORKFLOW,
            headers={"Cookie": f"{SESSION_COOKIE_NAME}={cookie}"},
        )
        assert missing_origin.status_code == 403
        assert missing_origin.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"

        valid_origin = client.post(
            "/api/workflows",
            json=VALID_WORKFLOW,
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
                "Origin": "http://localhost:5173",
            },
        )
        assert valid_origin.status_code == 201
        assert valid_origin.json()["name"] == "CSRF Demo"
    finally:
        app.dependency_overrides.pop(get_db, None)
