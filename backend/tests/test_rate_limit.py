"""Tests for per-IP rate limiting on auth, run, and webhook endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.database import User, WorkflowRecord, get_db
from app.main import app, get_current_user
from app.rate_limit import (
    RateLimiter,
    parse_rate_limit,
    reset_rate_limiter,
)


@pytest.fixture(autouse=True)
def clean_rate_limiter(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_STORAGE", "memory")
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("FLOWBRIDGE_TRUST_PROXY_HEADERS", "false")
    reset_rate_limiter()
    yield
    reset_rate_limiter()


def test_parse_rate_limit_supports_units_multipliers_disable_and_fallback():
    rule = parse_rate_limit("30/minute", "60/minute")
    assert rule is not None and rule.limit == 30 and rule.window_seconds == 60

    custom = parse_rate_limit("5/15s", "60/minute")
    assert custom is not None and custom.limit == 5 and custom.window_seconds == 15

    assert parse_rate_limit("off", "60/minute") is None
    assert parse_rate_limit("0", "60/minute") is None

    fallback = parse_rate_limit("not-a-valid-spec", "25/minute")
    assert fallback is not None and fallback.limit == 25 and fallback.window_seconds == 60


def test_auth_login_rate_limit_returns_429_with_clear_body(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_AUTH_LOGIN", "2/minute")
    monkeypatch.setenv("GITHUB_CLIENT_ID", "cid")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "csecret")
    client = TestClient(app)

    assert client.get("/api/auth/github/login", follow_redirects=False).status_code == 302
    assert client.get("/api/auth/github/login", follow_redirects=False).status_code == 302

    blocked = client.get("/api/auth/github/login", follow_redirects=False)
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert "2 requests" in body["error"]["message"]
    assert int(blocked.headers["retry-after"]) >= 1
    assert blocked.headers["x-ratelimit-limit"] == "2"
    assert blocked.headers["x-ratelimit-remaining"] == "0"


def test_auth_callback_rate_limit_returns_429(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_AUTH_CALLBACK", "2/minute")
    client = TestClient(app)

    assert client.get("/api/auth/github/callback").status_code == 400
    assert client.get("/api/auth/github/callback").status_code == 400

    blocked = client.get("/api/auth/github/callback")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_workflow_run_rate_limit_returns_429(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_WORKFLOW_RUN", "2/minute")
    user = User(id=uuid4(), github_id=1, login="alice")
    now = datetime.now(timezone.utc)
    workflow = WorkflowRecord(
        id=uuid4(),
        user_id=user.id,
        name="Run Demo",
        description="",
        definition={
            "schema_version": 1,
            "name": "Run Demo",
            "description": "",
            "nodes": [{"id": "start", "type": "manual_trigger", "name": "Start"}],
            "edges": [],
        },
        schema_version=1,
        version=1,
        is_active=True,
        webhook_token="tok",
        created_at=now,
        updated_at=now,
    )

    class FakeDB:
        def scalar(self, _query):
            return workflow

        def add(self, record):
            record.id = uuid4()

        def commit(self):
            pass

        def refresh(self, _record):
            pass

    monkeypatch.setattr("app.main.celery_app.send_task", lambda *_a, **_kw: None)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield FakeDB())
    try:
        client = TestClient(app)
        assert client.post(f"/api/workflows/{workflow.id}/run", json={}).status_code == 202
        assert client.post(f"/api/workflows/{workflow.id}/run", json={}).status_code == 202
        blocked = client.post(f"/api/workflows/{workflow.id}/run", json={})
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_webhook_rate_limit_enforces_per_ip_and_honors_proxy_header_setting(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_WEBHOOK", "2/minute")

    class EmptyDB:
        def scalar(self, _query):
            return None

    app.dependency_overrides[get_db] = lambda: (yield EmptyDB())
    try:
        client = TestClient(app)
        # With FLOWBRIDGE_TRUST_PROXY_HEADERS=false, forged X-Forwarded-For cannot bypass the limit.
        assert client.post("/api/hooks/missing", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 404
        assert client.post("/api/hooks/missing", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 404
        blocked = client.post("/api/hooks/missing", headers={"X-Forwarded-For": "3.3.3.3"})
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMITED"

        # With FLOWBRIDGE_TRUST_PROXY_HEADERS=true, limits are isolated per forwarded IP.
        reset_rate_limiter()
        monkeypatch.setenv("FLOWBRIDGE_TRUST_PROXY_HEADERS", "true")
        assert client.post("/api/hooks/missing", headers={"X-Forwarded-For": "203.0.113.10, 10.0.0.1"}).status_code == 404
        assert client.post("/api/hooks/missing", headers={"X-Forwarded-For": "203.0.113.10"}).status_code == 404
        assert client.post("/api/hooks/missing", headers={"X-Forwarded-For": "203.0.113.10"}).status_code == 429
        assert client.post("/api/hooks/missing", headers={"X-Forwarded-For": "203.0.113.20"}).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_rate_limit_can_be_disabled_globally_or_per_endpoint(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_AUTH_CALLBACK", "1/minute")
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_ENABLED", "false")
    client = TestClient(app)

    assert client.get("/api/auth/github/callback").status_code == 400
    assert client.get("/api/auth/github/callback").status_code == 400

    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_AUTH_CALLBACK", "off")
    assert client.get("/api/auth/github/callback").status_code == 400
    assert client.get("/api/auth/github/callback").status_code == 400


def test_rate_limiter_resets_after_window_and_supports_redis_with_fallback(monkeypatch):
    now = [1000.0]
    rl = RateLimiter(clock=lambda: now[0])
    rule = parse_rate_limit("2/10s", "2/10s")
    assert rule is not None

    assert rl.check("webhook", "1.2.3.4", rule).allowed is True
    assert rl.check("webhook", "1.2.3.4", rule).allowed is True
    assert rl.check("webhook", "1.2.3.4", rule).allowed is False

    now[0] += 10.1
    assert rl.check("webhook", "1.2.3.4", rule).allowed is True

    # Exercise Redis path and fallback when Redis errors out.
    counts: dict[str, int] = {}

    class FakeRedis:
        def __init__(self, fail: bool = False):
            self.fail = fail

        def eval(self, _script, _numkeys, key, _ttl):
            if self.fail:
                raise ConnectionError("redis down")
            counts[key] = counts.get(key, 0) + 1
            return counts[key]

    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_STORAGE", "auto")
    monkeypatch.setenv("REDIS_URL", "redis://fake:6379/0")
    rl._redis_client = FakeRedis(fail=False)
    rl._redis_url_cached = "redis://fake:6379/0"

    assert rl.check("auth_login", "9.9.9.9", rule).allowed is True
    assert rl.check("auth_login", "9.9.9.9", rule).allowed is True
    assert rl.check("auth_login", "9.9.9.9", rule).allowed is False

    # Redis failure transparently falls back to in-memory limiter.
    rl._redis_client = FakeRedis(fail=True)
    assert rl.check("auth_login", "8.8.8.8", rule).allowed is True
