"""Unit tests for Celery worker execution claiming and persistence."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from app.contracts import ErrorCode, ExecutionStatus, NodeRunStatus, TriggerType
from app.database import ExecutionRecord, NodeRunRecord
from app.worker import run_execution


def _execution_record(user_id, workflow_id, execution_id) -> ExecutionRecord:
    now = datetime.now(timezone.utc)
    return ExecutionRecord(
        id=execution_id,
        workflow_id=workflow_id,
        user_id=user_id,
        status="queued",
        trigger_type=TriggerType.MANUAL.value,
        trigger_payload={"type": "manual", "data": {"order": 42}},
        definition_snapshot={
            "schema_version": 1,
            "name": "Worker Demo",
            "description": "",
            "nodes": [
                {"id": "start", "type": "manual_trigger", "name": "Start"},
                {"id": "shape", "type": "data_processing", "name": "Shape", "params": {"fields": {"ok": True}}},
            ],
            "edges": [{"id": "e1", "source": "start", "target": "shape"}],
        },
        created_at=now,
    )


def test_worker_ignores_invalid_uuids():
    assert run_execution("not-a-uuid", str(uuid4())) == {"status": "invalid"}
    assert run_execution(str(uuid4()), "not-a-uuid") == {"status": "invalid"}


def test_worker_ignores_already_claimed_execution(monkeypatch):
    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, _query):
            return None

    monkeypatch.setattr("app.worker.SessionLocal", lambda: FakeSession())

    assert run_execution(str(uuid4()), str(uuid4())) == {"status": "ignored"}


def test_worker_claims_queued_execution_and_persists_node_runs(monkeypatch):
    user_id = uuid4()
    workflow_id = uuid4()
    execution_id = uuid4()
    record = _execution_record(user_id, workflow_id, execution_id)
    added_records = []

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, _query):
            return record

        def add(self, item):
            added_records.append(item)

        def commit(self):
            pass

    monkeypatch.setattr("app.worker.SessionLocal", lambda: FakeSession())

    result = run_execution(str(execution_id), str(user_id))

    assert result == {"status": ExecutionStatus.SUCCESS.value}
    assert record.status == ExecutionStatus.SUCCESS.value
    assert record.finished_at is not None
    assert record.error is None
    assert len(added_records) == 2
    assert all(isinstance(item, NodeRunRecord) for item in added_records)
    assert {item.node_id: item.status for item in added_records} == {
        "start": NodeRunStatus.SUCCESS.value,
        "shape": NodeRunStatus.SUCCESS.value,
    }


def test_worker_marks_execution_timed_out_on_run_timeout(monkeypatch):
    user_id = uuid4()
    workflow_id = uuid4()
    execution_id = uuid4()
    record = _execution_record(user_id, workflow_id, execution_id)
    added_records = []

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, _query):
            return record

        def add(self, item):
            added_records.append(item)

        def commit(self):
            pass

    async def timeout_wait_for(coro, timeout):
        coro.close()
        raise asyncio.TimeoutError

    monkeypatch.setattr("app.worker.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.worker.asyncio.wait_for", timeout_wait_for)
    monkeypatch.setenv("FLOWBRIDGE_RUN_TIMEOUT_SECONDS", "12")

    result = run_execution(str(execution_id), str(user_id))

    assert result == {"status": ExecutionStatus.FAILED.value}
    assert record.status == ExecutionStatus.FAILED.value
    assert record.error["code"] == ErrorCode.TIMEOUT.value
    assert "12s" in record.error["message"]
    assert all(item.status == NodeRunStatus.SKIPPED.value for item in added_records)
