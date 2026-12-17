"""Simple, configurable per-IP fixed-window rate limiter (Redis with in-memory fallback)."""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import HTTPException, Request

logger = logging.getLogger("flowbridge.rate_limit")

DEFAULT_RATE_LIMIT_AUTH_LOGIN = "30/minute"
DEFAULT_RATE_LIMIT_AUTH_CALLBACK = "30/minute"
DEFAULT_RATE_LIMIT_WORKFLOW_RUN = "60/minute"
DEFAULT_RATE_LIMIT_WEBHOOK = "120/minute"

_UNIT_SECONDS = {
    "s": 1,
    "sec": 1,
    "second": 1,
    "seconds": 1,
    "m": 60,
    "min": 60,
    "minute": 60,
    "minutes": 60,
    "h": 3600,
    "hr": 3600,
    "hour": 3600,
    "hours": 3600,
    "d": 86400,
    "day": 86400,
    "days": 86400,
}

_SPEC_PATTERN = re.compile(r"^\s*(\d+)\s*/\s*(?:(\d+)\s*)?([a-zA-Z]+)\s*$")

_REDIS_INCR_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return current
"""


@dataclass(frozen=True)
class RateLimitRule:
    limit: int
    window_seconds: int
    label: str


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    reset_after: int


def parse_rate_limit(spec: str, fallback: str) -> RateLimitRule | None:
    """Parse specs like '30/minute', '120/m', '10/30s', or '0'/'off' to disable."""
    raw = spec.strip().lower()
    if raw in {"0", "off", "disabled", "none", "unlimited"}:
        return None

    match = _SPEC_PATTERN.match(raw)
    if not match:
        if spec != fallback:
            logger.warning("Invalid rate limit spec %r; falling back to %r", spec, fallback)
            return parse_rate_limit(fallback, fallback)
        raise ValueError(f"Invalid rate limit specification: {spec!r}")

    count = int(match.group(1))
    multiplier = int(match.group(2)) if match.group(2) else 1
    unit = match.group(3).lower()
    unit_seconds = _UNIT_SECONDS.get(unit)
    if unit_seconds is None or multiplier < 1:
        if spec != fallback:
            logger.warning("Invalid rate limit unit in %r; falling back to %r", spec, fallback)
            return parse_rate_limit(fallback, fallback)
        raise ValueError(f"Invalid rate limit unit in {spec!r}")
    if count <= 0:
        return None
    window_seconds = multiplier * unit_seconds
    label = f"{multiplier} {unit}" if multiplier > 1 else unit
    return RateLimitRule(limit=count, window_seconds=window_seconds, label=label)


def rate_limit_enabled() -> bool:
    return os.getenv("FLOWBRIDGE_RATE_LIMIT_ENABLED", "true").strip().lower() != "false"


def trust_proxy_headers() -> bool:
    return os.getenv("FLOWBRIDGE_TRUST_PROXY_HEADERS", "false").strip().lower() == "true"


def get_client_ip(request: Request) -> str:
    if trust_proxy_headers():
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            first_hop = forwarded_for.split(",", 1)[0].strip()
            if first_hop:
                return first_hop
        real_ip = request.headers.get("x-real-ip")
        if real_ip and real_ip.strip():
            return real_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class _MemoryStore:
    def __init__(self, max_entries: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], tuple[int, int]] = {}
        self._max_entries = max_entries

    def hit(self, scope: str, client_ip: str, window_seconds: int, now: float) -> tuple[int, int]:
        bucket = int(now // window_seconds)
        reset_after = max(1, int((bucket + 1) * window_seconds - now) + 1)
        key = (scope, client_ip)
        with self._lock:
            if len(self._buckets) >= self._max_entries:
                self._buckets = {
                    k: v for k, v in self._buckets.items() if v[0] >= bucket - 1
                }
            prev_bucket, prev_count = self._buckets.get(key, (-1, 0))
            count = prev_count + 1 if prev_bucket == bucket else 1
            self._buckets[key] = (bucket, count)
        return count, reset_after

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


class RateLimiter:
    """Fixed-window per-IP rate limiter backed by Redis with safe in-memory fallback."""

    def __init__(self, *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._memory = _MemoryStore()
        self._redis_client: Any = None
        self._redis_url_cached: str | None = None
        self._fallback_warned = False
        self._lock = threading.Lock()

    def reset(self) -> None:
        self._memory.clear()
        with self._lock:
            self._redis_client = None
            self._redis_url_cached = None
            self._fallback_warned = False

    def _get_redis(self) -> Any | None:
        storage = os.getenv("FLOWBRIDGE_RATE_LIMIT_STORAGE", "auto").strip().lower()
        if storage == "memory":
            return None
        redis_url = os.getenv("REDIS_URL")
        if not redis_url:
            return None
        with self._lock:
            if self._redis_client is not None and self._redis_url_cached == redis_url:
                return self._redis_client
            try:
                import redis

                self._redis_client = redis.Redis.from_url(
                    redis_url,
                    socket_connect_timeout=0.5,
                    socket_timeout=0.5,
                    decode_responses=True,
                )
                self._redis_url_cached = redis_url
                return self._redis_client
            except Exception as exc:
                if not self._fallback_warned:
                    logger.warning("Rate limiter could not initialize Redis (%s); using in-memory store", exc)
                    self._fallback_warned = True
                return None

    def check(self, scope: str, client_ip: str, rule: RateLimitRule) -> RateLimitDecision:
        now = self._clock()
        bucket = int(now // rule.window_seconds)
        reset_after = max(1, int((bucket + 1) * rule.window_seconds - now) + 1)
        count: int | None = None

        redis_client = self._get_redis()
        if redis_client is not None:
            key = f"flowbridge:ratelimit:{scope}:{client_ip}:{bucket}"
            try:
                count = int(redis_client.eval(_REDIS_INCR_SCRIPT, 1, key, rule.window_seconds + 1))
            except Exception as exc:
                storage = os.getenv("FLOWBRIDGE_RATE_LIMIT_STORAGE", "auto").strip().lower()
                if storage == "redis":
                    logger.error("Redis rate limiter failed in strict redis mode: %s", exc)
                elif not self._fallback_warned:
                    logger.warning("Redis rate limiter unavailable (%s); falling back to in-memory store", exc)
                    self._fallback_warned = True
                count = None

        if count is None:
            count, reset_after = self._memory.hit(scope, client_ip, rule.window_seconds, now)

        remaining = max(0, rule.limit - count)
        return RateLimitDecision(
            allowed=count <= rule.limit,
            limit=rule.limit,
            remaining=remaining,
            reset_after=reset_after,
        )


limiter = RateLimiter()


def reset_rate_limiter() -> None:
    limiter.reset()


def rate_limit(scope: str, env_var: str, default_spec: str) -> Callable[[Request], None]:
    """Return a FastAPI dependency that enforces a configurable per-IP rate limit."""

    def dependency(request: Request) -> None:
        if not rate_limit_enabled():
            return
        spec = os.getenv(env_var, default_spec)
        rule = parse_rate_limit(spec, default_spec)
        if rule is None:
            return
        client_ip = get_client_ip(request)
        decision = limiter.check(scope, client_ip, rule)
        if not decision.allowed:
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "RATE_LIMITED",
                    "message": (
                        f"Rate limit exceeded ({rule.limit} requests per {rule.label}). "
                        f"Try again in {decision.reset_after}s."
                    ),
                },
                headers={
                    "Retry-After": str(decision.reset_after),
                    "X-RateLimit-Limit": str(decision.limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(decision.reset_after),
                },
            )

    return dependency
