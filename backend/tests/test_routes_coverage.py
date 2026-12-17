"""Coverage tests for webhook, credentials, MCP, workflow CRUD, and execution routes."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.contracts import ErrorCode
from app.credentials import DatabaseCredentialStore, encrypt_credential
from app.database import (
    CredentialRecord,
    ExecutionRecord,
    MCPServerRecord,
    NodeRunRecord,
    User,
    WorkflowRecord,
    get_db,
)
from app.main import WEBHOOK_MAX_BODY_BYTES, app, get_current_user
from app.nodes.base import NodeFailure
from app.rate_limit import reset_rate_limiter


@pytest.fixture(autouse=True)
def clean_limits(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_RATE_LIMIT_STORAGE", "memory")
    reset_rate_limiter()
    yield
    reset_rate_limiter()


class _ScalarsResult:
    def __init__(self, items):
        self._items = items

    def all(self):
        return list(self._items)


def _workflow_record(user_id, *, is_active=True, trigger_type="webhook", http_method="POST") -> WorkflowRecord:
    now = datetime.now(timezone.utc)
    trigger = (
        {"id": "hook", "type": "webhook", "name": "Webhook", "params": {"http_method": http_method}}
        if trigger_type == "webhook"
        else {"id": "start", "type": "manual_trigger", "name": "Start", "params": {"sample_data": {"x": 1}}}
    )
    return WorkflowRecord(
        id=uuid4(),
        user_id=user_id,
        name="Route Demo",
        description="desc",
        definition={
            "schema_version": 1,
            "name": "Route Demo",
            "description": "desc",
            "nodes": [trigger],
            "edges": [],
        },
        schema_version=1,
        version=2,
        is_active=is_active,
        webhook_token="hook-tok-123",
        created_at=now,
        updated_at=now,
    )


# ------------------------------------------------------------------ webhooks
def test_webhook_rejects_inactive_manual_or_bad_token_workflows():
    manual_wf = _workflow_record(uuid4(), trigger_type="manual_trigger")

    class _DB:
        def __init__(self, result):
            self.result = result

        def scalar(self, _q):
            return self.result

    # Bad token / inactive workflow (query filters is_active=True -> None) -> 404
    app.dependency_overrides[get_db] = lambda: (yield _DB(None))
    try:
        assert TestClient(app).post("/api/hooks/bad-or-inactive", json={}).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Workflow with manual trigger instead of webhook trigger -> 404
    app.dependency_overrides[get_db] = lambda: (yield _DB(manual_wf))
    try:
        assert TestClient(app).post("/api/hooks/hook-tok-123", json={}).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_webhook_accepts_empty_and_plain_text_bodies_and_rejects_streamed_oversize(monkeypatch):
    record = _workflow_record(uuid4(), trigger_type="webhook")
    saved: list[ExecutionRecord] = []

    class _DB:
        def scalar(self, _q):
            return record

        def add(self, item):
            saved.append(item)

        def commit(self):
            pass

        def refresh(self, item):
            item.id = uuid4()

    monkeypatch.setattr("app.main.celery_app.send_task", lambda *_a, **_kw: None)
    app.dependency_overrides[get_db] = lambda: (yield _DB())
    try:
        client = TestClient(app)
        empty = client.post("/api/hooks/hook-tok-123", content=b"")
        assert empty.status_code == 202
        assert saved[-1].trigger_payload["data"]["body"] == {}

        text_resp = client.post(
            "/api/hooks/hook-tok-123",
            content=b"plain-text-event",
            headers={"Content-Type": "text/plain", "Content-Length": "not-a-number"},
        )
        assert text_resp.status_code == 202
        assert saved[-1].trigger_payload["data"]["body"] == "plain-text-event"

        # Streamed body exceeding 1 MiB even when Content-Length header is invalid/absent.
        huge = b"a" * (WEBHOOK_MAX_BODY_BYTES + 10)
        too_big = client.post(
            "/api/hooks/hook-tok-123",
            content=huge,
            headers={"Content-Length": "bad"},
        )
        assert too_big.status_code == 413
        assert too_big.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_webhook_returns_503_on_integrity_error_without_idempotency_or_queue_failure(monkeypatch):
    record = _workflow_record(uuid4(), trigger_type="webhook")

    class _IntegrityDB:
        def scalar(self, _q):
            return record

        def add(self, _item):
            pass

        def commit(self):
            raise IntegrityError("stmt", {}, Exception("constraint"))

        def rollback(self):
            pass

    app.dependency_overrides[get_db] = lambda: (yield _IntegrityDB())
    try:
        resp = TestClient(app).post("/api/hooks/hook-tok-123", json={"a": 1})
        assert resp.status_code == 503
    finally:
        app.dependency_overrides.pop(get_db, None)

    class _QueueFailDB:
        def scalar(self, _q):
            return record

        def add(self, item):
            self.item = item

        def commit(self):
            pass

        def refresh(self, item):
            item.id = uuid4()

    db = _QueueFailDB()
    monkeypatch.setattr("app.main.celery_app.send_task", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("broker down")))
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        resp = TestClient(app).post("/api/hooks/hook-tok-123", json={"a": 1})
        assert resp.status_code == 503
        assert db.item.status == "failed"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_rotate_webhook_token_success_and_404():
    user = User(id=uuid4(), github_id=1, login="alice")
    wf = _workflow_record(user.id)

    class _DB:
        def __init__(self, rec):
            self.rec = rec

        def scalar(self, _q):
            return self.rec

        def commit(self):
            pass

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield _DB(wf))
    try:
        ok = TestClient(app).post(f"/api/workflows/{wf.id}/webhook-token/rotate")
        assert ok.status_code == 200
        assert ok.json()["webhook_token"] != "hook-tok-123"
        assert ok.json()["webhook_url"].startswith("/api/hooks/")
    finally:
        app.dependency_overrides.pop(get_db, None)

    app.dependency_overrides[get_db] = lambda: (yield _DB(None))
    try:
        missing = TestClient(app).post(f"/api/workflows/{uuid4()}/webhook-token/rotate")
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


# --------------------------------------------------------------- credentials
def test_credentials_list_duplicate_409_and_delete_204():
    user = User(id=uuid4(), github_id=1, login="alice")
    cred = CredentialRecord(
        id=uuid4(),
        user_id=user.id,
        name="SMTP Primary",
        type="smtp",
        data_encrypted=encrypt_credential({"host": "smtp.example.com", "username": "u", "password": "p"}),
    )

    class _CredDB:
        def __init__(self, *, duplicate=False):
            self.duplicate = duplicate
            self.deleted = []
            self.rolled_back = False

        def scalars(self, _q):
            return _ScalarsResult([cred])

        def scalar(self, _q):
            return cred

        def add(self, _rec):
            pass

        def delete(self, rec):
            self.deleted.append(rec)

        def commit(self):
            if self.duplicate:
                raise IntegrityError("dup", {}, Exception("unique"))

        def rollback(self):
            self.rolled_back = True

    app.dependency_overrides[get_current_user] = lambda: user
    db_ok = _CredDB()
    app.dependency_overrides[get_db] = lambda: (yield db_ok)
    try:
        listed = TestClient(app).get("/api/credentials")
        assert listed.status_code == 200
        assert listed.json() == {"items": [{"id": str(cred.id), "name": "SMTP Primary", "type": "smtp"}]}

        deleted = TestClient(app).delete(f"/api/credentials/{cred.id}")
        assert deleted.status_code == 204
        assert db_ok.deleted == [cred]
    finally:
        app.dependency_overrides.pop(get_db, None)

    db_dup = _CredDB(duplicate=True)
    app.dependency_overrides[get_db] = lambda: (yield db_dup)
    try:
        conflict = TestClient(app).post(
            "/api/credentials",
            json={"name": "SMTP Primary", "type": "smtp", "data": {"password": "x"}},
        )
        assert conflict.status_code == 409
        assert db_dup.rolled_back is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


def test_database_credential_store_handles_valid_missing_invalid_and_corrupt_records(monkeypatch):
    user_id = uuid4()
    cred_id = uuid4()
    valid_rec = CredentialRecord(
        id=cred_id,
        user_id=user_id,
        name="Good",
        type="smtp",
        data_encrypted=encrypt_credential({"password": "ok"}),
    )
    corrupt_rec = CredentialRecord(
        id=cred_id,
        user_id=user_id,
        name="Corrupt",
        type="smtp",
        data_encrypted=b"not-valid-fernet-token",
    )

    def _session_for(rec):
        class _S:
            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def query(self, _m):
                return self

            def filter_by(self, **_kw):
                return self

            def first(self):
                return rec

        return _S

    store = DatabaseCredentialStore(str(user_id))

    with pytest.raises(NodeFailure) as bad_id:
        asyncio.run(store.get("not-a-uuid"))
    assert bad_id.value.code == ErrorCode.CREDENTIAL_ERROR

    monkeypatch.setattr("app.credentials.SessionLocal", _session_for(None))
    with pytest.raises(NodeFailure) as missing:
        asyncio.run(store.get(str(cred_id)))
    assert missing.value.code == ErrorCode.CREDENTIAL_ERROR

    monkeypatch.setattr("app.credentials.SessionLocal", _session_for(corrupt_rec))
    with pytest.raises(NodeFailure) as corrupt:
        asyncio.run(store.get(str(cred_id)))
    assert corrupt.value.code == ErrorCode.CREDENTIAL_ERROR

    monkeypatch.setattr("app.credentials.SessionLocal", _session_for(valid_rec))
    assert asyncio.run(store.get(str(cred_id))) == {"password": "ok"}


# ---------------------------------------------------------------- MCP routes
def test_mcp_server_routes_list_tools_delete_conflict_and_discovery_errors(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    user = User(id=uuid4(), github_id=1, login="alice")
    now = datetime.now(timezone.utc)
    server = MCPServerRecord(
        id=uuid4(),
        user_id=user.id,
        name="Tools",
        transport="streamable_http",
        url="http://127.0.0.1:8000/mcp",
        tools_cache=[{"name": "ping", "description": "Ping", "input_schema": {}}],
        tools_refreshed_at=now,
    )

    class _MCPDB:
        def __init__(self, *, duplicate=False):
            self.duplicate = duplicate
            self.deleted = []

        def scalars(self, _q):
            return _ScalarsResult([server])

        def scalar(self, _q):
            return server

        def add(self, _r):
            pass

        def delete(self, r):
            self.deleted.append(r)

        def commit(self):
            if self.duplicate:
                raise IntegrityError("dup", {}, Exception("unique"))

        def rollback(self):
            pass

        def refresh(self, r):
            if r.id is None:
                r.id = uuid4()

    app.dependency_overrides[get_current_user] = lambda: user
    db = _MCPDB()
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        client = TestClient(app)

        listed = client.get("/api/mcp-servers")
        assert listed.status_code == 200
        assert listed.json()["items"][0]["name"] == "Tools"

        tools = client.get(f"/api/mcp-servers/{server.id}/tools")
        assert tools.status_code == 200
        assert tools.json()[0]["name"] == "ping"

        blank_name = client.post(
            "/api/mcp-servers",
            json={"name": "   ", "transport": "streamable_http", "url": "http://127.0.0.1:8000/mcp"},
        )
        assert blank_name.status_code == 422

        bad_url = client.post(
            "/api/mcp-servers",
            json={"name": "Bad", "transport": "streamable_http", "url": "ftp://example.com/mcp"},
        )
        assert bad_url.status_code == 422

        # Missing MCP auth credential -> 422
        class _NoCredSession:
            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def scalar(self, _q):
                return None

        monkeypatch.setattr("app.main.SessionLocal", lambda: _NoCredSession())
        missing_cred = client.post(
            "/api/mcp-servers",
            json={
                "name": "With Cred",
                "transport": "streamable_http",
                "url": "http://127.0.0.1:8000/mcp",
                "credential_id": str(uuid4()),
            },
        )
        assert missing_cred.status_code == 422

        # Discovery error -> 502
        async def failing_discover(_server, _cred):
            raise RuntimeError("connect error")

        monkeypatch.setattr("app.main.discover_tools", failing_discover)
        disc_err = client.post(
            "/api/mcp-servers",
            json={"name": "Down", "transport": "streamable_http", "url": "http://127.0.0.1:8000/mcp"},
        )
        assert disc_err.status_code == 502

        # Delete -> 204
        deleted = client.delete(f"/api/mcp-servers/{server.id}")
        assert deleted.status_code == 204
        assert db.deleted == [server]
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Duplicate server name -> 409
    async def ok_discover(_server, _cred):
        return []

    monkeypatch.setattr("app.main.discover_tools", ok_discover)
    app.dependency_overrides[get_db] = lambda: (yield _MCPDB(duplicate=True))
    try:
        dup = TestClient(app).post(
            "/api/mcp-servers",
            json={"name": "Tools", "transport": "streamable_http", "url": "http://127.0.0.1:8000/mcp"},
        )
        assert dup.status_code == 409
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


# -------------------------------------------- workflows & executions routes
def test_workflow_crud_pagination_version_conflict_and_execution_routes(monkeypatch):
    user = User(id=uuid4(), github_id=1, login="alice")
    wf1 = _workflow_record(user.id, trigger_type="manual_trigger")
    wf2 = _workflow_record(user.id, trigger_type="webhook")
    now = datetime.now(timezone.utc)
    exec_rec = ExecutionRecord(
        id=uuid4(),
        workflow_id=wf1.id,
        user_id=user.id,
        status="success",
        trigger_type="manual",
        trigger_payload={"type": "manual", "data": {}},
        definition_snapshot=wf1.definition,
        queued_at=now,
        started_at=now,
        finished_at=now,
    )
    node_run = NodeRunRecord(
        id=uuid4(),
        execution_id=exec_rec.id,
        node_id="start",
        node_type="manual_trigger",
        node_name="Start",
        attempt=1,
        status="success",
        input_data={"items": []},
        output_data={"main": {"items": []}},
        started_at=now,
        finished_at=now,
        duration_ms=5,
    )

    class _AppDB:
        def __init__(self, *, scalar_seq=None, scalars_seq=None, commit_err=False):
            self.scalar_seq = list(scalar_seq or [])
            self.scalars_seq = list(scalars_seq or [])
            self.commit_err = commit_err
            self.deleted = []

        def scalar(self, _q):
            return self.scalar_seq.pop(0) if self.scalar_seq else None

        def scalars(self, _q):
            return _ScalarsResult(self.scalars_seq.pop(0) if self.scalars_seq else [])

        def add(self, item):
            item.id = uuid4()

        def delete(self, item):
            self.deleted.append(item)

        def commit(self):
            if self.commit_err:
                raise SQLAlchemyError("db fail")

        def rollback(self):
            pass

        def refresh(self, _item):
            pass

    app.dependency_overrides[get_current_user] = lambda: user

    # List workflows with pagination & bad cursor
    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalars_seq=[[wf1, wf2]]))
    try:
        listed = TestClient(app).get("/api/workflows", params={"limit": 1, "cursor": "0"})
        assert listed.status_code == 200
        assert len(listed.json()["items"]) == 1
        assert listed.json()["next_cursor"] == "1"

        bad_cursor = TestClient(app).get("/api/workflows", params={"cursor": "-5"})
        assert bad_cursor.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Create workflow DB error -> 503
    app.dependency_overrides[get_db] = lambda: (yield _AppDB(commit_err=True))
    try:
        db_err = TestClient(app).post("/api/workflows", json=wf1.definition)
        assert db_err.status_code == 503
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Get workflow, update success, update bad version (422), stale version (409), delete (204)
    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[wf1]))
    try:
        got = TestClient(app).get(f"/api/workflows/{wf1.id}")
        assert got.status_code == 200
        assert got.json()["id"] == str(wf1.id)
    finally:
        app.dependency_overrides.pop(get_db, None)

    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[wf1]))
    try:
        updated = TestClient(app).put(f"/api/workflows/{wf1.id}", json={**wf1.definition, "version": 2})
        assert updated.status_code == 200

        bad_ver = TestClient(app).put(f"/api/workflows/{wf1.id}", json={**wf1.definition, "version": 0})
        assert bad_ver.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db, None)

    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[None, wf1.id]))
    try:
        stale = TestClient(app).put(f"/api/workflows/{wf1.id}", json={**wf1.definition, "version": 1})
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    finally:
        app.dependency_overrides.pop(get_db, None)

    db_del = _AppDB(scalar_seq=[wf1])
    app.dependency_overrides[get_db] = lambda: (yield db_del)
    try:
        deleted = TestClient(app).delete(f"/api/workflows/{wf1.id}")
        assert deleted.status_code == 204
        assert db_del.deleted == [wf1]
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Manual run on webhook workflow -> 422; manual run broker error -> 503
    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[wf2]))
    try:
        not_manual = TestClient(app).post(f"/api/workflows/{wf2.id}/run", json={})
        assert not_manual.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db, None)

    monkeypatch.setattr("app.main.celery_app.send_task", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("redis down")))
    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[wf1]))
    try:
        broker_down = TestClient(app).post(f"/api/workflows/{wf1.id}/run", json={})
        assert broker_down.status_code == 503
    finally:
        app.dependency_overrides.pop(get_db, None)

    # List executions + get execution detail with node runs
    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[wf1.id], scalars_seq=[[exec_rec]]))
    try:
        exec_list = TestClient(app).get(f"/api/workflows/{wf1.id}/executions")
        assert exec_list.status_code == 200
        assert exec_list.json()["items"][0]["id"] == str(exec_rec.id)
    finally:
        app.dependency_overrides.pop(get_db, None)

    app.dependency_overrides[get_db] = lambda: (yield _AppDB(scalar_seq=[exec_rec], scalars_seq=[[node_run]]))
    try:
        exec_detail = TestClient(app).get(f"/api/executions/{exec_rec.id}")
        assert exec_detail.status_code == 200
        assert exec_detail.json()["node_runs"][0]["node_id"] == "start"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
