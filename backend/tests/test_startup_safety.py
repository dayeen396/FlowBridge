"""Tests for startup secret key safety and environment configuration."""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_SECRET_KEY, validate_secret_key
from app.main import app
from app.worker import _validate_worker_startup


@pytest.mark.parametrize(
    "secret_value",
    [
        None,
        "",
        "   ",
        DEFAULT_SECRET_KEY,
        "replace-with-a-strong-random-secret",
    ],
)
def test_production_refuses_missing_or_default_secret_key(monkeypatch, secret_value):
    monkeypatch.setenv("FLOWBRIDGE_ENV", "production")
    if secret_value is None:
        monkeypatch.delenv("FLOWBRIDGE_SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("FLOWBRIDGE_SECRET_KEY", secret_value)

    with pytest.raises(RuntimeError, match="FLOWBRIDGE_SECRET_KEY"):
        validate_secret_key()


def test_production_accepts_strong_secret_key_without_warning(monkeypatch, caplog):
    monkeypatch.setenv("FLOWBRIDGE_ENV", "production")
    monkeypatch.setenv("FLOWBRIDGE_SECRET_KEY", "a-strong-random-production-secret-key-1234567890")

    with caplog.at_level(logging.WARNING):
        result = validate_secret_key()

    assert result == "a-strong-random-production-secret-key-1234567890"
    assert not caplog.records


@pytest.mark.parametrize("env_value", [None, "development", "dev"])
def test_dev_logs_loud_warning_for_missing_or_default_secret_key(monkeypatch, caplog, env_value):
    if env_value is None:
        monkeypatch.delenv("FLOWBRIDGE_ENV", raising=False)
    else:
        monkeypatch.setenv("FLOWBRIDGE_ENV", env_value)
    monkeypatch.delenv("FLOWBRIDGE_SECRET_KEY", raising=False)

    with caplog.at_level(logging.WARNING):
        result = validate_secret_key()

    assert result == DEFAULT_SECRET_KEY
    assert any("FLOWBRIDGE_SECRET_KEY" in record.message for record in caplog.records)


def test_fastapi_lifespan_refuses_to_start_in_production_with_default_secret(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ENV", "production")
    monkeypatch.setenv("FLOWBRIDGE_SECRET_KEY", DEFAULT_SECRET_KEY)

    with pytest.raises(RuntimeError, match="FLOWBRIDGE_SECRET_KEY"):
        with TestClient(app):
            pass


def test_fastapi_lifespan_starts_in_production_with_strong_secret(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ENV", "production")
    monkeypatch.setenv("FLOWBRIDGE_SECRET_KEY", "strong-prod-secret-value-for-lifespan-test")

    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_worker_startup_hook_enforces_production_secret_safety(monkeypatch, caplog):
    monkeypatch.setenv("FLOWBRIDGE_ENV", "production")
    monkeypatch.delenv("FLOWBRIDGE_SECRET_KEY", raising=False)

    with pytest.raises(RuntimeError, match="FLOWBRIDGE_SECRET_KEY"):
        _validate_worker_startup()

    monkeypatch.setenv("FLOWBRIDGE_ENV", "development")
    with caplog.at_level(logging.WARNING):
        _validate_worker_startup()
    assert any("FLOWBRIDGE_SECRET_KEY" in record.message for record in caplog.records)
