"""Small adapter around the official MCP Python client (Streamable HTTP and SSE only)."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator, TYPE_CHECKING
from uuid import UUID

import httpx
from jsonschema import ValidationError as JsonSchemaValidationError
from jsonschema import validate as validate_json_schema
from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client

from app.config import (
    mcp_connect_timeout_seconds,
    mcp_error_max_chars,
    mcp_read_timeout_seconds,
)
from app.contracts import ErrorCode
from app.database import MCPServerRecord, SessionLocal
from app.url_safety import URLSafetyError, ValidatedURL, validate_outbound_url

if TYPE_CHECKING:
    from app.nodes.base import NodeContext, NodeFailure


def _model_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=True)
    return dict(value)


def auth_headers(credential: dict[str, Any] | None) -> dict[str, str]:
    if not credential:
        return {}
    headers = credential.get("headers", {})
    result = {str(key): str(value) for key, value in headers.items()} if isinstance(headers, dict) else {}
    token = credential.get("bearer_token")
    if isinstance(token, str) and token and not any(key.lower() == "authorization" for key in result):
        result["Authorization"] = f"Bearer {token}"
    return result


async def validate_mcp_url(url: str) -> ValidatedURL:
    return await validate_outbound_url(
        url,
        allow_fragment=False,
        label="MCP server",
    )


def extract_mcp_error_text(result: dict[str, Any], *, max_chars: int | None = None) -> str:
    """Extract and truncate human-readable error text from an MCP tool result."""
    parts: list[str] = []
    content = result.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    parts.append(" ".join(text.split()))
            elif isinstance(block, str) and block.strip():
                parts.append(" ".join(block.split()))

    if not parts:
        structured = result.get("structured")
        if isinstance(structured, dict):
            for key in ("error", "message", "detail"):
                val = structured.get(key)
                if isinstance(val, str) and val.strip():
                    parts.append(" ".join(val.split()))
                    break

    combined = "; ".join(parts).strip()
    if not combined:
        return ""
    limit = mcp_error_max_chars() if max_chars is None else max(4, max_chars)
    if len(combined) <= limit:
        return combined
    return combined[: limit - 3].rstrip() + "..."


def mcp_tool_error_failure(result: dict[str, Any], *, tool_name: str | None = None) -> NodeFailure:
    """Build a clear, non-leaky, non-retryable NodeFailure for a tool-reported error."""
    from app.nodes.base import NodeFailure

    error_text = extract_mcp_error_text(result)
    prefix = f"MCP tool '{tool_name}' returned an error" if tool_name else "MCP tool returned an error"
    message = f"{prefix}: {error_text}" if error_text else prefix
    return NodeFailure(ErrorCode.MCP_ERROR, message, retryable=False)


def _is_connection_error(exc: BaseException, _seen: set[int] | None = None) -> bool:
    seen = set() if _seen is None else _seen
    if id(exc) in seen:
        return False
    seen.add(id(exc))

    if isinstance(exc, BaseExceptionGroup):
        return any(_is_connection_error(sub, seen) for sub in exc.exceptions)
    if isinstance(exc, (httpx.TransportError, httpx.TimeoutException, OSError, TimeoutError, ConnectionError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    if exc.__cause__ is not None and _is_connection_error(exc.__cause__, seen):
        return True
    return False


def _pinned_request_hooks(validated: ValidatedURL) -> dict[str, list[Any]]:
    if validated.resolved_ip is None:
        return {}

    async def enforce_pinned_target(request: httpx.Request) -> None:
        if request.url.host != validated.resolved_ip:
            raise URLSafetyError("MCP server redirected to an unvalidated host")
        if validated.sni_hostname is not None:
            request.extensions["sni_hostname"] = validated.sni_hostname

    return {"request": [enforce_pinned_target]}


def _prepare_headers(credential: dict[str, Any] | None, validated: ValidatedURL) -> dict[str, str]:
    headers = auth_headers(credential)
    if validated.host_header is not None:
        headers = {k: v for k, v in headers.items() if k.lower() != "host"}
        headers["Host"] = validated.host_header
    return headers


@asynccontextmanager
async def open_session(server: dict[str, Any], credential: dict[str, Any] | None = None) -> AsyncIterator[ClientSession]:
    validated = await validate_mcp_url(server["url"])
    headers = _prepare_headers(credential, validated)
    event_hooks = _pinned_request_hooks(validated)
    connect_timeout = mcp_connect_timeout_seconds()
    read_timeout = mcp_read_timeout_seconds()
    target_url = str(validated.request_url)

    client_kwargs: dict[str, Any] = {
        "trust_env": False,
        "follow_redirects": False,
    }
    if event_hooks:
        client_kwargs["event_hooks"] = event_hooks

    if server["transport"] == "streamable_http":
        async with httpx.AsyncClient(
            headers=headers,
            timeout=httpx.Timeout(connect_timeout, read=read_timeout),
            **client_kwargs,
        ) as http_client:
            transport = streamable_http_client(target_url, http_client=http_client)
            async with transport as (read_stream, write_stream, _get_session_id):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session
        return

    def sse_http_client_factory(
        headers: dict[str, str] | None = None,
        timeout: httpx.Timeout | None = None,
        auth: httpx.Auth | None = None,
    ) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = dict(client_kwargs)
        kwargs["timeout"] = timeout or httpx.Timeout(connect_timeout, read=read_timeout)
        if headers is not None:
            kwargs["headers"] = headers
        if auth is not None:
            kwargs["auth"] = auth
        return httpx.AsyncClient(**kwargs)

    transport = sse_client(
        url=target_url,
        headers=headers,
        timeout=connect_timeout,
        sse_read_timeout=read_timeout,
        httpx_client_factory=sse_http_client_factory,
    )
    async with transport as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


async def discover_tools(server: dict[str, Any], credential: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    async with open_session(server, credential) as session:
        response = await session.list_tools()
        tools = []
        for tool in response.tools:
            raw = _model_dict(tool)
            schema = raw.get("inputSchema", raw.get("input_schema", {"type": "object", "properties": {}}))
            tools.append({
                "name": raw.get("name", ""),
                "description": raw.get("description", "") or "",
                "input_schema": schema,
            })
        return tools


async def call_tool(
    server: dict[str, Any],
    credential: dict[str, Any] | None,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    async with open_session(server, credential) as session:
        result = await session.call_tool(tool_name, arguments)
        raw = _model_dict(result)
        content = raw.get("content", [])
        structured = raw.get("structuredContent", raw.get("structured_content"))
        return {
            "content": content,
            "structured": structured,
            "is_error": bool(raw.get("isError", raw.get("is_error", False))),
        }


def _is_unknown_tool_text(text: str) -> bool:
    lowered = text.lower()
    return "unknown tool" in lowered or "tool not found" in lowered


def _is_unknown_tool_exception(exc: BaseException) -> bool:
    return _is_unknown_tool_text(str(exc))


def _persist_refreshed_tools(
    server_id: UUID,
    user_id: UUID,
    tools: list[dict[str, Any]],
) -> None:
    with SessionLocal() as db:
        record = db.query(MCPServerRecord).filter_by(id=server_id, user_id=user_id).first()
        if record is not None:
            record.tools_cache = tools
            record.tools_refreshed_at = datetime.now(timezone.utc)
            db.commit()


async def _refresh_cached_tools(
    server: dict[str, Any],
    credential: dict[str, Any] | None,
    parsed_server_id: UUID,
    parsed_user_id: UUID,
) -> list[dict[str, Any]]:
    from app.nodes.base import NodeFailure

    try:
        refreshed = await discover_tools(server, credential)
    except URLSafetyError as exc:
        raise NodeFailure(ErrorCode.MCP_ERROR, str(exc), retryable=exc.retryable) from None
    except Exception as exc:
        if _is_connection_error(exc):
            raise NodeFailure(ErrorCode.MCP_ERROR, "Could not connect to MCP server", retryable=True) from exc
        raise NodeFailure(ErrorCode.MCP_ERROR, "Could not refresh MCP server tools", retryable=False) from exc
    _persist_refreshed_tools(parsed_server_id, parsed_user_id, refreshed)
    return refreshed


def _validate_tool_arguments(tools: list[dict[str, Any]], tool_name: str, arguments: dict[str, Any]) -> None:
    from app.nodes.base import NodeFailure

    tool = next((item for item in tools if item.get("name") == tool_name), None)
    if tool is None:
        raise NodeFailure(ErrorCode.VALIDATION_ERROR, "MCP tool is not in the server's cached tool list")
    try:
        validate_json_schema(arguments, tool.get("input_schema", {}))
    except JsonSchemaValidationError as exc:
        raise NodeFailure(ErrorCode.VALIDATION_ERROR, f"MCP tool arguments are invalid: {exc.message}") from exc


async def call_saved_tool(ctx: NodeContext, server_id: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from app.nodes.base import NodeFailure

    try:
        parsed_server_id = UUID(server_id)
    except ValueError:
        raise NodeFailure(ErrorCode.VALIDATION_ERROR, "MCP server id is invalid") from None
    parsed_user_id = UUID(ctx.user_id)
    with SessionLocal() as db:
        record = db.query(MCPServerRecord).filter_by(id=parsed_server_id, user_id=parsed_user_id).first()
        if record is None:
            raise NodeFailure(ErrorCode.CREDENTIAL_ERROR, "MCP server is unavailable")
        server = {"id": str(record.id), "url": record.url, "transport": record.transport}
        credential_id = str(record.credential_id) if record.credential_id else None
        tools = list(record.tools_cache or [])

    refreshed = False
    credential: dict[str, Any] | None = None
    credential_loaded = False

    async def load_credential() -> dict[str, Any] | None:
        nonlocal credential, credential_loaded
        if not credential_loaded:
            credential = await ctx.credentials.get(credential_id) if credential_id else None
            credential_loaded = True
        return credential

    try:
        await validate_mcp_url(server["url"])
    except URLSafetyError as exc:
        raise NodeFailure(ErrorCode.MCP_ERROR, str(exc), retryable=exc.retryable) from None

    tool = next((item for item in tools if item.get("name") == tool_name), None)
    if tool is None:
        tools = await _refresh_cached_tools(server, await load_credential(), parsed_server_id, parsed_user_id)
        refreshed = True

    _validate_tool_arguments(tools, tool_name, arguments)
    cred = await load_credential()

    while True:
        try:
            result = await call_tool(server, cred, tool_name, arguments)
        except NodeFailure:
            raise
        except URLSafetyError as exc:
            raise NodeFailure(ErrorCode.MCP_ERROR, str(exc), retryable=exc.retryable) from None
        except Exception as exc:
            if not refreshed and _is_unknown_tool_exception(exc):
                tools = await _refresh_cached_tools(server, cred, parsed_server_id, parsed_user_id)
                refreshed = True
                _validate_tool_arguments(tools, tool_name, arguments)
                continue
            if _is_connection_error(exc):
                raise NodeFailure(ErrorCode.MCP_ERROR, "Could not connect to MCP server", retryable=True) from exc
            raise NodeFailure(ErrorCode.MCP_ERROR, "MCP tool call failed", retryable=False) from exc

        if result.get("is_error"):
            error_text = extract_mcp_error_text(result)
            if not refreshed and _is_unknown_tool_text(error_text):
                tools = await _refresh_cached_tools(server, cred, parsed_server_id, parsed_user_id)
                refreshed = True
                _validate_tool_arguments(tools, tool_name, arguments)
                continue
            raise mcp_tool_error_failure(result, tool_name=tool_name)
        return result
