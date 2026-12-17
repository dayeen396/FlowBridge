"""Credential CRUD endpoints."""
from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.credentials import encrypt_credential
from app.database import CredentialRecord, User, get_db
from app.routers.common import get_current_user

router = APIRouter()


class CredentialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    type: Literal["smtp", "mcp_auth"] = "smtp"
    data: dict[str, Any]


@router.get("/credentials", tags=["credentials"])
def list_credentials(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, list[dict[str, str]]]:
    records = db.scalars(
        select(CredentialRecord).where(CredentialRecord.user_id == user.id).order_by(CredentialRecord.name)
    ).all()
    return {"items": [{"id": str(r.id), "name": r.name, "type": r.type} for r in records]}


@router.post("/credentials", status_code=201, tags=["credentials"])
def create_credential(
    payload: CredentialRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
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
    record = CredentialRecord(
        user_id=user.id,
        name=payload.name.strip(),
        type=payload.type,
        data_encrypted=encrypt_credential(payload.data),
    )
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="a credential with that name already exists") from None
    return {"id": str(record.id), "name": record.name, "type": record.type}


@router.delete("/credentials/{credential_id}", status_code=204, tags=["credentials"])
def delete_credential(
    credential_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    record = db.scalar(
        select(CredentialRecord).where(CredentialRecord.id == credential_id, CredentialRecord.user_id == user.id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="credential not found")
    db.delete(record)
    db.commit()
    return Response(status_code=204)
