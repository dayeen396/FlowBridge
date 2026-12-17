"""Integration and security tests for mcp_client and MCPToolNode."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from app.contracts import Envelope, ErrorCode, ExecutionStatus, TriggerPayload, TriggerType
from app.contracts.params import McpToolParams
from app.engine import WorkflowEngine
from app.mcp_client import (
    call_saved_tool,
    call_tool,
    discover_tools,
    extract_mcp_error_text,
)
from app.nodes.base import NodeContext, NodeFailure
from app.nodes.builtin import MCPToolNode
from app.url_safety import URLSafetyError


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _build_fake_mcp_app():
    mcp = FastMCP(
        "flowbridge-fake-mcp",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool()
    def triage_order(order_id: str, total: int) -> dict:
        """Classify an order by total amount."""
        return {"order_id": order_id, "priority": "review" if total > 1000 else "standard"}

    @mcp.tool()
    def fail_tool(reason: str) -> str:
        """Always raise to produce an MCP tool error result."""
        raise RuntimeError(f"tool failed: {reason}")

    return mcp.streamable_http_app()


def _fake_db_session(record):
    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def query(self, _model):
            return self

        def filter_by(self, **_kwargs):
            return self

        def first(self):
            return record

        def commit(self):
            pass

    return FakeSession


def _make_ctx(user_id=None, credentials=None) -> NodeContext:
    class UnusedCredentials:
        async def get(self, _cred_id: str) -> dict:
            return {"bearer_token": "super-secret-token-should-never-leak"}

    return NodeContext(
        execution_id=str(uuid4()),
        workflow_id=str(uuid4()),
        user_id=str(user_id or uuid4()),
        node_id="mcp",
        attempt=1,
        trigger=TriggerPayload(type=TriggerType.MANUAL, data={}),
        node_outputs={},
        credentials=credentials or UnusedCredentials(),
    )


def _sample_record(server_id, url: str, tools: list[dict] | None = None, credential_id=None):
    return SimpleNamespace(
        id=server_id,
        url=url,
        transport="streamable_http",
        credential_id=credential_id,
        tools_cache=tools
        if tools is not None
        else [
            {
                "name": "triage_order",
                "description": "",
                "input_schema": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}, "total": {"type": "integer"}},
                    "required": ["order_id", "total"],
                },
            },
            {
                "name": "fail_tool",
                "description": "",
                "input_schema": {
                    "type": "object",
                    "properties": {"reason": {"type": "string"}},
                    "required": ["reason"],
                },
            },
        ],
    )


def test_discover_and_call_tool_against_fake_mcp_server(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    mcp_app = _build_fake_mcp_app()
    original_async_client = httpx.AsyncClient

    def client_factory(**kwargs):
        return original_async_client(
            transport=httpx.ASGITransport(app=mcp_app),
            **kwargs,
        )

    monkeypatch.setattr("app.mcp_client.httpx.AsyncClient", client_factory)
    server = {"url": "http://127.0.0.1:8000/mcp", "transport": "streamable_http"}

    async def exercise():
        async with mcp_app.router.lifespan_context(mcp_app):
            tools = await discover_tools(server)
            ok_result = await call_tool(server, None, "triage_order", {"order_id": "ORD-1", "total": 1500})
            err_result = await call_tool(server, None, "fail_tool", {"reason": "boom"})
            return tools, ok_result, err_result

    tools, ok_result, err_result = asyncio.run(exercise())

    names = {tool["name"] for tool in tools}
    assert {"triage_order", "fail_tool"} <= names
    assert ok_result["is_error"] is False
    assert json.loads(ok_result["content"][0]["text"]) == {"order_id": "ORD-1", "priority": "review"}
    assert err_result["is_error"] is True


def test_call_saved_tool_validates_schema_and_handles_unreachable_server(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    user_id = uuid4()
    server_id = uuid4()
    closed_port = _free_port()
    fake_record = _sample_record(server_id, f"http://127.0.0.1:{closed_port}/mcp")
    ctx = _make_ctx(user_id=user_id)
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    with pytest.raises(NodeFailure) as bad_args:
        asyncio.run(call_saved_tool(ctx, str(server_id), "triage_order", {"order_id": "ORD-1"}))
    assert bad_args.value.code == ErrorCode.VALIDATION_ERROR

    with pytest.raises(NodeFailure) as unreachable:
        asyncio.run(call_saved_tool(ctx, str(server_id), "triage_order", {"order_id": "ORD-1", "total": 10}))
    assert unreachable.value.code == ErrorCode.MCP_ERROR
    assert unreachable.value.retryable is True


def test_mcp_tool_error_fails_node_non_retryable_with_truncated_text(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    monkeypatch.setenv("FLOWBRIDGE_MCP_ERROR_MAX_CHARS", "60")
    mcp_app = _build_fake_mcp_app()
    original_async_client = httpx.AsyncClient

    def client_factory(**kwargs):
        return original_async_client(
            transport=httpx.ASGITransport(app=mcp_app),
            **kwargs,
        )

    user_id = uuid4()
    server_id = uuid4()
    fake_record = _sample_record(
        server_id,
        "http://127.0.0.1:8000/mcp",
        credential_id=uuid4(),
    )
    monkeypatch.setattr("app.mcp_client.httpx.AsyncClient", client_factory)
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    workflow = {
        "schema_version": 1,
        "name": "MCP Error Test",
        "nodes": [
            {"id": "start", "type": "manual_trigger", "name": "Start"},
            {
                "id": "mcp",
                "type": "mcp_tool",
                "name": "Fail MCP",
                "params": {
                    "server_id": str(server_id),
                    "tool_name": "fail_tool",
                    "arguments": {"reason": "x" * 120},
                },
                "retry": {"max_attempts": 3, "backoff_seconds": 0, "backoff_multiplier": 1},
            },
        ],
        "edges": [{"id": "e1", "source": "start", "target": "mcp"}],
    }

    async def exercise():
        async with mcp_app.router.lifespan_context(mcp_app):
            return await WorkflowEngine().run(
                workflow,
                user_id=str(user_id),
                credentials=_make_ctx(user_id).credentials,
            )

    run_result = asyncio.run(exercise())

    assert run_result.status == ExecutionStatus.FAILED
    assert run_result.attempts["mcp"] == 1
    error = run_result.node_results["mcp"].error
    assert error is not None
    assert error.code == ErrorCode.MCP_ERROR
    assert error.retryable is False
    assert "fail_tool" in error.message
    assert error.message.endswith("...")
    assert "127.0.0.1" not in error.message
    assert "super-secret-token" not in error.message


def test_mcp_tool_node_also_fails_when_call_saved_tool_returns_is_error(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_MCP_ERROR_MAX_CHARS", "40")

    async def fake_call_saved_tool(_ctx, _server_id, _tool_name, _arguments):
        return {
            "content": [{"type": "text", "text": "inventory service rejected order " + ("z" * 80)}],
            "structured": None,
            "is_error": True,
        }

    monkeypatch.setattr("app.nodes.builtin.call_saved_tool", fake_call_saved_tool)
    with pytest.raises(NodeFailure) as exc_info:
        asyncio.run(
            MCPToolNode().execute(
                Envelope.empty(),
                McpToolParams(server_id=str(uuid4()), tool_name="create_order", arguments={}),
                _make_ctx(),
            )
        )

    assert exc_info.value.code == ErrorCode.MCP_ERROR
    assert exc_info.value.retryable is False
    assert "create_order" in exc_info.value.message
    assert exc_info.value.message.endswith("...")


def test_mcp_connection_error_retries_and_succeeds_on_recovery(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    user_id = uuid4()
    server_id = uuid4()
    fake_record = _sample_record(server_id, "http://127.0.0.1:8000/mcp")
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    calls = 0

    async def flaky_call_tool(_server, _credential, _tool_name, _arguments):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ExceptionGroup(
                "unhandled errors in a TaskGroup",
                [httpx.ConnectError("connection refused to http://127.0.0.1:8000/mcp")],
            )
        return {
            "content": [{"type": "text", "text": '{"ok": true}'}],
            "structured": {"ok": True},
            "is_error": False,
        }

    monkeypatch.setattr("app.mcp_client.call_tool", flaky_call_tool)
    workflow = {
        "schema_version": 1,
        "name": "MCP Retry Test",
        "nodes": [
            {"id": "start", "type": "manual_trigger", "name": "Start"},
            {
                "id": "mcp",
                "type": "mcp_tool",
                "name": "Retry MCP",
                "params": {
                    "server_id": str(server_id),
                    "tool_name": "triage_order",
                    "arguments": {"order_id": "ORD-1", "total": 50},
                },
                "retry": {"max_attempts": 3, "backoff_seconds": 0, "backoff_multiplier": 1},
            },
        ],
        "edges": [{"id": "e1", "source": "start", "target": "mcp"}],
    }

    run_result = asyncio.run(WorkflowEngine().run(workflow, user_id=str(user_id)))

    assert run_result.status == ExecutionStatus.SUCCESS
    assert calls == 2
    assert run_result.attempts["mcp"] == 2
    assert run_result.outputs["mcp"]["main"].first()["structured"] == {"ok": True}
    assert run_result.outputs["mcp"]["main"].first()["is_error"] is False


def test_mcp_connection_error_is_non_leaky_when_retries_exhausted(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    user_id = uuid4()
    server_id = uuid4()
    fake_record = _sample_record(server_id, "http://127.0.0.1:8000/mcp", credential_id=uuid4())
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    async def always_down(_server, _credential, _tool_name, _arguments):
        raise httpx.ConnectError("failed connecting to http://127.0.0.1:8000/mcp with super-secret-token")

    monkeypatch.setattr("app.mcp_client.call_tool", always_down)
    workflow = {
        "schema_version": 1,
        "name": "MCP Down Test",
        "nodes": [
            {"id": "start", "type": "manual_trigger", "name": "Start"},
            {
                "id": "mcp",
                "type": "mcp_tool",
                "name": "Down MCP",
                "params": {
                    "server_id": str(server_id),
                    "tool_name": "triage_order",
                    "arguments": {"order_id": "ORD-1", "total": 50},
                },
                "retry": {"max_attempts": 2, "backoff_seconds": 0, "backoff_multiplier": 1},
            },
        ],
        "edges": [{"id": "e1", "source": "start", "target": "mcp"}],
    }

    run_result = asyncio.run(
        WorkflowEngine().run(
            workflow,
            user_id=str(user_id),
            credentials=_make_ctx(user_id).credentials,
        )
    )

    assert run_result.status == ExecutionStatus.FAILED
    assert run_result.attempts["mcp"] == 2
    error = run_result.node_results["mcp"].error
    assert error is not None
    assert error.code == ErrorCode.MCP_ERROR
    assert error.retryable is True
    assert "127.0.0.1" not in error.message
    assert "super-secret-token" not in error.message


def test_mcp_protocol_error_is_not_retried(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    user_id = uuid4()
    server_id = uuid4()
    fake_record = _sample_record(server_id, "http://127.0.0.1:8000/mcp")
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    async def protocol_error(_server, _credential, _tool_name, _arguments):
        raise ValueError("malformed JSON-RPC response")

    monkeypatch.setattr("app.mcp_client.call_tool", protocol_error)
    workflow = {
        "schema_version": 1,
        "name": "MCP Protocol Error Test",
        "nodes": [
            {"id": "start", "type": "manual_trigger", "name": "Start"},
            {
                "id": "mcp",
                "type": "mcp_tool",
                "name": "Broken MCP",
                "params": {
                    "server_id": str(server_id),
                    "tool_name": "triage_order",
                    "arguments": {"order_id": "ORD-1", "total": 50},
                },
                "retry": {"max_attempts": 3, "backoff_seconds": 0, "backoff_multiplier": 1},
            },
        ],
        "edges": [{"id": "e1", "source": "start", "target": "mcp"}],
    }

    run_result = asyncio.run(WorkflowEngine().run(workflow, user_id=str(user_id)))

    assert run_result.status == ExecutionStatus.FAILED
    assert run_result.attempts["mcp"] == 1
    assert run_result.node_results["mcp"].error.code == ErrorCode.MCP_ERROR
    assert run_result.node_results["mcp"].error.retryable is False


def test_extract_mcp_error_text_handles_structured_and_empty_results():
    assert extract_mcp_error_text({"content": [], "structured": {"error": "bad input"}}) == "bad input"
    assert extract_mcp_error_text({"content": [], "structured": None}) == ""
    assert extract_mcp_error_text(
        {"content": [{"type": "text", "text": "line1\n  line2"}], "structured": None}
    ) == "line1 line2"


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://127.0.0.1:8000/mcp",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.12:8000/mcp",
        "http://[::1]:8000/mcp",
        "http://localhost:8000/mcp",
        "http://mcp-server:8080/mcp",
        "http://redis:6379/mcp",
        "http://host.docker.internal:8000/mcp",
        "http://tools.local:8000/mcp",
    ],
)
def test_mcp_call_time_blocks_private_and_docker_urls_by_default(monkeypatch, blocked_url):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false")
    server_id = uuid4()
    fake_record = _sample_record(server_id, blocked_url)
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    with pytest.raises(URLSafetyError):
        asyncio.run(discover_tools({"url": blocked_url, "transport": "streamable_http"}))

    with pytest.raises(NodeFailure) as failure:
        asyncio.run(
            call_saved_tool(
                _make_ctx(),
                str(server_id),
                "triage_order",
                {"order_id": "ORD-1", "total": 10},
            )
        )
    assert failure.value.code == ErrorCode.MCP_ERROR
    assert failure.value.retryable is False


def test_mcp_call_time_blocks_hostname_resolving_to_private_ip(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false")

    async def resolve_private(_host, _port):
        return [ipaddress.ip_address("93.184.216.34"), ipaddress.ip_address("10.0.0.7")]

    monkeypatch.setattr("app.url_safety.resolve_host_addresses", resolve_private)
    server_id = uuid4()
    fake_record = _sample_record(server_id, "https://mcp.example.com/mcp")
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    with pytest.raises(NodeFailure) as failure:
        asyncio.run(
            call_saved_tool(
                _make_ctx(),
                str(server_id),
                "triage_order",
                {"order_id": "ORD-1", "total": 10},
            )
        )
    assert failure.value.code == ErrorCode.MCP_ERROR
    assert failure.value.retryable is False
    assert "public IP" in failure.value.message


def test_mcp_call_time_allows_docker_hostname_when_flag_enabled(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    mcp_app = _build_fake_mcp_app()
    original_async_client = httpx.AsyncClient

    def client_factory(**kwargs):
        return original_async_client(
            transport=httpx.ASGITransport(app=mcp_app),
            **kwargs,
        )

    monkeypatch.setattr("app.mcp_client.httpx.AsyncClient", client_factory)
    server = {"url": "http://mcp-server:8080/mcp", "transport": "streamable_http"}

    async def exercise():
        async with mcp_app.router.lifespan_context(mcp_app):
            return await call_tool(server, None, "triage_order", {"order_id": "ORD-2", "total": 100})

    result = asyncio.run(exercise())
    assert result["is_error"] is False
    assert json.loads(result["content"][0]["text"]) == {"order_id": "ORD-2", "priority": "standard"}


def test_mcp_public_url_pins_resolved_ip_host_header_and_sni(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false")

    async def resolve_public(_host, _port):
        return [ipaddress.ip_address("93.184.216.34")]

    monkeypatch.setattr("app.url_safety.resolve_host_addresses", resolve_public)
    mcp_app = _build_fake_mcp_app()
    original_async_client = httpx.AsyncClient
    captured_requests: list[httpx.Request] = []

    class CapturingTransport(httpx.ASGITransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured_requests.append(request)
            return await super().handle_async_request(request)

    def client_factory(**kwargs):
        return original_async_client(
            transport=CapturingTransport(app=mcp_app),
            **kwargs,
        )

    monkeypatch.setattr("app.mcp_client.httpx.AsyncClient", client_factory)
    server = {"url": "https://mcp.example.com/mcp", "transport": "streamable_http"}

    async def exercise():
        async with mcp_app.router.lifespan_context(mcp_app):
            return await discover_tools(server)

    tools = asyncio.run(exercise())

    assert tools
    assert captured_requests
    assert all(req.url.host == "93.184.216.34" for req in captured_requests)
    assert all(req.headers.get("host") == "mcp.example.com" for req in captured_requests)
    assert all(req.extensions.get("sni_hostname") == "mcp.example.com" for req in captured_requests)


def test_call_saved_tool_refreshes_cache_once_on_unknown_tool_and_retries_validation(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    server_id = uuid4()
    fake_record = _sample_record(server_id, "http://127.0.0.1:8000/mcp", tools=[])
    fake_record.tools_refreshed_at = None
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    discover_calls = 0

    async def fake_discover(_server, _credential):
        nonlocal discover_calls
        discover_calls += 1
        return [
            {
                "name": "triage_order",
                "description": "Triage",
                "input_schema": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}, "total": {"type": "integer"}},
                    "required": ["order_id", "total"],
                },
            }
        ]

    async def fake_call_tool(_server, _credential, tool_name, arguments):
        return {
            "content": [{"type": "text", "text": f"{tool_name}:{arguments['order_id']}"}],
            "structured": {"ok": True},
            "is_error": False,
        }

    monkeypatch.setattr("app.mcp_client.discover_tools", fake_discover)
    monkeypatch.setattr("app.mcp_client.call_tool", fake_call_tool)

    result = asyncio.run(
        call_saved_tool(_make_ctx(), str(server_id), "triage_order", {"order_id": "ORD-9", "total": 50})
    )

    assert discover_calls == 1
    assert fake_record.tools_cache[0]["name"] == "triage_order"
    assert fake_record.tools_refreshed_at is not None
    assert result["structured"] == {"ok": True}


def test_call_saved_tool_refreshes_once_on_remote_unknown_tool_error_and_revalidates(monkeypatch):
    monkeypatch.setenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "true")
    server_id = uuid4()
    fake_record = _sample_record(server_id, "http://127.0.0.1:8000/mcp")
    fake_record.tools_refreshed_at = None
    monkeypatch.setattr("app.mcp_client.SessionLocal", _fake_db_session(fake_record))

    discover_calls = 0
    call_attempts = 0

    async def fake_discover(_server, _credential):
        nonlocal discover_calls
        discover_calls += 1
        # Server renamed/removed the tool -> refreshed list no longer includes triage_order.
        return [{"name": "renamed_order_tool", "description": "", "input_schema": {"type": "object"}}]

    async def remote_unknown(_server, _credential, _tool_name, _arguments):
        nonlocal call_attempts
        call_attempts += 1
        return {
            "content": [{"type": "text", "text": "Unknown tool: triage_order"}],
            "structured": None,
            "is_error": True,
        }

    monkeypatch.setattr("app.mcp_client.discover_tools", fake_discover)
    monkeypatch.setattr("app.mcp_client.call_tool", remote_unknown)

    with pytest.raises(NodeFailure) as failure:
        asyncio.run(
            call_saved_tool(_make_ctx(), str(server_id), "triage_order", {"order_id": "ORD-1", "total": 10})
        )

    assert call_attempts == 1
    assert discover_calls == 1
    assert failure.value.code == ErrorCode.VALIDATION_ERROR
    assert failure.value.retryable is False
    assert fake_record.tools_cache[0]["name"] == "renamed_order_tool"
    assert fake_record.tools_refreshed_at is not None


def test_mcp_stdio_transport_remains_unsupported():
    from fastapi.testclient import TestClient

    from app.database import User
    from app.main import app, get_current_user

    user = User(id=uuid4(), github_id=1, login="alice")
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        resp = TestClient(app).post(
            "/api/mcp-servers",
            json={"name": "Bad Stdio", "transport": "stdio", "url": "https://mcp.example.com/mcp"},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert resp.status_code == 422
