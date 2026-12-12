"""Integration tests for mcp_client against a local FastMCP Streamable HTTP server."""
from __future__ import annotations

import asyncio
import json
import socket
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from app.contracts import ErrorCode, TriggerPayload, TriggerType
from app.mcp_client import call_saved_tool, call_tool, discover_tools
from app.nodes.base import NodeContext, NodeFailure


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _build_fake_mcp_app():
    mcp = FastMCP("flowbridge-fake-mcp")

    @mcp.tool()
    def triage_order(order_id: str, total: int) -> dict:
        """Classify an order by total amount."""
        return {"order_id": order_id, "priority": "review" if total > 1000 else "standard"}

    @mcp.tool()
    def fail_tool(reason: str) -> str:
        """Always raise to produce an MCP tool error result."""
        raise RuntimeError(f"tool failed: {reason}")

    return mcp.streamable_http_app()


def test_discover_and_call_tool_against_fake_mcp_server(monkeypatch):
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
    user_id = uuid4()
    server_id = uuid4()
    closed_port = _free_port()
    fake_record = SimpleNamespace(
        id=server_id,
        url=f"http://127.0.0.1:{closed_port}/mcp",
        transport="streamable_http",
        credential_id=None,
        tools_cache=[
            {
                "name": "triage_order",
                "description": "",
                "input_schema": {
                    "type": "object",
                    "properties": {"order_id": {"type": "string"}, "total": {"type": "integer"}},
                    "required": ["order_id", "total"],
                },
            }
        ],
    )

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
            return fake_record

    class UnusedCredentials:
        async def get(self, _cred_id: str) -> dict:
            return {}

    ctx = NodeContext(
        execution_id=str(uuid4()),
        workflow_id=str(uuid4()),
        user_id=str(user_id),
        node_id="mcp",
        attempt=1,
        trigger=TriggerPayload(type=TriggerType.MANUAL, data={}),
        node_outputs={},
        credentials=UnusedCredentials(),
    )
    monkeypatch.setattr("app.mcp_client.SessionLocal", lambda: FakeSession())

    with pytest.raises(NodeFailure) as bad_args:
        asyncio.run(call_saved_tool(ctx, str(server_id), "triage_order", {"order_id": "ORD-1"}))
    assert bad_args.value.code == ErrorCode.VALIDATION_ERROR

    with pytest.raises(NodeFailure) as unreachable:
        asyncio.run(call_saved_tool(ctx, str(server_id), "triage_order", {"order_id": "ORD-1", "total": 10}))
    assert unreachable.value.code == ErrorCode.MCP_ERROR
    assert unreachable.value.retryable is True
