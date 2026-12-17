"""Health check endpoints."""
from __future__ import annotations

from fastapi import APIRouter

root_router = APIRouter()
api_router = APIRouter()


@root_router.get("/health", tags=["health"])
@api_router.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
