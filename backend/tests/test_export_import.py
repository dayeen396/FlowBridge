"""Tests for portable workflow export and schema-validated import."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.database import CredentialRecord, MCPServerRecord, User, WorkflowRecord, get_db
from app.main import app, get_current_user


class _Scalars:
    def __init__(self, items):
        self._items = items

    def all(self):
        return list(self._items)


def _schema_validator() -> Draft202012Validator:
    schema_path = Path(__file__).resolve().parents[2] / "contracts" / "workflow.schema.json"
    return Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))


def test_export_workflow_strips_credential_and_mcp_server_ids_to_names():
    user = User(id=uuid4(), github_id=1, login="alice")
    cred_id = uuid4()
    server_id = uuid4()
    now = datetime.now(timezone.utc)

    cred = CredentialRecord(
        id=cred_id,
        user_id=user.id,
        name="Primary SMTP",
        type="smtp",
        data_encrypted=b"enc",
    )
    server = MCPServerRecord(
        id=server_id,
        user_id=user.id,
        name="Order MCP",
        transport="streamable_http",
        url="https://mcp.example.com/mcp",
        tools_cache=[{"name": "triage", "description": "", "input_schema": {}}],
    )
    workflow = WorkflowRecord(
        id=uuid4(),
        user_id=user.id,
        name="Exportable Flow",
        description="Portable",
        definition={
            "schema_version": 1,
            "name": "Exportable Flow",
            "description": "Portable",
            "nodes": [
                {"id": "start", "type": "manual_trigger", "name": "Start"},
                {
                    "id": "mail",
                    "type": "send_email",
                    "name": "Send Mail",
                    "params": {
                        "credential_id": str(cred_id),
                        "to": "ops@example.com",
                        "subject": "Hi",
                        "body": "Done",
                    },
                },
                {
                    "id": "mcp",
                    "type": "mcp_tool",
                    "name": "Triage",
                    "params": {
                        "server_id": str(server_id),
                        "tool_name": "triage",
                        "arguments": {},
                    },
                },
                {
                    "id": "dyn_mail",
                    "type": "send_email",
                    "name": "Dynamic Mail",
                    "params": {
                        "credential_id": "{{ item.cred }}",
                        "to": "ops@example.com",
                        "subject": "Dyn",
                        "body": "Body",
                    },
                },
            ],
            "edges": [
                {"id": "e1", "source": "start", "target": "mail"},
                {"id": "e2", "source": "mail", "target": "mcp"},
                {"id": "e3", "source": "mcp", "target": "dyn_mail"},
            ],
        },
        schema_version=1,
        version=1,
        is_active=True,
        webhook_token="secret-token-should-not-export",
        created_at=now,
        updated_at=now,
    )

    class _DB:
        def scalar(self, _q):
            return workflow

        def scalars(self, query):
            sql = str(query)
            if "credentials" in sql:
                return _Scalars([cred])
            if "mcp_servers" in sql:
                return _Scalars([server])
            return _Scalars([])

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield _DB())
    try:
        resp = TestClient(app).get(f"/api/workflows/{workflow.id}/export")
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 200
    exported = resp.json()
    assert list(_schema_validator().iter_errors(exported)) == []
    assert "webhook_token" not in exported
    assert str(cred_id) not in json.dumps(exported)
    assert str(server_id) not in json.dumps(exported)

    nodes_by_id = {n["id"]: n for n in exported["nodes"]}
    assert nodes_by_id["mail"]["params"]["credential_name"] == "Primary SMTP"
    assert "credential_id" not in nodes_by_id["mail"]["params"]
    assert nodes_by_id["mcp"]["params"]["server_name"] == "Order MCP"
    assert "server_id" not in nodes_by_id["mcp"]["params"]
    assert nodes_by_id["dyn_mail"]["params"]["credential_id"] == "{{ item.cred }}"


def test_import_workflow_validates_schema_resolves_owned_names_and_strips_foreign_ids():
    user = User(id=uuid4(), github_id=1, login="alice")
    owned_cred = CredentialRecord(
        id=uuid4(),
        user_id=user.id,
        name="Primary SMTP",
        type="smtp",
        data_encrypted=b"enc",
    )
    owned_server = MCPServerRecord(
        id=uuid4(),
        user_id=user.id,
        name="Order MCP",
        transport="streamable_http",
        url="https://mcp.example.com/mcp",
        tools_cache=[],
    )
    now = datetime.now(timezone.utc)

    class _ImportDB:
        def __init__(self):
            self.added = []

        def scalars(self, query):
            sql = str(query)
            if "credentials" in sql and "credentials.name" in sql:
                return _Scalars([owned_cred])
            if "mcp_servers" in sql and "mcp_servers.name" in sql:
                return _Scalars([owned_server])
            return _Scalars([])

        def add(self, record):
            self.added.append(record)

        def commit(self):
            pass

        def refresh(self, record):
            record.id = uuid4()
            record.version = 1
            record.is_active = True
            record.created_at = now
            record.updated_at = now

    payload = {
        "schema_version": 1,
        "name": "Imported Flow",
        "description": "From JSON",
        "nodes": [
            {"id": "start", "type": "manual_trigger", "name": "Start"},
            {
                "id": "mail_matched",
                "type": "send_email",
                "name": "Matched Mail",
                "params": {"credential_name": "Primary SMTP", "to": "a@example.com", "subject": "Hi", "body": "B"},
            },
            {
                "id": "mail_missing",
                "type": "send_email",
                "name": "Unmatched Mail",
                "params": {"credential_name": "Nonexistent SMTP", "to": "a@example.com", "subject": "Hi", "body": "B"},
            },
            {
                "id": "mcp_matched",
                "type": "mcp_tool",
                "name": "Matched MCP",
                "params": {"server_name": "Order MCP", "tool_name": "triage", "arguments": {}},
            },
            {
                "id": "mcp_foreign_uuid",
                "type": "mcp_tool",
                "name": "Foreign MCP",
                "params": {"server_id": str(uuid4()), "tool_name": "triage", "arguments": {}},
            },
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "mail_matched"},
            {"id": "e2", "source": "start", "target": "mail_missing"},
            {"id": "e3", "source": "start", "target": "mcp_matched"},
            {"id": "e4", "source": "start", "target": "mcp_foreign_uuid"},
        ],
    }

    db = _ImportDB()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        resp = TestClient(app).post("/api/workflows/import", json=payload)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert resp.status_code == 201
    created = resp.json()
    nodes_by_id = {n["id"]: n for n in created["definition"]["nodes"]}
    assert nodes_by_id["mail_matched"]["params"]["credential_id"] == str(owned_cred.id)
    assert "credential_name" not in nodes_by_id["mail_matched"]["params"]
    assert nodes_by_id["mail_missing"]["params"]["credential_id"] == ""
    assert nodes_by_id["mcp_matched"]["params"]["server_id"] == str(owned_server.id)
    assert "server_name" not in nodes_by_id["mcp_matched"]["params"]
    assert nodes_by_id["mcp_foreign_uuid"]["params"]["server_id"] == ""


def test_import_workflow_rejects_schema_and_graph_violations():
    user = User(id=uuid4(), github_id=1, login="alice")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield object())
    try:
        client = TestClient(app)
        # Fails workflow.schema.json (unknown top-level property + bad schema_version)
        bad_schema = client.post(
            "/api/workflows/import",
            json={"schema_version": 99, "name": "Bad", "extra_field": True, "nodes": [], "edges": []},
        )
        assert bad_schema.status_code == 422
        assert bad_schema.json()["error"]["code"] == "WORKFLOW_VALIDATION_ERROR"
        assert any(i["code"] == "SCHEMA_ERROR" for i in bad_schema.json()["error"]["issues"])

        # Valid schema, invalid graph (cycle)
        cyclic = client.post(
            "/api/workflows/import",
            json={
                "schema_version": 1,
                "name": "Cycle",
                "nodes": [
                    {"id": "t", "type": "manual_trigger", "name": "Start"},
                    {"id": "a", "type": "data_processing", "name": "A"},
                    {"id": "b", "type": "data_processing", "name": "B"},
                ],
                "edges": [
                    {"id": "e1", "source": "t", "target": "a"},
                    {"id": "e2", "source": "a", "target": "b"},
                    {"id": "e3", "source": "b", "target": "a"},
                ],
            },
        )
        assert cyclic.status_code == 422
        assert any(i["code"] == "CYCLE" for i in cyclic.json()["error"]["issues"])
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
