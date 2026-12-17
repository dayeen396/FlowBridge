"""MCP server registration, refresh, and tool cache endpoints."""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.credentials import DatabaseCredentialStore
from app.database import CredentialRecord, MCPServerRecord, SessionLocal, User, get_db
from app.mcp_client import discover_tools, validate_mcp_url
from app.routers.common import get_current_user, public_mcp_server
from app.url_safety import URLSafetyError

logger = logging.getLogger("flowbridge.api")
router = APIRouter()


class MCPServerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    transport: Literal["streamable_http", "sse"]
    url: str
    credential_id: UUID | None = None

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError("URL must be an HTTP(S) URL without embedded credentials or a fragment")
        return value


def _get_session_local():
    main_mod = sys.modules.get("app.main")
    return getattr(main_mod, "SessionLocal", SessionLocal) if main_mod is not None else SessionLocal


def _get_discover_tools():
    main_mod = sys.modules.get("app.main")
    return getattr(main_mod, "discover_tools", discover_tools) if main_mod is not None else discover_tools


async def _discover_for_user(
    user_id: UUID,
    url: str,
    transport: str,
    credential_id: UUID | None,
) -> list[dict[str, Any]]:
    try:
        await validate_mcp_url(url)
    except URLSafetyError as exc:
        if exc.retryable:
            logger.info("MCP URL resolution failed for user %s: %s", user_id, exc)
            raise HTTPException(status_code=502, detail="could not connect to MCP server or read its tools") from None
        raise HTTPException(status_code=422, detail=str(exc)) from None
    credential = None
    if credential_id is not None:
        session_factory = _get_session_local()
        with session_factory() as db:
            credential_record = db.scalar(
                select(CredentialRecord).where(
                    CredentialRecord.id == credential_id,
                    CredentialRecord.user_id == user_id,
                    CredentialRecord.type == "mcp_auth",
                )
            )
        if credential_record is None:
            raise HTTPException(status_code=422, detail="MCP auth credential was not found")
        credential = await DatabaseCredentialStore(str(user_id)).get(str(credential_id))
    discover_fn = _get_discover_tools()
    try:
        return await discover_fn({"url": url, "transport": transport}, credential)
    except HTTPException:
        raise
    except URLSafetyError as exc:
        if exc.retryable:
            logger.info("MCP URL resolution failed for user %s: %s", user_id, exc)
            raise HTTPException(status_code=502, detail="could not connect to MCP server or read its tools") from None
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except Exception as exc:
        logger.info("MCP discovery failed for user %s: %s", user_id, exc)
        raise HTTPException(status_code=502, detail="could not connect to MCP server or read its tools") from None


@router.get("/mcp-servers", tags=["mcp"])
def list_mcp_servers(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, list[dict[str, Any]]]:
    records = db.scalars(
        select(MCPServerRecord).where(MCPServerRecord.user_id == user.id).order_by(MCPServerRecord.name)
    ).all()
    return {"items": [public_mcp_server(record) for record in records]}


@router.post("/mcp-servers", status_code=201, tags=["mcp"])
async def create_mcp_server(
    payload: MCPServerRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if not payload.name.strip():
        raise HTTPException(status_code=422, detail="MCP server name is required")
    tools = await _discover_for_user(user.id, payload.url, payload.transport, payload.credential_id)
    record = MCPServerRecord(
        user_id=user.id,
        name=payload.name.strip(),
        transport=payload.transport,
        url=payload.url,
        credential_id=payload.credential_id,
        tools_cache=tools,
        tools_refreshed_at=datetime.now(timezone.utc),
    )
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="an MCP server with that name already exists") from None
    return public_mcp_server(record)


@router.delete("/mcp-servers/{server_id}", status_code=204, tags=["mcp"])
def delete_mcp_server(
    server_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    record = db.scalar(
        select(MCPServerRecord).where(MCPServerRecord.id == server_id, MCPServerRecord.user_id == user.id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@router.post("/mcp-servers/{server_id}/refresh", tags=["mcp"])
async def refresh_mcp_server(
    server_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    record = db.scalar(
        select(MCPServerRecord).where(MCPServerRecord.id == server_id, MCPServerRecord.user_id == user.id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    record.tools_cache = await _discover_for_user(user.id, record.url, record.transport, record.credential_id)
    record.tools_refreshed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(record)
    return public_mcp_server(record)


@router.get("/mcp-servers/{server_id}/tools", tags=["mcp"])
def list_mcp_server_tools(
    server_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    record = db.scalar(
        select(MCPServerRecord).where(MCPServerRecord.id == server_id, MCPServerRecord.user_id == user.id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    return record.tools_cache or []
