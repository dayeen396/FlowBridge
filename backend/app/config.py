"""Centralized environment configuration and startup safety checks."""
from __future__ import annotations

import logging
import os

DEFAULT_ENV = "development"
PRODUCTION_ENVS = frozenset({"production", "prod"})

DEFAULT_SECRET_KEY = "local-dev-only-change-this-secret"
INSECURE_SECRET_KEYS = frozenset({
    DEFAULT_SECRET_KEY,
    "replace-with-a-strong-random-secret",
})

DEFAULT_MCP_CONNECT_TIMEOUT_SECONDS = 20.0
DEFAULT_MCP_READ_TIMEOUT_SECONDS = 60.0
DEFAULT_MCP_ERROR_MAX_CHARS = 500
DEFAULT_EXECUTION_RETENTION_DAYS = 30
DEFAULT_RETENTION_CLEANUP_INTERVAL_SECONDS = 86_400.0
DEFAULT_RETENTION_BATCH_SIZE = 500
DEFAULT_BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".localdomain",
    ".home.arpa",
)

_logger = logging.getLogger("flowbridge.config")


def get_env() -> str:
    value = os.getenv("FLOWBRIDGE_ENV", DEFAULT_ENV).strip().lower()
    return value or DEFAULT_ENV


def is_production(env: str | None = None) -> bool:
    resolved = get_env() if env is None else (env.strip().lower() or DEFAULT_ENV)
    return resolved in PRODUCTION_ENVS


def allow_private_urls() -> bool:
    return os.getenv("FLOWBRIDGE_ALLOW_PRIVATE_URLS", "false").strip().lower() == "true"


def _positive_float_env(name: str, default: float, *, minimum: float = 0.1) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def _positive_int_env(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def mcp_connect_timeout_seconds() -> float:
    return _positive_float_env(
        "FLOWBRIDGE_MCP_CONNECT_TIMEOUT_SECONDS",
        DEFAULT_MCP_CONNECT_TIMEOUT_SECONDS,
        minimum=1.0,
    )


def mcp_read_timeout_seconds() -> float:
    return _positive_float_env(
        "FLOWBRIDGE_MCP_READ_TIMEOUT_SECONDS",
        DEFAULT_MCP_READ_TIMEOUT_SECONDS,
        minimum=1.0,
    )


def mcp_error_max_chars() -> int:
    return _positive_int_env(
        "FLOWBRIDGE_MCP_ERROR_MAX_CHARS",
        DEFAULT_MCP_ERROR_MAX_CHARS,
        minimum=32,
    )


def execution_retention_days() -> int:
    raw = os.getenv("FLOWBRIDGE_EXECUTION_RETENTION_DAYS")
    if raw is None:
        return DEFAULT_EXECUTION_RETENTION_DAYS
    try:
        return max(0, int(raw))
    except ValueError:
        return DEFAULT_EXECUTION_RETENTION_DAYS


def retention_cleanup_interval_seconds() -> float:
    return _positive_float_env(
        "FLOWBRIDGE_RETENTION_CLEANUP_INTERVAL_SECONDS",
        DEFAULT_RETENTION_CLEANUP_INTERVAL_SECONDS,
        minimum=60.0,
    )


def retention_batch_size() -> int:
    return _positive_int_env(
        "FLOWBRIDGE_RETENTION_BATCH_SIZE",
        DEFAULT_RETENTION_BATCH_SIZE,
        minimum=1,
    )


def blocked_host_suffixes() -> tuple[str, ...]:
    raw = os.getenv("FLOWBRIDGE_BLOCKED_HOST_SUFFIXES")
    if raw is None:
        return DEFAULT_BLOCKED_HOST_SUFFIXES
    suffixes = []
    for part in raw.split(","):
        cleaned = part.strip().lower()
        if not cleaned:
            continue
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        suffixes.append(cleaned)
    return tuple(suffixes) if suffixes else DEFAULT_BLOCKED_HOST_SUFFIXES


def is_secret_key_insecure(secret_key: str | None) -> bool:
    if secret_key is None:
        return True
    stripped = secret_key.strip()
    return not stripped or stripped in INSECURE_SECRET_KEYS


def validate_secret_key(
    *,
    env: str | None = None,
    secret_key: str | None = None,
    logger: logging.Logger | None = None,
) -> str:
    """Validate FLOWBRIDGE_SECRET_KEY at startup.

    Refuses to start in production if missing or equal to a known default.
    Logs a loud warning in non-production environments and falls back to the
    development default if unset.
    """
    active_env = get_env() if env is None else (env.strip().lower() or DEFAULT_ENV)
    raw_secret = os.getenv("FLOWBRIDGE_SECRET_KEY") if secret_key is None else secret_key
    log = logger or _logger

    if is_secret_key_insecure(raw_secret):
        if is_production(active_env):
            raise RuntimeError(
                "Refusing to start: FLOWBRIDGE_SECRET_KEY is missing or set to a default "
                "value while FLOWBRIDGE_ENV=production. Set a strong random FLOWBRIDGE_SECRET_KEY."
            )
        log.warning(
            "SECURITY WARNING: FLOWBRIDGE_SECRET_KEY is missing or using an insecure default "
            "value (FLOWBRIDGE_ENV=%s). Set a strong random FLOWBRIDGE_SECRET_KEY before deploying.",
            active_env,
        )
        return raw_secret.strip() if (raw_secret and raw_secret.strip()) else DEFAULT_SECRET_KEY

    assert raw_secret is not None
    return raw_secret
