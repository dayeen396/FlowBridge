"""Public webhook trigger delivery endpoint."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.contracts import NODE_TYPE_SPECS, NodeType, TriggerPayload, TriggerType, parse_workflow
from app.database import ExecutionRecord, WorkflowRecord, get_db
from app.rate_limit import DEFAULT_RATE_LIMIT_WEBHOOK, rate_limit
from app.routers.common import WEBHOOK_MAX_BODY_BYTES, enqueue_execution

router = APIRouter()


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail={"code": "PAYLOAD_TOO_LARGE", "message": "webhook body exceeds 1 MB limit"},
                )
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail={"code": "PAYLOAD_TOO_LARGE", "message": "webhook body exceeds 1 MB limit"},
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.api_route(
    "/hooks/{token}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    status_code=202,
    tags=["triggers"],
    dependencies=[Depends(rate_limit("webhook", "FLOWBRIDGE_RATE_LIMIT_WEBHOOK", DEFAULT_RATE_LIMIT_WEBHOOK))],
)
async def webhook_trigger(token: str, request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    workflow_record = db.scalar(
        select(WorkflowRecord).where(WorkflowRecord.webhook_token == token, WorkflowRecord.is_active.is_(True))
    )
    if workflow_record is None:
        raise HTTPException(status_code=404, detail="webhook not found")
    workflow = parse_workflow(workflow_record.definition)
    trigger = next(node for node in workflow.nodes if NODE_TYPE_SPECS[node.type].is_trigger)
    if trigger.type != NodeType.WEBHOOK:
        raise HTTPException(status_code=404, detail="webhook not found")
    allowed_method = trigger.params.get("http_method", "POST")
    if request.method != allowed_method:
        raise HTTPException(
            status_code=405,
            detail=f"webhook only accepts {allowed_method}",
            headers={"Allow": allowed_method},
        )
    raw_body = await _read_bounded_body(request, WEBHOOK_MAX_BODY_BYTES)
    if not raw_body:
        body_data: Any = {}
    else:
        try:
            body_data = json.loads(raw_body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            body_data = raw_body.decode("utf-8", errors="replace")
    payload = TriggerPayload(
        type=TriggerType.WEBHOOK,
        data={
            "method": request.method,
            "headers": dict(request.headers),
            "query": dict(request.query_params),
            "body": body_data,
        },
    )
    key = request.headers.get("Idempotency-Key")
    if key is not None and (not key.strip() or len(key) > 255):
        raise HTTPException(status_code=422, detail="Idempotency-Key must contain 1 to 255 characters")
    execution = ExecutionRecord(
        workflow_id=workflow_record.id,
        user_id=workflow_record.user_id,
        status="queued",
        trigger_type="webhook",
        trigger_payload=payload.model_dump(mode="json"),
        definition_snapshot=workflow.model_dump(mode="json"),
        idempotency_key=key,
    )
    db.add(execution)
    try:
        db.commit()
        db.refresh(execution)
    except IntegrityError:
        db.rollback()
        if key:
            existing = db.scalar(
                select(ExecutionRecord).where(
                    ExecutionRecord.workflow_id == workflow_record.id,
                    ExecutionRecord.idempotency_key == key,
                )
            )
            if existing is not None:
                return {"execution_id": str(existing.id)}
        raise HTTPException(status_code=503, detail="could not queue webhook") from None
    enqueue_execution(db, execution, workflow_record.user_id)
    return {"execution_id": str(execution.id)}
