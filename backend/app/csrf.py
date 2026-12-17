"""Origin/Referer CSRF protection for cookie-authenticated state-changing API routes."""
from __future__ import annotations

import os
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.requests import cookie_parser
from starlette.types import ASGIApp, Receive, Scope, Send

SESSION_COOKIE_NAME = "flowbridge_session"
DEFAULT_FRONTEND_URL = "http://localhost:5173"
STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def normalize_origin(url: str) -> tuple[str, str, int] | None:
    """Normalize an HTTP(S) URL or Origin header to (scheme, hostname, effective_port)."""
    value = url.strip()
    if not value or value.lower() == "null":
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    effective_port = port if port is not None else (443 if scheme == "https" else 80)
    return (scheme, parsed.hostname.lower(), effective_port)


def allowed_origins() -> set[tuple[str, str, int]]:
    """Build the set of allowed origins from FRONTEND_URL and FLOWBRIDGE_ALLOWED_ORIGINS."""
    origins: set[tuple[str, str, int]] = set()
    frontend_url = os.getenv("FRONTEND_URL", DEFAULT_FRONTEND_URL)
    primary = normalize_origin(frontend_url)
    if primary is not None:
        origins.add(primary)
    extra = os.getenv("FLOWBRIDGE_ALLOWED_ORIGINS", "")
    for item in extra.split(","):
        parsed = normalize_origin(item)
        if parsed is not None:
            origins.add(parsed)
    return origins


def csrf_origin_check_enabled() -> bool:
    return os.getenv("FLOWBRIDGE_CSRF_ORIGIN_CHECK", "true").strip().lower() != "false"


def _is_protected_api_mutation(method: str, path: str) -> bool:
    if method.upper() not in STATE_CHANGING_METHODS:
        return False
    if not (path == "/api" or path.startswith("/api/")):
        return False
    if path.startswith("/api/hooks/"):
        return False
    return True


def _has_session_cookie(headers: Headers, cookie_name: str = SESSION_COOKIE_NAME) -> bool:
    raw_cookie = headers.get("cookie")
    if not raw_cookie:
        return False
    cookies = cookie_parser(raw_cookie)
    return bool(cookies.get(cookie_name))


def validate_request_origin(headers: Headers) -> str | None:
    """Return None if valid, or a concise error message if Origin/Referer fails validation."""
    allowed = allowed_origins()
    origin_header = headers.get("origin")
    if origin_header is not None:
        parsed_origin = normalize_origin(origin_header)
        if parsed_origin is None or parsed_origin not in allowed:
            return "Cross-site request blocked: Origin does not match FRONTEND_URL"
        return None

    referer_header = headers.get("referer")
    if referer_header is not None:
        parsed_referer = normalize_origin(referer_header)
        if parsed_referer is None or parsed_referer not in allowed:
            return "Cross-site request blocked: Referer does not match FRONTEND_URL"
        return None

    return "Cross-site request blocked: Origin or Referer header is required"


class CSRFOriginMiddleware:
    """Pure ASGI middleware enforcing Origin/Referer matching on cookie-authenticated mutations."""

    def __init__(self, app: ASGIApp, *, cookie_name: str = SESSION_COOKIE_NAME) -> None:
        self.app = app
        self.cookie_name = cookie_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not csrf_origin_check_enabled():
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        path = scope.get("path", "")
        if not _is_protected_api_mutation(method, path):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if not _has_session_cookie(headers, self.cookie_name):
            await self.app(scope, receive, send)
            return

        error_message = validate_request_origin(headers)
        if error_message is not None:
            response = JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "CSRF_ORIGIN_MISMATCH",
                        "message": error_message,
                    }
                },
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
