"""Execution history, inspection, and cancellation endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database import ExecutionRecord, NodeRunRecord, User, WorkflowRecord, get_db
from app.routers.common import get_current_user, public_execution, public_node_run

router = APIRouter()


@router.get("/workflows/{workflow_id}/executions", tags=["executions"])
def list_workflow_executions(
    workflow_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    owned_workflow = db.scalar(
        select(WorkflowRecord.id).where(
            WorkflowRecord.id == workflow_id,
            WorkflowRecord.user_id == user.id,
        )
    )
    if owned_workflow is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    executions = db.scalars(
        select(ExecutionRecord)
        .where(
            ExecutionRecord.workflow_id == workflow_id,
            ExecutionRecord.user_id == user.id,
        )
        .order_by(ExecutionRecord.queued_at.desc())
        .limit(limit)
    ).all()
    return {"items": [public_execution(execution) for execution in executions]}


@router.get("/executions/{execution_id}", tags=["executions"])
def get_execution(
    execution_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    execution = db.scalar(
        select(ExecutionRecord).where(
            ExecutionRecord.id == execution_id,
            ExecutionRecord.user_id == user.id,
        )
    )
    if execution is None:
        raise HTTPException(status_code=404, detail="execution not found")
    node_runs = db.scalars(
        select(NodeRunRecord)
        .join(ExecutionRecord, NodeRunRecord.execution_id == ExecutionRecord.id)
        .where(
            NodeRunRecord.execution_id == execution.id,
            ExecutionRecord.user_id == user.id,
        )
        .order_by(NodeRunRecord.node_id, NodeRunRecord.attempt)
    ).all()
    result = public_execution(execution)
    result["node_runs"] = [public_node_run(node_run) for node_run in node_runs]
    return result


@router.post("/executions/{execution_id}/cancel", tags=["executions"])
def cancel_execution(
    execution_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    updated = db.scalar(
        update(ExecutionRecord)
        .where(
            ExecutionRecord.id == execution_id,
            ExecutionRecord.user_id == user.id,
            ExecutionRecord.status.in_(("queued", "running")),
        )
        .values(status="cancelled", finished_at=datetime.now(timezone.utc))
        .returning(ExecutionRecord)
    )
    if updated is None:
        existing = db.scalar(
            select(ExecutionRecord).where(
                ExecutionRecord.id == execution_id,
                ExecutionRecord.user_id == user.id,
            )
        )
        if existing is None:
            raise HTTPException(status_code=404, detail="execution not found")
        raise HTTPException(
            status_code=409,
            detail={
                "code": "INVALID_STATE",
                "message": f"execution in status '{existing.status}' cannot be cancelled",
            },
        )
    db.commit()
    db.refresh(updated)
    return public_execution(updated)
