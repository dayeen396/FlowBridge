"""Tests for execution cancellation across API, engine, and Celery worker."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.contracts import ExecutionStatus, NodeRunStatus, TriggerType
from app.database import ExecutionRecord, NodeRunRecord, User, get_db
from app.engine import WorkflowEngine
from app.main import app, get_current_user
from app.worker import run_execution


def _execution_record(user_id, *, status: str = "running") -> ExecutionRecord:
    now = datetime.now(timezone.utc)
    return ExecutionRecord(
        id=uuid4(),
        workflow_id=uuid4(),
        user_id=user_id,
        status=status,
        trigger_type=TriggerType.MANUAL.value,
        trigger_payload={"type": "manual", "data": {"x": 1}},
        definition_snapshot={
            "schema_version": 1,
            "name": "Cancel Demo",
            "description": "",
            "nodes": [
                {"id": "start", "type": "manual_trigger", "name": "Start"},
                {"id": "step1", "type": "data_processing", "name": "Step 1", "params": {"fields": {"a": 1}}},
                {"id": "step2", "type": "data_processing", "name": "Step 2", "params": {"fields": {"b": 2}}},
            ],
            "edges": [
                {"id": "e1", "source": "start", "target": "step1"},
                {"id": "e2", "source": "step1", "target": "step2"},
            ],
        },
        created_at=now,
        started_at=now if status != "queued" else None,
        finished_at=now if status in {"success", "failed", "cancelled"} else None,
    )


@pytest.mark.parametrize("initial_status", ["queued", "running"])
def test_cancel_execution_api_cancels_queued_or_running_run(initial_status):
    user = User(id=uuid4(), github_id=1, login="alice")
    record = _execution_record(user.id, status=initial_status)

    class _DB:
        def scalar(self, _q):
            record.status = "cancelled"
            record.finished_at = datetime.now(timezone.utc)
            return record

        def commit(self):
            pass

        def refresh(self, _r):
            pass

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield _DB())
    try:
        resp = TestClient(app).post(f"/api/executions/{record.id}/cancel")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == str(record.id)
    assert body["status"] == "cancelled"
    assert body["finished_at"] is not None


@pytest.mark.parametrize("terminal_status", ["success", "failed", "cancelled"])
def test_cancel_execution_api_returns_409_for_terminal_runs(terminal_status):
    user = User(id=uuid4(), github_id=1, login="alice")
    record = _execution_record(user.id, status=terminal_status)

    class _DB:
        def __init__(self):
            self.calls = 0

        def scalar(self, _q):
            self.calls += 1
            return None if self.calls == 1 else record

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield _DB())
    try:
        resp = TestClient(app).post(f"/api/executions/{record.id}/cancel")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "INVALID_STATE"


def test_engine_stops_between_nodes_when_cancelled():
    workflow = {
        "schema_version": 1,
        "name": "Cancel Mid-Run",
        "nodes": [
            {"id": "start", "type": "manual_trigger", "name": "Start"},
            {"id": "step1", "type": "data_processing", "name": "Step 1", "params": {"fields": {"a": 1}}},
            {"id": "step2", "type": "data_processing", "name": "Step 2", "params": {"fields": {"b": 2}}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "step1"},
            {"id": "e2", "source": "step1", "target": "step2"},
        ],
    }
    checks = 0

    def is_cancelled() -> bool:
        nonlocal checks
        checks += 1
        # Allow start (1) and step1 (2), cancel before step2 (3).
        return checks >= 3

    result = asyncio.run(WorkflowEngine().run(workflow, is_cancelled=is_cancelled))

    assert result.status == ExecutionStatus.CANCELLED
    assert result.node_statuses == {
        "start": NodeRunStatus.SUCCESS,
        "step1": NodeRunStatus.SUCCESS,
        "step2": NodeRunStatus.SKIPPED,
    }
    assert "step2" not in result.outputs


def test_worker_checks_cancellation_between_nodes_and_persists_cancelled_status(monkeypatch):
    user_id = uuid4()
    record = _execution_record(user_id, status="queued")
    added_runs: list[NodeRunRecord] = []
    cancel_polls = 0

    class _FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def scalar(self, query):
            nonlocal cancel_polls
            sql = str(query)
            if "UPDATE executions" in sql:
                record.status = "running"
                return record
            if "SELECT executions.status" in sql:
                cancel_polls += 1
                # Cancel after the trigger node finishes, before step1 runs.
                if cancel_polls >= 2:
                    record.status = "cancelled"
                return record.status
            return record

        def add(self, item):
            added_runs.append(item)

        def commit(self):
            pass

    monkeypatch.setattr("app.worker.SessionLocal", lambda: _FakeSession())

    result = run_execution(str(record.id), str(user_id))

    assert result == {"status": ExecutionStatus.CANCELLED.value}
    assert record.status == ExecutionStatus.CANCELLED.value
    assert record.error is None
    assert record.finished_at is not None
    statuses = {nr.node_id: nr.status for nr in added_runs}
    assert statuses == {
        "start": NodeRunStatus.SUCCESS.value,
        "step1": NodeRunStatus.SKIPPED.value,
        "step2": NodeRunStatus.SKIPPED.value,
    }
