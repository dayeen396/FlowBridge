"""Tests for execution retention cleanup task, beat schedule, and finished_at index."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.config import (
    DEFAULT_EXECUTION_RETENTION_DAYS,
    execution_retention_days,
    retention_batch_size,
    retention_cleanup_interval_seconds,
)
from app.database import ExecutionRecord
from app.worker import celery_app, cleanup_expired_executions


def test_execution_finished_at_index_and_migration_exist():
    indexes = {idx.name: idx for idx in ExecutionRecord.__table__.indexes}
    assert "idx_executions_finished_at" in indexes
    assert [col.name for col in indexes["idx_executions_finished_at"].columns] == ["finished_at"]

    migration_path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0003_execution_finished_at_index.py"
    )
    assert migration_path.exists()
    spec = importlib.util.spec_from_file_location("m0003", migration_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.down_revision == "0002_execution_created_at"

    executed_sql: list[str] = []
    module.op = SimpleNamespace(execute=lambda sql: executed_sql.append(sql))
    module.upgrade()
    module.downgrade()
    assert any("CREATE INDEX" in sql and "idx_executions_finished_at" in sql for sql in executed_sql)
    assert any("DROP INDEX" in sql and "idx_executions_finished_at" in sql for sql in executed_sql)


def test_celery_beat_schedule_registers_retention_cleanup_task():
    schedule = celery_app.conf.beat_schedule
    assert "cleanup-expired-executions" in schedule
    assert schedule["cleanup-expired-executions"]["task"] == "app.worker.cleanup_expired_executions"
    assert schedule["cleanup-expired-executions"]["schedule"] >= 60.0


def test_retention_config_defaults_and_env_overrides(monkeypatch):
    monkeypatch.delenv("FLOWBRIDGE_EXECUTION_RETENTION_DAYS", raising=False)
    monkeypatch.delenv("FLOWBRIDGE_RETENTION_CLEANUP_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("FLOWBRIDGE_RETENTION_BATCH_SIZE", raising=False)
    assert execution_retention_days() == DEFAULT_EXECUTION_RETENTION_DAYS == 30
    assert retention_cleanup_interval_seconds() == 86400.0
    assert retention_batch_size() == 500

    monkeypatch.setenv("FLOWBRIDGE_EXECUTION_RETENTION_DAYS", "14")
    monkeypatch.setenv("FLOWBRIDGE_RETENTION_CLEANUP_INTERVAL_SECONDS", "3600")
    monkeypatch.setenv("FLOWBRIDGE_RETENTION_BATCH_SIZE", "250")
    assert execution_retention_days() == 14
    assert retention_cleanup_interval_seconds() == 3600.0
    assert retention_batch_size() == 250

    monkeypatch.setenv("FLOWBRIDGE_EXECUTION_RETENTION_DAYS", "not-an-int")
    assert execution_retention_days() == DEFAULT_EXECUTION_RETENTION_DAYS


def test_cleanup_expired_executions_deletes_in_batches_and_filters_finished(monkeypatch):
    batch1 = [uuid4(), uuid4()]
    batch2 = [uuid4()]
    select_queries: list[str] = []
    delete_queries: list[str] = []
    commits = 0

    class _Scalars:
        def __init__(self, items):
            self._items = items

        def all(self):
            return self._items

    batches = [batch1, batch2]

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def scalars(self, query):
            select_queries.append(str(query))
            return _Scalars(batches.pop(0) if batches else [])

        def execute(self, stmt):
            sql = str(stmt)
            delete_queries.append(sql)
            if "node_runs" in sql:
                return SimpleNamespace(rowcount=3 if len(delete_queries) <= 2 else 1)
            return SimpleNamespace(rowcount=2 if len(delete_queries) <= 2 else 1)

        def commit(self):
            nonlocal commits
            commits += 1

    monkeypatch.setattr("app.worker.SessionLocal", lambda: FakeSession())
    monkeypatch.setenv("FLOWBRIDGE_EXECUTION_RETENTION_DAYS", "7")

    result = cleanup_expired_executions(batch_size=2)

    assert result == {"deleted_executions": 3, "deleted_node_runs": 4}
    assert commits == 2
    assert len(select_queries) == 2
    assert "finished_at" in select_queries[0]
    assert "status IN" in select_queries[0]
    assert any("DELETE FROM node_runs" in sql for sql in delete_queries)
    assert any("DELETE FROM executions" in sql for sql in delete_queries)


def test_cleanup_expired_executions_skips_when_disabled(monkeypatch):
    called = []
    monkeypatch.setattr("app.worker.SessionLocal", lambda: called.append(True))
    monkeypatch.setenv("FLOWBRIDGE_EXECUTION_RETENTION_DAYS", "0")

    result = cleanup_expired_executions()

    assert result == {"deleted_executions": 0, "deleted_node_runs": 0}
    assert called == []
