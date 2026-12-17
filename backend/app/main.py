from __future__ import annotations

import copy
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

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
    NodeRunRecord,
    User,
    WorkflowRecord,
    get_db,
    SessionLocal,
)
from app.config import validate_secret_key
from app.csrf import CSRFOriginMiddleware, SESSION_COOKIE_NAME
from app.credentials import encrypt_credential
from app.credentials import DatabaseCredentialStore
from app.mcp_client import discover_tools, validate_mcp_url
from app.rate_limit import (
    DEFAULT_RATE_LIMIT_AUTH_CALLBACK,
    DEFAULT_RATE_LIMIT_AUTH_LOGIN,
    DEFAULT_RATE_LIMIT_WEBHOOK,
    DEFAULT_RATE_LIMIT_WORKFLOW_RUN,
    rate_limit,
)
from app.url_safety import URLSafetyError
from app.worker import celery_app

logger = logging.getLogger("flowbridge.api")
WEBHOOK_MAX_BODY_BYTES = max(1024, int(os.getenv("FLOWBRIDGE_WEBHOOK_MAX_BODY_BYTES", str(1_048_576))))


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    validate_secret_key(logger=logger)
    yield


app = FastAPI(title="FlowBridge API", version="0.1.0", lifespan=_lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=validate_secret_key(logger=logger),
    session_cookie=SESSION_COOKIE_NAME,
    same_site="lax",
    https_only=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
)
app.add_middleware(CSRFOriginMiddleware, cookie_name=SESSION_COOKIE_NAME)

api = APIRouter(prefix="/api")


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any] | None = None


class ActiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


class CredentialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    type: Literal["smtp", "mcp_auth"] = "smtp"
    data: dict[str, Any]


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


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict):
        error = exc.detail
    else:
        code = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "VERSION_CONFLICT",
            413: "PAYLOAD_TOO_LARGE",
            422: "VALIDATION_ERROR",
            429: "RATE_LIMITED",
            502: "OAUTH_ERROR",
            503: "SERVICE_UNAVAILABLE",
        }.get(exc.status_code, "HTTP_ERROR")
        error = {"code": code, "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": error}, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    issues = [
        {"loc": list(issue["loc"]), "message": issue["msg"]}
        for issue in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "request validation failed",
                "issues": issues,
            }
        },
    )


@app.exception_handler(WorkflowValidationError)
async def workflow_validation_error_handler(
    _request: Request, exc: WorkflowValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "WORKFLOW_VALIDATION_ERROR",
                "message": "workflow definition is invalid",
                "issues": [issue.to_dict() for issue in exc.issues],
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL",
                "message": "an unexpected server error occurred",
            }
        },
    )


def _required_setting(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise HTTPException(
            status_code=503,
            detail={"code": "OAUTH_NOT_CONFIGURED", "message": f"{name} is not configured"},
        )
    return value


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


def _public_user(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "github_id": user.github_id,
        "login": user.login,
        "name": user.name,
        "email": user.email,
        "avatar_url": user.avatar_url,
    }


def _public_workflow(workflow: WorkflowRecord, *, include_definition: bool) -> dict[str, Any]:
    result = {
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


def _public_node_run(node_run: NodeRunRecord) -> dict[str, Any]:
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


@app.get("/health", tags=["health"])
@api.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@api.get(
    "/auth/github/login",
    tags=["auth"],
    dependencies=[Depends(rate_limit("auth_login", "FLOWBRIDGE_RATE_LIMIT_AUTH_LOGIN", DEFAULT_RATE_LIMIT_AUTH_LOGIN))],
)
def github_login(request: Request) -> RedirectResponse:
    client_id = _required_setting("GITHUB_CLIENT_ID")
    _required_setting("GITHUB_CLIENT_SECRET")
    state = secrets.token_urlsafe(32)
    request.session["oauth_state"] = state
    callback_url = os.getenv(
        "GITHUB_REDIRECT_URI",
        "http://localhost:8000/api/auth/github/callback",
    )
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": callback_url,
            "scope": "read:user user:email",
            "state": state,
        }
    )
    return RedirectResponse(f"https://github.com/login/oauth/authorize?{query}", status_code=302)


@api.get(
    "/auth/github/callback",
    tags=["auth"],
    dependencies=[Depends(rate_limit("auth_callback", "FLOWBRIDGE_RATE_LIMIT_AUTH_CALLBACK", DEFAULT_RATE_LIMIT_AUTH_CALLBACK))],
)
def github_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if not code or not state:
        raise HTTPException(status_code=400, detail="GitHub did not return an authorization code and state")
    expected_state = request.session.pop("oauth_state", None)
    if not isinstance(expected_state, str) or not secrets.compare_digest(expected_state, state):
        raise HTTPException(status_code=400, detail="OAuth state validation failed")

    client_id = _required_setting("GITHUB_CLIENT_ID")
    client_secret = _required_setting("GITHUB_CLIENT_SECRET")
    callback_url = os.getenv(
        "GITHUB_REDIRECT_URI",
        "http://localhost:8000/api/auth/github/callback",
    )
    try:
        with httpx.Client(timeout=10) as client:
            token_response = client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "redirect_uri": callback_url,
                },
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
            if not isinstance(access_token, str):
                raise HTTPException(status_code=502, detail="GitHub did not return an access token")

            user_response = client.get(
                "https://api.github.com/user",
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {access_token}",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
            user_response.raise_for_status()
            profile = user_response.json()
    except httpx.HTTPError as exc:
        logger.exception("GitHub OAuth exchange failed")
        raise HTTPException(status_code=502, detail="GitHub authentication failed") from exc
    except ValueError as exc:
        logger.exception("GitHub returned invalid OAuth JSON")
        raise HTTPException(status_code=502, detail="GitHub returned an invalid response") from exc

    if (
        not isinstance(profile, dict)
        or not isinstance(profile.get("id"), int)
        or isinstance(profile.get("id"), bool)
        or not isinstance(profile.get("login"), str)
    ):
        raise HTTPException(status_code=502, detail="GitHub returned an invalid user profile")

    user = db.scalar(select(User).where(User.github_id == profile["id"]))
    if user is None:
        user = User(
            github_id=profile["id"],
            login=profile["login"],
            name=profile.get("name"),
            email=profile.get("email"),
            avatar_url=profile.get("avatar_url"),
        )
        db.add(user)
    else:
        user.login = profile["login"]
        user.name = profile.get("name")
        user.email = profile.get("email")
        user.avatar_url = profile.get("avatar_url")
    try:
        db.commit()
        db.refresh(user)
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Could not save GitHub user")
        raise HTTPException(status_code=503, detail="could not save authenticated user") from None

    request.session.clear()
    request.session["user_id"] = str(user.id)
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
    return RedirectResponse(frontend_url, status_code=303)


@api.post("/auth/logout", status_code=204, tags=["auth"])
def logout(request: Request, _user: User = Depends(get_current_user)) -> Response:
    request.session.clear()
    return Response(status_code=204)


@api.get("/me", tags=["auth"])
def me(user: User = Depends(get_current_user)) -> dict[str, Any]:
    return _public_user(user)


@api.get("/node-types", tags=["workflows"])
def get_node_types() -> list[dict[str, Any]]:
    return node_catalog()


@api.get("/workflows", tags=["workflows"])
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
        "items": [_public_workflow(item, include_definition=False) for item in page],
        "next_cursor": str(offset + limit) if has_more else None,
    }


def _is_expression(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "}}" in value)


def _parse_uuid(value: Any) -> UUID | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _validate_workflow_references(workflow: Workflow, db: Session, user_id: UUID) -> None:
    email_nodes = [n for n in workflow.nodes if n.type == NodeType.SEND_EMAIL]
    mcp_nodes = [n for n in workflow.nodes if n.type == NodeType.MCP_TOOL]
    if not email_nodes and not mcp_nodes:
        return

    cred_ids = {
        parsed
        for n in email_nodes
        if not _is_expression(n.params.get("credential_id"))
        for parsed in [_parse_uuid(n.params.get("credential_id"))]
        if parsed is not None
    }
    server_ids = {
        parsed
        for n in mcp_nodes
        if not _is_expression(n.params.get("server_id"))
        for parsed in [_parse_uuid(n.params.get("server_id"))]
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
        if _is_expression(cred_raw):
            continue
        cred_uuid = _parse_uuid(cred_raw)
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
        if _is_expression(server_raw):
            continue
        server_uuid = _parse_uuid(server_raw)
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
        if _is_expression(tool_raw):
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


@api.post("/workflows", status_code=201, tags=["workflows"])
def create_workflow(
    definition: dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    workflow = parse_workflow(definition)
    _validate_workflow_references(workflow, db, user.id)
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
    return _public_workflow(record, include_definition=True)


@lru_cache(maxsize=1)
def _workflow_schema_validator() -> Draft202012Validator:
    schema_path = Path(__file__).resolve().parents[2] / "contracts" / "workflow.schema.json"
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
        if not _is_expression(params.get("credential_id"))
        for parsed in [_parse_uuid(params.get("credential_id"))]
        if parsed is not None
    }
    server_uuids = {
        parsed
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.MCP_TOOL.value
        for params in [node.get("params") or {}]
        if not _is_expression(params.get("server_id"))
        for parsed in [_parse_uuid(params.get("server_id"))]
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
            if raw_cred is not None and not _is_expression(raw_cred):
                parsed = _parse_uuid(raw_cred)
                params.pop("credential_id", None)
                params["credential_name"] = cred_names.get(parsed, "") if parsed else ""
        elif node.get("type") == NodeType.MCP_TOOL.value:
            raw_server = params.get("server_id")
            if raw_server is not None and not _is_expression(raw_server):
                parsed = _parse_uuid(raw_server)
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
        if not _is_expression(params.get("credential_id"))
        for parsed in [_parse_uuid(params.get("credential_id"))]
        if parsed is not None
    }
    raw_server_uuids = {
        parsed
        for node in nodes
        if isinstance(node, dict) and node.get("type") == NodeType.MCP_TOOL.value
        for params in [node.get("params") or {}]
        if not _is_expression(params.get("server_id"))
        for parsed in [_parse_uuid(params.get("server_id"))]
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
            elif "credential_id" in params and not _is_expression(params["credential_id"]):
                parsed = _parse_uuid(params["credential_id"])
                if parsed is None or parsed not in owned_cred_ids:
                    params["credential_id"] = ""
        elif node.get("type") == NodeType.MCP_TOOL.value:
            if "server_name" in params:
                name = params.pop("server_name")
                matched = owned_servers_by_name.get(name.strip()) if isinstance(name, str) else None
                params["server_id"] = str(matched) if matched else ""
            elif "server_id" in params and not _is_expression(params["server_id"]):
                parsed = _parse_uuid(params["server_id"])
                if parsed is None or parsed not in owned_server_ids:
                    params["server_id"] = ""

    return resolved


@api.post("/workflows/import", status_code=201, tags=["workflows"])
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
    return _public_workflow(record, include_definition=True)


@api.get("/workflows/{workflow_id}/export", tags=["workflows"])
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


@api.get("/workflows/{workflow_id}", tags=["workflows"])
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
    return _public_workflow(record, include_definition=True)


@api.put("/workflows/{workflow_id}", tags=["workflows"])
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
    _validate_workflow_references(workflow, db, user.id)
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
    return _public_workflow(record, include_definition=True)


@api.delete("/workflows/{workflow_id}", status_code=204, tags=["workflows"])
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


@api.patch("/workflows/{workflow_id}/active", tags=["workflows"])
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
    return _public_workflow(record, include_definition=True)


@api.post(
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
    _validate_workflow_references(workflow, db, user.id)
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

    try:
        celery_app.send_task(
            "app.worker.run_execution",
            args=[str(execution.id), str(user.id)],
        )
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
    return {"execution_id": str(execution.id)}


def _enqueue_execution(db: Session, execution: ExecutionRecord, user_id: UUID) -> None:
    try:
        celery_app.send_task("app.worker.run_execution", args=[str(execution.id), str(user_id)])
    except Exception:
        logger.exception("Could not enqueue execution %s", execution.id)
        execution.status = "failed"
        execution.error = {"code": "INTERNAL", "message": "execution could not be queued", "retryable": False, "details": {}}
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=503, detail="execution could not be queued") from None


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


@api.api_route(
    "/hooks/{token}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    status_code=202,
    tags=["triggers"],
    dependencies=[Depends(rate_limit("webhook", "FLOWBRIDGE_RATE_LIMIT_WEBHOOK", DEFAULT_RATE_LIMIT_WEBHOOK))],
)
async def webhook_trigger(token: str, request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    workflow_record = db.scalar(select(WorkflowRecord).where(WorkflowRecord.webhook_token == token, WorkflowRecord.is_active.is_(True)))
    if workflow_record is None:
        raise HTTPException(status_code=404, detail="webhook not found")
    workflow = parse_workflow(workflow_record.definition)
    trigger = next(node for node in workflow.nodes if NODE_TYPE_SPECS[node.type].is_trigger)
    if trigger.type != NodeType.WEBHOOK:
        raise HTTPException(status_code=404, detail="webhook not found")
    allowed_method = trigger.params.get("http_method", "POST")
    if request.method != allowed_method:
        raise HTTPException(status_code=405, detail=f"webhook only accepts {allowed_method}", headers={"Allow": allowed_method})
    raw_body = await _read_bounded_body(request, WEBHOOK_MAX_BODY_BYTES)
    if not raw_body:
        body_data: Any = {}
    else:
        try:
            body_data = json.loads(raw_body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            body_data = raw_body.decode("utf-8", errors="replace")
    payload = TriggerPayload(type=TriggerType.WEBHOOK, data={
        "method": request.method,
        "headers": dict(request.headers),
        "query": dict(request.query_params),
        "body": body_data,
    })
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
            existing = db.scalar(select(ExecutionRecord).where(ExecutionRecord.workflow_id == workflow_record.id, ExecutionRecord.idempotency_key == key))
            if existing is not None:
                return {"execution_id": str(existing.id)}
        raise HTTPException(status_code=503, detail="could not queue webhook") from None
    _enqueue_execution(db, execution, workflow_record.user_id)
    return {"execution_id": str(execution.id)}


@api.post("/workflows/{workflow_id}/webhook-token/rotate", tags=["workflows"])
def rotate_webhook_token(workflow_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, str]:
    record = db.scalar(select(WorkflowRecord).where(WorkflowRecord.id == workflow_id, WorkflowRecord.user_id == user.id))
    if record is None:
        raise HTTPException(status_code=404, detail="workflow not found")
    record.webhook_token = secrets.token_urlsafe(32)
    db.commit()
    return {"webhook_url": f"/api/hooks/{record.webhook_token}", "webhook_token": record.webhook_token}


@api.get("/credentials", tags=["credentials"])
def list_credentials(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, list[dict[str, str]]]:
    records = db.scalars(select(CredentialRecord).where(CredentialRecord.user_id == user.id).order_by(CredentialRecord.name)).all()
    return {"items": [{"id": str(r.id), "name": r.name, "type": r.type} for r in records]}


@api.post("/credentials", status_code=201, tags=["credentials"])
def create_credential(payload: CredentialRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, str]:
    if not payload.name.strip():
        raise HTTPException(status_code=422, detail="credential name is required")
    if payload.type == "mcp_auth":
        token = payload.data.get("bearer_token")
        headers = payload.data.get("headers")
        has_token = isinstance(token, str) and bool(token.strip())
        has_headers = isinstance(headers, dict) and bool(headers) and all(
            isinstance(key, str) and key.strip() and isinstance(value, str)
            for key, value in headers.items()
        )
        if not has_token and not has_headers:
            raise HTTPException(
                status_code=422,
                detail="mcp_auth credential requires a bearer_token or headers",
            )
    record = CredentialRecord(user_id=user.id, name=payload.name.strip(), type=payload.type, data_encrypted=encrypt_credential(payload.data))
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="a credential with that name already exists") from None
    return {"id": str(record.id), "name": record.name, "type": record.type}


@api.delete("/credentials/{credential_id}", status_code=204, tags=["credentials"])
def delete_credential(credential_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    record = db.scalar(select(CredentialRecord).where(CredentialRecord.id == credential_id, CredentialRecord.user_id == user.id))
    if record is None:
        raise HTTPException(status_code=404, detail="credential not found")
    db.delete(record)
    db.commit()
    return Response(status_code=204)


async def _discover_for_user(user_id: UUID, url: str, transport: str, credential_id: UUID | None) -> list[dict[str, Any]]:
    try:
        await validate_mcp_url(url)
    except URLSafetyError as exc:
        if exc.retryable:
            logger.info("MCP URL resolution failed for user %s: %s", user_id, exc)
            raise HTTPException(status_code=502, detail="could not connect to MCP server or read its tools") from None
        raise HTTPException(status_code=422, detail=str(exc)) from None
    credential = None
    if credential_id is not None:
        with SessionLocal() as db:
            credential_record = db.scalar(select(CredentialRecord).where(
                CredentialRecord.id == credential_id,
                CredentialRecord.user_id == user_id,
                CredentialRecord.type == "mcp_auth",
            ))
        if credential_record is None:
            raise HTTPException(status_code=422, detail="MCP auth credential was not found")
        credential = await DatabaseCredentialStore(str(user_id)).get(str(credential_id))
    try:
        return await discover_tools({"url": url, "transport": transport}, credential)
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


def _public_mcp_server(record: MCPServerRecord) -> dict[str, Any]:
    return {
        "id": str(record.id),
        "name": record.name,
        "transport": record.transport,
        "url": record.url,
        "credential_id": str(record.credential_id) if record.credential_id else None,
        "tools_cache": record.tools_cache or [],
        "tools_refreshed_at": record.tools_refreshed_at.isoformat() if record.tools_refreshed_at else None,
    }


@api.get("/mcp-servers", tags=["mcp"])
def list_mcp_servers(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, list[dict[str, Any]]]:
    records = db.scalars(select(MCPServerRecord).where(MCPServerRecord.user_id == user.id).order_by(MCPServerRecord.name)).all()
    return {"items": [_public_mcp_server(record) for record in records]}


@api.post("/mcp-servers", status_code=201, tags=["mcp"])
async def create_mcp_server(payload: MCPServerRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, Any]:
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
    return _public_mcp_server(record)


@api.delete("/mcp-servers/{server_id}", status_code=204, tags=["mcp"])
def delete_mcp_server(server_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    record = db.scalar(select(MCPServerRecord).where(MCPServerRecord.id == server_id, MCPServerRecord.user_id == user.id))
    if record is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    db.delete(record)
    db.commit()
    return Response(status_code=204)


@api.post("/mcp-servers/{server_id}/refresh", tags=["mcp"])
async def refresh_mcp_server(server_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, Any]:
    record = db.scalar(select(MCPServerRecord).where(MCPServerRecord.id == server_id, MCPServerRecord.user_id == user.id))
    if record is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    record.tools_cache = await _discover_for_user(user.id, record.url, record.transport, record.credential_id)
    record.tools_refreshed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(record)
    return _public_mcp_server(record)


@api.get("/mcp-servers/{server_id}/tools", tags=["mcp"])
def list_mcp_server_tools(server_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    record = db.scalar(select(MCPServerRecord).where(MCPServerRecord.id == server_id, MCPServerRecord.user_id == user.id))
    if record is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    return record.tools_cache or []


@api.get("/workflows/{workflow_id}/executions", tags=["executions"])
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
    return {"items": [_public_execution(execution) for execution in executions]}


@api.get("/executions/{execution_id}", tags=["executions"])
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
    result = _public_execution(execution)
    result["node_runs"] = [_public_node_run(node_run) for node_run in node_runs]
    return result


@api.post("/executions/{execution_id}/cancel", tags=["executions"])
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
    return _public_execution(updated)


def _public_execution(execution: ExecutionRecord) -> dict[str, Any]:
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


app.include_router(api)
