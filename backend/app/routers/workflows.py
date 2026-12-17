"""Workflow CRUD, manual run, webhook token rotation, and portable export/import endpoints."""
from __future__ import annotations

import copy
import json
import logging
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.contracts import (
    NODE_TYPE_SPECS,
    NodeType,
    TriggerPayload,
    TriggerType,
    ValidationIssue,
    Workflow,
    WorkflowValidationError,
    node_catalog,
    parse_workflow,
)
from app.database import (
    CredentialRecord,
    ExecutionRecord,
    MCPServerRecord,
    User,
    WorkflowRecord,
    get_db,
)
from app.rate_limit import DEFAULT_RATE_LIMIT_WORKFLOW_RUN, rate_limit
from app.routers.common import (
    enqueue_execution,
    get_current_user,
    is_expression,
    parse_uuid,
    public_workflow,
    validate_workflow_references,
)

logger = logging.getLogger("flowbridge.api")
router = APIRouter()


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any] | None = None


class ActiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


@lru_cache(maxsize=1)
def _workflow_schema_validator() -> Draft202012Validator:
    schema_path = Path(__file__).resolve().parents[3] / "contracts" / "workflow.schema.json"
    if schema_path.exists():
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    else:
        schema = Workflow.model_json_schema()
    return Draft202012Validator(schema)


def _strip_workflow_references_for_export(
    definition: dict[str, Any], db: Session, user_id: UUID
) -> dict[str, Any]:
    exported = copy.deepcopy(definition)
    nodes = exported.get("nodes", [])
    cred_uuids = {
        parsed
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.SEND_EMAIL.value
        for params in [node.get("params") or {}]
        if not is_expression(params.get("credential_id"))
        for parsed in [parse_uuid(params.get("credential_id"))]
        if parsed is not None
    }
    server_uuids = {
        parsed
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.MCP_TOOL.value
        for params in [node.get("params") or {}]
        if not is_expression(params.get("server_id"))
        for parsed in [parse_uuid(params.get("server_id"))]
        if parsed is not None
    }

    cred_names: dict[UUID, str] = {}
    if cred_uuids:
        for record in db.scalars(
            select(CredentialRecord).where(
                CredentialRecord.id.in_(cred_uuids),
                CredentialRecord.user_id == user_id,
            )
        ).all():
            cred_names[record.id] = record.name

    server_names: dict[UUID, str] = {}
    if server_uuids:
        for record in db.scalars(
            select(MCPServerRecord).where(
                MCPServerRecord.id.in_(server_uuids),
                MCPServerRecord.user_id == user_id,
            )
        ).all():
            server_names[record.id] = record.name

    for node in nodes:
        if not isinstance(node, dict):
            continue
        params = node.get("params")
        if not isinstance(params, dict):
            continue
        if node.get("type") == NodeType.SEND_EMAIL.value:
            raw_cred = params.get("credential_id")
            if raw_cred is not None and not is_expression(raw_cred):
                parsed = parse_uuid(raw_cred)
                params.pop("credential_id", None)
                params["credential_name"] = cred_names.get(parsed, "") if parsed else ""
        elif node.get("type") == NodeType.MCP_TOOL.value:
            raw_server = params.get("server_id")
            if raw_server is not None and not is_expression(raw_server):
                parsed = parse_uuid(raw_server)
                params.pop("server_id", None)
                params["server_name"] = server_names.get(parsed, "") if parsed else ""

    return exported


def _resolve_imported_workflow_references(
    definition: dict[str, Any], db: Session, user_id: UUID
) -> dict[str, Any]:
    resolved = copy.deepcopy(definition)
    nodes = resolved.get("nodes", [])

    cred_name_set = {
        params["credential_name"].strip()
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.SEND_EMAIL.value
        for params in [node.get("params") or {}]
        if isinstance(params.get("credential_name"), str) and params["credential_name"].strip()
    }
    server_name_set = {
        params["server_name"].strip()
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.MCP_TOOL.value
        for params in [node.get("params") or {}]
        if isinstance(params.get("server_name"), str) and params["server_name"].strip()
    }
    raw_cred_uuids = {
        parsed
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.SEND_EMAIL.value
        for params in [node.get("params") or {}]
        if not is_expression(params.get("credential_id"))
        for parsed in [parse_uuid(params.get("credential_id"))]
        if parsed is not None
    }
    raw_server_uuids = {
        parsed
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.MCP_TOOL.value
        for params in [node.get("params") or {}]
        if not is_expression(params.get("server_id"))
        for parsed in [parse_uuid(params.get("server_id"))]
        if parsed is not None
    }

    owned_creds_by_name: dict[str, UUID] = {}
    if cred_name_set:
        for record in db.scalars(
            select(CredentialRecord).where(
                CredentialRecord.user_id == user_id,
                CredentialRecord.type == "smtp",
                CredentialRecord.name.in_(cred_name_set),
            )
        ).all():
            owned_creds_by_name[record.name] = record.id

    owned_servers_by_name: dict[str, UUID] = {}
    if server_name_set:
        for record in db.scalars(
            select(MCPServerRecord).where(
                MCPServerRecord.user_id == user_id,
                MCPServerRecord.name.in_(server_name_set),
            )
        ).all():
            owned_servers_by_name[record.name] = record.id

    owned_cred_ids: set[UUID] = set()
    if raw_cred_uuids:
        owned_cred_ids = set(
            db.scalars(
                select(CredentialRecord.id).where(
                    CredentialRecord.user_id == user_id,
                    CredentialRecord.type == "smtp",
                    CredentialRecord.id.in_(raw_cred_uuids),
                )
            ).all()
        )

    owned_server_ids: set[UUID] = set()
    if raw_server_uuids:
        owned_server_ids = set(
            db.scalars(
                select(MCPServerRecord.id).where(
                    MCPServerRecord.user_id == user_id,
                    MCPServerRecord.id.in_(raw_server_uuids),
                )
            ).all()
        )

    for node in nodes:
        if not isinstance(node, dict):
            continue
        params = node.get("params")
        if not isinstance(params, dict):
            continue
        if node.get("type") == NodeType.SEND_EMAIL.value:
            if "credential_name" in params:
                name = params.pop("credential_name")
                matched = owned_creds_by_name.get(name.strip()) if isinstance(name, str) else None
                params["credential_id"] = str(matched) if matched else ""
            elif "credential_id" in params and not is_expression(params["credential_id"]):
                parsed = parse_uuid(params["credential_id"])
                if parsed is None or parsed not in owned_cred_ids:
                    params["credential_id"] = ""
        elif node.get("type") == NodeType.MCP_TOOL.value:
            if "server_name" in params:
                name = params.pop("server_name")
                matched = owned_servers_by_name.get(name.strip()) if isinstance(name, str) else None
                params["server_id"] = str(matched) if matched else ""
            elif "server_id" in params and not is_expression(params["server_id"]):
                parsed = parse_uuid(params["server_id"])
                if parsed is None or parsed not in owned_server_ids:
                    params["server_id"] = ""

    return resolved


@router.get("/node-types", tags=["workflows"])
def get_node_types() -> list[dict[str, Any]]:
    return node_catalog()


@router.get("/workflows", tags=["workflows"])
def list_workflows(
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    offset = 0
    if cursor is not None:
        try:
            offset = int(cursor)
            if offset < 0:
                raise ValueError
        except ValueError:
            raise HTTPException(status_code=422, detail="cursor must be a non-negative integer") from None
    workflows = db.scalars(
        select(WorkflowRecord)
        .where(WorkflowRecord.user_id == user.id)
        .order_by(WorkflowRecord.updated_at.desc(), WorkflowRecord.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    has_more = len(workflows) > limit
    page = workflows[:limit]
    return {
        "items": [public_workflow(item, include_definition=False) for item in page],
        "next_cursor": str(offset + limit) if has_more else None,
    }


@router.post("/workflows", status_code=201, tags=["workflows"])
def create_workflow(
    definition: dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    workflow = parse_workflow(definition)
    validate_workflow_references(workflow, db, user.id)
    record = WorkflowRecord(
        user_id=user.id,
        name=workflow.name,
        description=workflow.description,
        definition=workflow.model_dump(mode="json"),
        schema_version=workflow.schema_version,
        webhook_token=secrets.token_urlsafe(32),
    )
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not create workflow")
        raise HTTPException(status_code=503, detail="could not save workflow") from None
    return public_workflow(record, include_definition=True)


@router.post("/workflows/import", status_code=201, tags=["workflows"])
def import_workflow(
    definition: dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    validator = _workflow_schema_validator()
    schema_errors = sorted(validator.iter_errors(definition), key=lambda err: list(err.absolute_path))
    if schema_errors:
        issues = [
            ValidationIssue(
                "SCHEMA_ERROR",
                f"{'.'.join(str(part) for part in err.absolute_path) or 'workflow'}: {err.message}",
            )
            for err in schema_errors
        ]
        raise WorkflowValidationError(issues)

    resolved_definition = _resolve_imported_workflow_references(definition, db, user.id)
    workflow = parse_workflow(resolved_definition)
    record = WorkflowRecord(
        user_id=user.id,
        name=workflow.name,
        description=workflow.description,
        definition=workflow.model_dump(mode="json"),
        schema_version=workflow.schema_version,
        webhook_token=secrets.token_urlsafe(32),
    )
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not import workflow")
        raise HTTPException(status_code=503, detail="could not save workflow") from None
    return public_workflow(record, include_definition=True)


@router.get("/workflows/{workflow_id}/export", tags=["workflows"])
def export_workflow(
    workflow_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    record = db.scalar(
        select(WorkflowRecord).where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    return _strip_workflow_references_for_export(record.definition, db, user.id)


@router.get("/workflows/{workflow_id}", tags=["workflows"])
def get_workflow(
    workflow_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    record = db.scalar(
        select(WorkflowRecord).where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    return public_workflow(record, include_definition=True)


@router.put("/workflows/{workflow_id}", tags=["workflows"])
def update_workflow(
    workflow_id: UUID,
    payload: dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    definition = dict(payload)
    version = definition.pop("version", None)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise HTTPException(status_code=422, detail="body must include a positive integer version")
    workflow = parse_workflow(definition)
    validate_workflow_references(workflow, db, user.id)
    record = db.scalar(
        update(WorkflowRecord)
        .where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
            WorkflowRecord.version == version,
        )
        .values(
            name=workflow.name,
            description=workflow.description,
            definition=workflow.model_dump(mode="json"),
            schema_version=workflow.schema_version,
            version=WorkflowRecord.version + 1,
            updated_at=func.now(),
        )
        .returning(WorkflowRecord)
    )
    if record is None:
        exists = db.scalar(
            select(WorkflowRecord.id).where(
                WorkflowRecord.id == workflow_id,
                WorkflowRecord.user_id == user.id,
            )
        )
        if exists is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        raise HTTPException(status_code=409, detail="workflow version is stale")
    db.commit()
    db.refresh(record)
    return public_workflow(record, include_definition=True)


@router.delete("/workflows/{workflow_id}", status_code=204, tags=["workflows"])
def delete_workflow(
    workflow_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    record = db.scalar(
        select(WorkflowRecord).where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@router.patch("/workflows/{workflow_id}/active", tags=["workflows"])
def set_workflow_active(
    workflow_id: UUID,
    payload: ActiveRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    record = db.scalar(
        select(WorkflowRecord).where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
        )
    )
    if record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    record.is_active = payload.is_active
    db.commit()
    db.refresh(record)
    return public_workflow(record, include_definition=True)


@router.post(
    "/workflows/{workflow_id}/run",
    status_code=202,
    tags=["executions"],
    dependencies=[Depends(rate_limit("workflow_run", "FLOWBRIDGE_RATE_LIMIT_WORKFLOW_RUN", DEFAULT_RATE_LIMIT_WORKFLOW_RUN))],
)
def run_workflow(
    workflow_id: UUID,
    body: RunRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    workflow_record = db.scalar(
        select(WorkflowRecord).where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
        )
    )
    if workflow_record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    workflow = parse_workflow(workflow_record.definition)
    validate_workflow_references(workflow, db, user.id)
    trigger = next(node for node in workflow.nodes if NODE_TYPE_SPECS[node.type].is_trigger)
    if trigger.type != NodeType.MANUAL_TRIGGER:
        raise HTTPException(status_code=422, detail="workflow does not have a manual trigger")
    payload_data = body.data if body is not None and body.data is not None else trigger.params.get("sample_data", {})
    if not isinstance(payload_data, dict):
        raise HTTPException(status_code=422, detail="manual trigger data must be an object")
    trigger_payload = TriggerPayload(type=TriggerType.MANUAL, data=payload_data)
    execution = ExecutionRecord(
        workflow_id=workflow_record.id,
        user_id=user.id,
        status="queued",
        trigger_type=trigger_payload.type.value,
        trigger_payload=trigger_payload.model_dump(mode="json"),
        definition_snapshot=workflow.model_dump(mode="json"),
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)

    enqueue_execution(db, execution, user.id)
    return {"execution_id": str(execution.id)}


@router.post("/workflows/{workflow_id}/webhook-token/rotate", tags=["workflows"])
def rotate_webhook_token(
    workflow_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    record = db.scalar(
        select(WorkflowRecord).where(WorkflowRecord.id == workflow_id, WorkflowRecord.user_id == user.id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    record.webhook_token = secrets.token_urlsafe(32)
    db.commit()
    return {"webhook_url": f"/api/hooks/{record.webhook_token}", "webhook_token": record.webhook_token}
