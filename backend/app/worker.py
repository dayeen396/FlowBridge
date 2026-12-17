import os
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from celery import Celery
from celery.signals import worker_init
from sqlalchemy import delete, select, update

from app.config import (
    execution_retention_days,
    retention_batch_size,
    retention_cleanup_interval_seconds,
    validate_secret_key,
)
from app.contracts import ErrorCode, ExecutionStatus, NodeRunStatus, TriggerPayload, parse_workflow
from app.database import ExecutionRecord, NodeRunRecord, SessionLocal
from app.engine import WorkflowEngine
from app.credentials import DatabaseCredentialStore

logger = logging.getLogger("flowbridge.worker")

celery_app = Celery(
    "flowbridge",
    broker=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
)
TERMINAL_EXECUTION_STATUSES = (
    ExecutionStatus.SUCCESS.value,
    ExecutionStatus.FAILED.value,
    ExecutionStatus.CANCELLED.value,
)

celery_app.conf.update(
    task_default_queue="flowbridge",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "cleanup-expired-executions": {
            "task": "app.worker.cleanup_expired_executions",
            "schedule": retention_cleanup_interval_seconds(),
        }
    },
)


@worker_init.connect
def _validate_worker_startup(**_kwargs) -> None:
    validate_secret_key(logger=logger)


def _is_execution_cancelled(parsed_id: UUID, parsed_user_id: UUID) -> bool:
    with SessionLocal() as db:
        status = db.scalar(
            select(ExecutionRecord.status).where(
                ExecutionRecord.id == parsed_id,
                ExecutionRecord.user_id == parsed_user_id,
            )
        )
    return status == ExecutionStatus.CANCELLED.value


@celery_app.task(name="app.worker.run_execution")
def run_execution(execution_id: str, user_id: str) -> dict[str, str]:
    workflow = None
    try:
        parsed_id = UUID(execution_id)
        parsed_user_id = UUID(user_id)
    except ValueError:
        logger.error("Ignoring execution task with invalid execution or user UUID")
        return {"status": "invalid"}

    with SessionLocal() as db:
        execution = db.scalar(
            update(ExecutionRecord)
            .where(
                ExecutionRecord.id == parsed_id,
                ExecutionRecord.user_id == parsed_user_id,
                ExecutionRecord.status == "queued",
            )
            .values(status="running", started_at=datetime.now(timezone.utc))
            .returning(ExecutionRecord)
        )
        if execution is None:
            return {"status": "ignored"}
        definition = execution.definition_snapshot
        trigger_payload = execution.trigger_payload
        workflow_id = str(execution.workflow_id)
        user_id = str(execution.user_id)
        db.commit()

    try:
        workflow = parse_workflow(definition)
        run_timeout = max(1, int(os.getenv("FLOWBRIDGE_RUN_TIMEOUT_SECONDS", "3600")))
        run_result = asyncio.run(asyncio.wait_for(
            WorkflowEngine().run(
                workflow,
                TriggerPayload.model_validate(trigger_payload),
                execution_id=execution_id,
                workflow_id=workflow_id,
                user_id=user_id,
                credentials=DatabaseCredentialStore(user_id),
                is_cancelled=lambda: _is_execution_cancelled(parsed_id, parsed_user_id),
            ),
            timeout=run_timeout,
        ))
        final_status = run_result.status.value
        node_results = run_result.node_results
        attempt_results = run_result.attempt_results
        node_inputs = run_result.node_inputs
        node_statuses = run_result.node_statuses
    except asyncio.TimeoutError:
        logger.error("Execution %s exceeded its %ss run timeout", execution_id, run_timeout)
        final_status = ExecutionStatus.FAILED.value
        node_results = {}
        attempt_results = {}
        node_inputs = {}
        node_statuses = {}
        execution_error = {
            "code": ErrorCode.TIMEOUT.value,
            "message": f"execution exceeded its {run_timeout}s timeout",
            "retryable": False,
            "details": {},
        }
    except Exception:
        logger.exception("Execution %s failed before the engine returned a result", execution_id)
        final_status = ExecutionStatus.FAILED.value
        node_results = {}
        attempt_results = {}
        node_inputs = {}
        node_statuses = {}
        execution_error = {
            "code": ErrorCode.INTERNAL.value,
            "message": "execution failed unexpectedly",
            "retryable": False,
            "details": {},
        }
    else:
        failed_node = next(
            (
                node_result
                for node_result in node_results.values()
                if node_result.status == "failed"
            ),
            None,
        )
        execution_error = (
            failed_node.error.model_dump(mode="json")
            if final_status == ExecutionStatus.FAILED.value and failed_node and failed_node.error
            else None
        )

    node_by_id = {node.id: node for node in workflow.nodes} if workflow is not None else {}
    with SessionLocal() as db:
        execution_record = db.scalar(
            select(ExecutionRecord).where(
                ExecutionRecord.id == parsed_id,
                ExecutionRecord.user_id == parsed_user_id,
            )
        )
        if execution_record is None:
            logger.error("Execution %s disappeared while running", execution_id)
            return {"status": "missing"}

        finished_at = datetime.now(timezone.utc)
        for node_id, node in node_by_id.items():
            status = node_statuses.get(node_id, NodeRunStatus.SKIPPED)
            input_envelope = node_inputs.get(node_id)
            input_data = input_envelope.model_dump(mode="json") if input_envelope else None
            node_attempts = attempt_results.get(node_id, [])
            if not node_attempts:
                db.add(
                    NodeRunRecord(
                        execution_id=parsed_id,
                        node_id=node.id,
                        node_type=node.type.value,
                        node_name=node.name,
                        attempt=1,
                        status=status.value,
                        input_data=input_data,
                    )
                )
                continue
            for attempt, node_result in enumerate(node_attempts, start=1):
                db.add(
                    NodeRunRecord(
                        execution_id=parsed_id,
                        node_id=node.id,
                        node_type=node.type.value,
                        node_name=node.name,
                        attempt=attempt,
                        status=(
                            NodeRunStatus.SUCCESS.value
                            if node_result.status == "success"
                            else NodeRunStatus.FAILED.value
                        ),
                        input_data=input_data,
                        output_data=(
                            {
                                handle: envelope.model_dump(mode="json")
                                for handle, envelope in node_result.outputs.items()
                            }
                            if node_result.status == "success"
                            else None
                        ),
                        error=(
                            node_result.error.model_dump(mode="json")
                            if node_result.error is not None
                            else None
                        ),
                    )
                )

        if execution_record.status == ExecutionStatus.CANCELLED.value or final_status == ExecutionStatus.CANCELLED.value:
            final_status = ExecutionStatus.CANCELLED.value
            execution_error = None
        execution_record.status = final_status
        execution_record.error = execution_error
        execution_record.finished_at = execution_record.finished_at or finished_at
        db.commit()

    return {"status": final_status}


@celery_app.task(name="app.worker.cleanup_expired_executions")
def cleanup_expired_executions(
    retention_days: int | None = None,
    batch_size: int | None = None,
) -> dict[str, int]:
    """Delete finished executions and their node runs older than the retention window."""
    days = execution_retention_days() if retention_days is None else max(0, int(retention_days))
    if days <= 0:
        return {"deleted_executions": 0, "deleted_node_runs": 0}

    limit = retention_batch_size() if batch_size is None else max(1, int(batch_size))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    total_executions = 0
    total_node_runs = 0

    with SessionLocal() as db:
        while True:
            expired_ids = list(
                db.scalars(
                    select(ExecutionRecord.id)
                    .where(
                        ExecutionRecord.status.in_(TERMINAL_EXECUTION_STATUSES),
                        ExecutionRecord.finished_at.is_not(None),
                        ExecutionRecord.finished_at < cutoff,
                    )
                    .order_by(ExecutionRecord.finished_at.asc())
                    .limit(limit)
                ).all()
            )
            if not expired_ids:
                break
            node_run_result = db.execute(
                delete(NodeRunRecord).where(NodeRunRecord.execution_id.in_(expired_ids))
            )
            exec_result = db.execute(
                delete(ExecutionRecord).where(ExecutionRecord.id.in_(expired_ids))
            )
            db.commit()
            total_node_runs += int(node_run_result.rowcount or 0)
            total_executions += int(exec_result.rowcount or 0)
            if len(expired_ids) < limit:
                break

    if total_executions:
        logger.info(
            "Retention cleanup removed %d executions and %d node runs older than %d days",
            total_executions,
            total_node_runs,
            days,
        )
    return {
        "deleted_executions": total_executions,
        "deleted_node_runs": total_node_runs,
    }
