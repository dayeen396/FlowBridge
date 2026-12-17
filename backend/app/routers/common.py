"""Shared API dependencies, serializers, validation, and queueing helpers."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import (
    NodeType,
    ValidationIssue,
    Workflow,
    WorkflowValidationError,
)
from app.database import (
    CredentialRecord,
    ExecutionRecord,
    MCPServerRecord,
    NodeRunRecord,
    User,
    WorkflowRecord,
    get_db,
)
from app.worker import celery_app

logger = logging.getLogger("flowbridge.api")
WEBHOOK_MAX_BODY_BYTES = max(1024, int(os.getenv("FLOWBRIDGE_WEBHOOK_MAX_BODY_BYTES", str(1_048_576))))


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    user_id = request.session.get("user_id")
    if not isinstance(user_id, str):
        raise HTTPException(status_code=401, detail="authentication required")
    try:
        parsed_user_id = UUID(user_id)
    except ValueError:
        request.session.clear()
        raise HTTPException(status_code=401, detail="authentication required") from None
    user = db.get(User, parsed_user_id)
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="authentication required")
    return user


def public_user(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "github_id": user.github_id,
        "login": user.login,
        "name": user.name,
        "email": user.email,
        "avatar_url": user.avatar_url,
    }


def public_workflow(workflow: WorkflowRecord, *, include_definition: bool) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": str(workflow.id),
        "name": workflow.name,
        "description": workflow.description,
        "version": workflow.version,
        "is_active": workflow.is_active,
        "created_at": workflow.created_at.isoformat(),
        "updated_at": workflow.updated_at.isoformat(),
    }
    if include_definition:
        result["definition"] = workflow.definition
        result["webhook_url"] = f"/api/hooks/{workflow.webhook_token}"
        result["webhook_token"] = workflow.webhook_token
    return result


def public_node_run(node_run: NodeRunRecord) -> dict[str, Any]:
    return {
        "id": str(node_run.id),
        "node_id": node_run.node_id,
        "node_type": node_run.node_type,
        "node_name": node_run.node_name,
        "attempt": node_run.attempt,
        "status": node_run.status,
        "input": node_run.input_data,
        "output": node_run.output_data,
        "error": node_run.error,
        "started_at": node_run.started_at.isoformat() if node_run.started_at else None,
        "finished_at": node_run.finished_at.isoformat() if node_run.finished_at else None,
        "duration_ms": node_run.duration_ms,
    }


def public_execution(execution: ExecutionRecord) -> dict[str, Any]:
    return {
        "id": str(execution.id),
        "workflow_id": str(execution.workflow_id),
        "status": execution.status,
        "trigger_type": execution.trigger_type,
        "trigger_payload": execution.trigger_payload,
        "error": execution.error,
        "queued_at": execution.queued_at.isoformat(),
        "started_at": execution.started_at.isoformat() if execution.started_at else None,
        "finished_at": execution.finished_at.isoformat() if execution.finished_at else None,
    }


def public_mcp_server(record: MCPServerRecord) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "name": record.name,
        "transport": record.transport,
        "url": record.url,
        "credential_id": str(record.credential_id) if record.credential_id else None,
        "tools_cache": record.tools_cache or [],
        "tools_refreshed_at": record.tools_refreshed_at.isoformat() if record.tools_refreshed_at else None,
    }


def is_expression(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "}}" in value)


def parse_uuid(value: Any) -> UUID | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def validate_workflow_references(workflow: Workflow, db: Session, user_id: UUID) -> None:
    email_nodes = [n for n in workflow.nodes if n.type == NodeType.SEND_EMAIL]
    mcp_nodes = [n for n in workflow.nodes if n.type == NodeType.MCP_TOOL]
    if not email_nodes and not mcp_nodes:
        return

    cred_ids = {
        parsed
        for n in email_nodes
        if not is_expression(n.params.get("credential_id"))
        for parsed in [parse_uuid(n.params.get("credential_id"))]
        if parsed is not None
    }
    server_ids = {
        parsed
        for n in mcp_nodes
        if not is_expression(n.params.get("server_id"))
        for parsed in [parse_uuid(n.params.get("server_id"))]
        if parsed is not None
    }

    owned_smtp_ids: set[UUID] = set()
    if cred_ids:
        owned_smtp_ids = set(
            db.scalars(
                select(CredentialRecord.id).where(
                    CredentialRecord.id.in_(cred_ids),
                    CredentialRecord.user_id == user_id,
                    CredentialRecord.type == "smtp",
                )
            ).all()
        )

    owned_servers: dict[UUID, MCPServerRecord] = {}
    if server_ids:
        owned_servers = {
            record.id: record
            for record in db.scalars(
                select(MCPServerRecord).where(
                    MCPServerRecord.id.in_(server_ids),
                    MCPServerRecord.user_id == user_id,
                )
            ).all()
        }

    issues: list[ValidationIssue] = []
    for node in email_nodes:
        cred_raw = node.params.get("credential_id")
        if is_expression(cred_raw):
            continue
        cred_uuid = parse_uuid(cred_raw)
        if cred_uuid is None or cred_uuid not in owned_smtp_ids:
            issues.append(
                ValidationIssue(
                    "MISSING_CREDENTIAL",
                    f"'{node.name}' references an unavailable SMTP credential",
                    node_id=node.id,
                )
            )

    for node in mcp_nodes:
        server_raw = node.params.get("server_id")
        if is_expression(server_raw):
            continue
        server_uuid = parse_uuid(server_raw)
        if server_uuid is None or server_uuid not in owned_servers:
            issues.append(
                ValidationIssue(
                    "MISSING_MCP_SERVER",
                    f"'{node.name}' references an unavailable MCP server",
                    node_id=node.id,
                )
            )
            continue
        tool_raw = node.params.get("tool_name")
        if is_expression(tool_raw):
            continue
        server = owned_servers[server_uuid]
        cached_tools = {
            tool.get("name")
            for tool in (server.tools_cache or [])
            if isinstance(tool, dict)
        }
        if not isinstance(tool_raw, str) or not tool_raw.strip() or tool_raw not in cached_tools:
            issues.append(
                ValidationIssue(
                    "UNKNOWN_MCP_TOOL",
                    f"'{node.name}' references tool '{tool_raw or ''}' which is not cached on MCP server '{server.name}'",
                    node_id=node.id,
                )
            )

    if issues:
        raise WorkflowValidationError(issues)


def enqueue_execution(db: Session, execution: ExecutionRecord, user_id: UUID) -> None:
    try:
        celery_app.send_task("app.worker.run_execution", args=[str(execution.id), str(user_id)])
    except Exception:
        logger.exception("Could not enqueue execution %s", execution.id)
        execution.status = "failed"
        execution.error = {
            "code": "INTERNAL",
            "message": "execution could not be queued",
            "retryable": False,
            "details": {},
        }
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=503, detail="execution could not be queued") from None
