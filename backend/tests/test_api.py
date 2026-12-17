from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.database import MCPServerRecord, User, WorkflowRecord, get_db
from app.main import WEBHOOK_MAX_BODY_BYTES, app, get_current_user


def test_health_is_available_at_root_and_api_prefix():
    client = TestClient(app)

    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/health").json() == {"status": "ok"}


def test_workflow_routes_require_a_signed_in_user():
    client = TestClient(app)

    response = client.get("/api/workflows")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/me", None),
        ("POST", "/api/auth/logout", None),
        ("GET", "/api/workflows", None),
        ("POST", "/api/workflows", {"schema_version": 1, "name": "Demo", "nodes": [{"id": "trigger", "type": "manual_trigger", "name": "Manual"}], "edges": []}),
        ("POST", "/api/workflows/import", {"schema_version": 1, "name": "Demo", "nodes": [{"id": "trigger", "type": "manual_trigger", "name": "Manual"}], "edges": []}),
        ("GET", "/api/workflows/00000000-0000-0000-0000-000000000001", None),
        ("GET", "/api/workflows/00000000-0000-0000-0000-000000000001/export", None),
        ("PUT", "/api/workflows/00000000-0000-0000-0000-000000000001", {"version": 1, "schema_version": 1, "name": "Demo", "nodes": [{"id": "trigger", "type": "manual_trigger", "name": "Manual"}], "edges": []}),
        ("DELETE", "/api/workflows/00000000-0000-0000-0000-000000000001", None),
        ("PATCH", "/api/workflows/00000000-0000-0000-0000-000000000001/active", {"is_active": False}),
        ("POST", "/api/workflows/00000000-0000-0000-0000-000000000001/run", {}),
        ("GET", "/api/workflows/00000000-0000-0000-0000-000000000001/executions", None),
        ("POST", "/api/workflows/00000000-0000-0000-0000-000000000001/webhook-token/rotate", None),
        ("GET", "/api/executions/00000000-0000-0000-0000-000000000001", None),
        ("POST", "/api/executions/00000000-0000-0000-0000-000000000001/cancel", None),
        ("GET", "/api/credentials", None),
        ("POST", "/api/credentials", {"name": "SMTP", "type": "smtp", "data": {"password": "secret"}}),
        ("DELETE", "/api/credentials/00000000-0000-0000-0000-000000000001", None),
        ("GET", "/api/mcp-servers", None),
        ("POST", "/api/mcp-servers", {"name": "Tools", "transport": "streamable_http", "url": "https://mcp.example.com/mcp"}),
        ("DELETE", "/api/mcp-servers/00000000-0000-0000-0000-000000000001", None),
        ("POST", "/api/mcp-servers/00000000-0000-0000-0000-000000000001/refresh", None),
        ("GET", "/api/mcp-servers/00000000-0000-0000-0000-000000000001/tools", None),
    ],
)
def test_protected_api_routes_require_authentication(method, path, body):
    response = TestClient(app).request(method, path, json=body)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_github_login_reports_missing_oauth_configuration(monkeypatch):
    monkeypatch.delenv("GITHUB_CLIENT_ID", raising=False)
    monkeypatch.delenv("GITHUB_CLIENT_SECRET", raising=False)
    client = TestClient(app)

    response = client.get("/api/auth/github/login")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "OAUTH_NOT_CONFIGURED"


def test_github_login_sets_state_and_callback_rejects_mismatch(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "test-client")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "test-secret")
    client = TestClient(app)

    response = client.get("/api/auth/github/login", follow_redirects=False)

    assert response.status_code == 302
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["client_id"] == ["test-client"]
    assert client.cookies.get("flowbridge_session")

    callback = client.get(
        "/api/auth/github/callback",
        params={"code": "test-code", "state": "not-the-session-state"},
        follow_redirects=False,
    )
    assert callback.status_code == 400
    assert callback.json()["error"]["message"] == "OAuth state validation failed"


def test_node_catalog_route_lists_the_registered_node_types():
    response = TestClient(app).get("/api/node-types")

    assert response.status_code == 200
    assert {item["type"] for item in response.json()} >= {
        "manual_trigger", "webhook", "http_request", "data_processing", "condition", "send_email", "mcp_tool"
    }


def test_webhook_route_returns_not_found_for_unknown_token():
    class EmptyDatabase:
        def scalar(self, _query):
            return None

    def override_db():
        yield EmptyDatabase()

    app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(app).post("/api/hooks/not-a-token", json={"hello": "world"})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 404


def test_authenticated_logout_returns_no_content():
    user = User(id=uuid4(), github_id=1, login="alice")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).post("/api/auth/logout")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 204


@pytest.mark.parametrize(
    ("cred_type", "data"),
    [
        ("smtp", {"host": "smtp.example.com", "username": "u", "password": "secret"}),
        ("mcp_auth", {"bearer_token": "tok-123"}),
        ("mcp_auth", {"headers": {"X-API-Key": "key-123"}}),
    ],
)
def test_create_credential_accepts_smtp_and_mcp_auth(cred_type, data):
    user = User(id=uuid4(), github_id=1, login="alice")

    class FakeDatabase:
        def __init__(self):
            self.added = None

        def add(self, record):
            self.added = record

        def commit(self):
            pass

        def refresh(self, record):
            record.id = uuid4()

    db = FakeDatabase()

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(app).post(
            "/api/credentials",
            json={"name": "My Cred", "type": cred_type, "data": data},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "My Cred"
    assert body["type"] == cred_type
    assert "data" not in body
    assert "data_encrypted" not in body
    assert db.added is not None
    assert db.added.user_id == user.id


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "   ", "type": "smtp", "data": {"password": "secret"}},
        {"name": "Empty MCP", "type": "mcp_auth", "data": {}},
        {"name": "Blank Token", "type": "mcp_auth", "data": {"bearer_token": "   "}},
        {"name": "Bad Headers", "type": "mcp_auth", "data": {"headers": {"": "val"}}},
    ],
)
def test_create_credential_rejects_invalid_payloads(payload):
    user = User(id=uuid4(), github_id=1, login="alice")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = TestClient(app).post("/api/credentials", json=payload)
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 422


def _webhook_workflow_record(user_id):
    now = datetime.now(timezone.utc)
    return WorkflowRecord(
        id=uuid4(),
        user_id=user_id,
        name="Webhook Demo",
        description="",
        definition={
            "schema_version": 1,
            "name": "Webhook Demo",
            "description": "",
            "nodes": [{"id": "trigger", "type": "webhook", "name": "Webhook", "params": {"http_method": "POST"}}],
            "edges": [],
        },
        schema_version=1,
        version=1,
        is_active=True,
        webhook_token="secret-webhook-token",
        created_at=now,
        updated_at=now,
    )


def test_patch_workflow_active_toggles_state_for_owner():
    user = User(id=uuid4(), github_id=1, login="alice")
    record = _webhook_workflow_record(user.id)

    class FakeDatabase:
        def scalar(self, _query):
            return record

        def commit(self):
            pass

        def refresh(self, _record):
            pass

    def override_db():
        yield FakeDatabase()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = override_db
    try:
        pause = TestClient(app).patch(f"/api/workflows/{record.id}/active", json={"is_active": False})
        assert pause.status_code == 200
        assert pause.json()["is_active"] is False

        activate = TestClient(app).patch(f"/api/workflows/{record.id}/active", json={"is_active": True})
        assert activate.status_code == 200
        assert activate.json()["is_active"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


def test_patch_workflow_active_returns_404_for_missing_or_unowned_workflow():
    user = User(id=uuid4(), github_id=1, login="alice")

    class EmptyDatabase:
        def scalar(self, _query):
            return None

    def override_db():
        yield EmptyDatabase()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(app).patch(f"/api/workflows/{uuid4()}/active", json={"is_active": False})
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 404


def test_webhook_route_rejects_bodies_over_1mb_limit():
    record = _webhook_workflow_record(uuid4())

    class FakeDatabase:
        def scalar(self, _query):
            return record

    def override_db():
        yield FakeDatabase()

    oversized = b'{"data":"' + (b"x" * WEBHOOK_MAX_BODY_BYTES) + b'"}'
    app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(app).post(
            "/api/hooks/secret-webhook-token",
            content=oversized,
            headers={"Content-Type": "application/json"},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_webhook_route_accepts_valid_body_within_1mb_limit(monkeypatch):
    record = _webhook_workflow_record(uuid4())
    queued = []

    class FakeDatabase:
        def scalar(self, _query):
            return record

        def add(self, execution):
            self.execution = execution

        def commit(self):
            pass

        def refresh(self, execution):
            execution.id = uuid4()

    def override_db():
        yield FakeDatabase()

    monkeypatch.setattr("app.main.celery_app.send_task", lambda name, args: queued.append((name, args)))
    app.dependency_overrides[get_db] = override_db
    try:
        response = TestClient(app).post("/api/hooks/secret-webhook-token", json={"hello": "world"})
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 202
    assert "execution_id" in response.json()
    assert len(queued) == 1


def _workflow_with_email_and_mcp(cred_id: str, server_id: str, tool_name: str) -> dict:
    return {
        "schema_version": 1,
        "name": "Ref Validation Demo",
        "description": "",
        "nodes": [
            {"id": "trigger", "type": "manual_trigger", "name": "Start"},
            {
                "id": "email",
                "type": "send_email",
                "name": "Email",
                "params": {"credential_id": cred_id, "to": "a@example.com", "subject": "Hi", "body": "Test"},
            },
            {
                "id": "mcp",
                "type": "mcp_tool",
                "name": "Call MCP",
                "params": {"server_id": server_id, "tool_name": tool_name, "arguments": {}},
            },
        ],
        "edges": [
            {"id": "e1", "source": "trigger", "target": "email"},
            {"id": "e2", "source": "email", "target": "mcp"},
        ],
    }


def _ref_db(*, cred_ids=None, servers=None, workflow_record=None):
    class _Result:
        def __init__(self, items):
            self._items = items

        def all(self):
            return list(self._items)

    class RefDatabase:
        def __init__(self):
            self.added = []

        def scalars(self, query):
            sql = str(query)
            if "credentials" in sql:
                return _Result(cred_ids or [])
            if "mcp_servers" in sql:
                return _Result(servers or [])
            return _Result([])

        def scalar(self, _query):
            return workflow_record

        def add(self, record):
            self.added.append(record)

        def commit(self):
            pass

        def refresh(self, record):
            now = datetime.now(timezone.utc)
            if getattr(record, "id", None) is None:
                record.id = uuid4()
            if getattr(record, "version", None) is None:
                record.version = 1
            if getattr(record, "is_active", None) is None:
                record.is_active = True
            if getattr(record, "created_at", None) is None:
                record.created_at = now
            if getattr(record, "updated_at", None) is None:
                record.updated_at = now

    return RefDatabase()


def test_save_workflow_rejects_missing_credential_and_unknown_mcp_tool():
    user = User(id=uuid4(), github_id=1, login="alice")
    server_id = uuid4()
    server = MCPServerRecord(
        id=server_id,
        user_id=user.id,
        name="Tools",
        transport="streamable_http",
        url="https://mcp.example.com/mcp",
        tools_cache=[{"name": "lookup", "description": "", "input_schema": {}}],
    )
    db = _ref_db(cred_ids=[], servers=[server])
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        response = TestClient(app).post(
            "/api/workflows",
            json=_workflow_with_email_and_mcp(str(uuid4()), str(server_id), "missing_tool"),
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "WORKFLOW_VALIDATION_ERROR"
    assert {(i["code"], i["node_id"]) for i in error["issues"]} == {
        ("MISSING_CREDENTIAL", "email"),
        ("UNKNOWN_MCP_TOOL", "mcp"),
    }


def test_update_workflow_rejects_missing_mcp_server():
    user = User(id=uuid4(), github_id=1, login="alice")
    cred_id = uuid4()
    db = _ref_db(cred_ids=[cred_id], servers=[])
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        payload = _workflow_with_email_and_mcp(str(cred_id), str(uuid4()), "lookup")
        payload["version"] = 1
        response = TestClient(app).put(f"/api/workflows/{uuid4()}", json=payload)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 422
    issues = response.json()["error"]["issues"]
    assert issues == [
        {
            "code": "MISSING_MCP_SERVER",
            "message": "'Call MCP' references an unavailable MCP server",
            "node_id": "mcp",
        }
    ]


def test_run_workflow_rejects_deleted_credential_before_queueing(monkeypatch):
    user = User(id=uuid4(), github_id=1, login="alice")
    now = datetime.now(timezone.utc)
    server_id = uuid4()
    server = MCPServerRecord(
        id=server_id,
        user_id=user.id,
        name="Tools",
        transport="streamable_http",
        url="https://mcp.example.com/mcp",
        tools_cache=[{"name": "lookup", "description": "", "input_schema": {}}],
    )
    workflow_record = WorkflowRecord(
        id=uuid4(),
        user_id=user.id,
        name="Ref Validation Demo",
        description="",
        definition=_workflow_with_email_and_mcp(str(uuid4()), str(server_id), "lookup"),
        schema_version=1,
        version=1,
        is_active=True,
        webhook_token="tok",
        created_at=now,
        updated_at=now,
    )
    queued = []
    db = _ref_db(cred_ids=[], servers=[server], workflow_record=workflow_record)
    monkeypatch.setattr("app.main.celery_app.send_task", lambda name, args: queued.append((name, args)))
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        response = TestClient(app).post(f"/api/workflows/{workflow_record.id}/run", json={})
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 422
    assert response.json()["error"]["issues"][0]["code"] == "MISSING_CREDENTIAL"
    assert queued == []


def test_save_workflow_accepts_owned_references_and_expressions():
    user = User(id=uuid4(), github_id=1, login="alice")
    cred_id = uuid4()
    server_id = uuid4()
    server = MCPServerRecord(
        id=server_id,
        user_id=user.id,
        name="Tools",
        transport="streamable_http",
        url="https://mcp.example.com/mcp",
        tools_cache=[{"name": "lookup", "description": "", "input_schema": {}}],
    )
    db = _ref_db(cred_ids=[cred_id], servers=[server])
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        response = TestClient(app).post(
            "/api/workflows",
            json=_workflow_with_email_and_mcp(str(cred_id), str(server_id), "lookup"),
        )
        expr_response = TestClient(app).post(
            "/api/workflows",
            json=_workflow_with_email_and_mcp("{{ item.cred_id }}", "{{ item.server_id }}", "lookup"),
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 201
    assert expr_response.status_code == 201


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://127.0.0.1:8000/mcp",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5:8000/mcp",
        "http://[::1]:8000/mcp",
        "http://localhost:8000/mcp",
        "http://mcp-server:8080/mcp",
        "http://host.docker.internal:8000/mcp",
        "http://internal-tools.local:8000/mcp",
    ],
)
def test_register_mcp_server_blocks_private_and_docker_urls_by_default(monkeypatch, blocked_url):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false")
    user = User(id=uuid4(), github_id=1, login="alice")
    called = []

    async def fail_if_called(*_args, **_kwargs):
        called.append(True)
        return []

    monkeypatch.setattr("app.main.discover_tools", fail_if_called)
    db = _ref_db()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        response = TestClient(app).post(
            "/api/mcp-servers",
            json={"name": "Blocked MCP", "transport": "streamable_http", "url": blocked_url},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert called == []
    assert db.added == []


def test_register_mcp_server_blocks_hostname_resolving_to_private_ip(monkeypatch):
    import ipaddress

    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false")

    async def resolve_private(_host, _port):
        return [ipaddress.ip_address("10.0.0.8")]

    monkeypatch.setattr("app.url_safety.resolve_host_addresses", resolve_private)
    user = User(id=uuid4(), github_id=1, login="alice")
    db = _ref_db()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        response = TestClient(app).post(
            "/api/mcp-servers",
            json={"name": "Rebind MCP", "transport": "streamable_http", "url": "https://rebind.example.com/mcp"},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 422
    assert "public IP" in response.json()["error"]["message"]


@pytest.mark.parametrize(
    "allowed_url",
    [
        "http://127.0.0.1:8000/mcp",
        "http://mcp-server:8080/mcp",
        "http://host.docker.internal:8000/mcp",
    ],
)
def test_register_mcp_server_allows_private_and_docker_urls_when_flag_enabled(monkeypatch, allowed_url):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    user = User(id=uuid4(), github_id=1, login="alice")

    async def fake_discover(_server, _credential):
        return [{"name": "ping", "description": "Ping", "input_schema": {"type": "object"}}]

    monkeypatch.setattr("app.main.discover_tools", fake_discover)
    db = _ref_db()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield db)
    try:
        response = TestClient(app).post(
            "/api/mcp-servers",
            json={"name": "Local MCP", "transport": "streamable_http", "url": allowed_url},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 201
    assert response.json()["url"] == allowed_url
    assert response.json()["tools_cache"][0]["name"] == "ping"


def test_refresh_mcp_server_enforces_url_safety_and_honors_override(monkeypatch):
    user = User(id=uuid4(), github_id=1, login="alice")
    server = MCPServerRecord(
        id=uuid4(),
        user_id=user.id,
        name="Docker MCP",
        transport="streamable_http",
        url="http://mcp-server:8080/mcp",
        tools_cache=[],
    )
    called = []

    async def fake_discover(_server, _credential):
        called.append(True)
        return [{"name": "refreshed", "description": "", "input_schema": {}}]

    class ServerDatabase:
        def scalar(self, _query):
            return server

        def commit(self):
            pass

        def refresh(self, _record):
            pass

    monkeypatch.setattr("app.main.discover_tools", fake_discover)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: (yield ServerDatabase())
    try:
        monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false")
        blocked = TestClient(app).post(f"/api/mcp-servers/{server.id}/refresh")
        assert blocked.status_code == 422
        assert called == []

        monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
        allowed = TestClient(app).post(f"/api/mcp-servers/{server.id}/refresh")
        assert allowed.status_code == 200
        assert allowed.json()["tools_cache"][0]["name"] == "refreshed"
        assert len(called) == 1
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
