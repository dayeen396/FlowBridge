"""FastAPI application bootstrap, middleware, error handlers, and router mounting."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

import httpx  # noqa: F401 - re-exported for test monkeypatching compatibility
from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import validate_secret_key
from app.contracts import WorkflowValidationError
from app.csrf import CSRFOriginMiddleware, SESSION_COOKIE_NAME
from app.database import SessionLocal  # noqa: F401 - re-exported for test compatibility
from app.mcp_client import discover_tools  # noqa: F401 - re-exported for test compatibility
from app.routers import auth, credentials, executions, health, mcp, webhooks, workflows
from app.routers.common import WEBHOOK_MAX_BODY_BYTES, get_current_user  # noqa: F401
from app.worker import celery_app  # noqa: F401 - re-exported for test compatibility

logger = logging.getLogger("flowbridge.api")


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


api = APIRouter(prefix="/api")
api.include_router(health.api_router)
api.include_router(auth.router)
api.include_router(workflows.router)
api.include_router(executions.router)
api.include_router(credentials.router)
api.include_router(mcp.router)
api.include_router(webhooks.router)

app.include_router(health.root_router)
app.include_router(api)
