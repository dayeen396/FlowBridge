"""GitHub OAuth and session authentication endpoints."""
from __future__ import annotations

import logging
import os
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import User, get_db
from app.rate_limit import (
    DEFAULT_RATE_LIMIT_AUTH_CALLBACK,
    DEFAULT_RATE_LIMIT_AUTH_LOGIN,
    rate_limit,
)
from app.routers.common import get_current_user, public_user

logger = logging.getLogger("flowbridge.api")
router = APIRouter()


def _required_setting(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise HTTPException(
            status_code=503,
            detail={"code": "OAUTH_NOT_CONFIGURED", "message": f"{name} is not configured"},
        )
    return value


@router.get(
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


@router.get(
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


@router.post("/auth/logout", status_code=204, tags=["auth"])
def logout(request: Request, _user: User = Depends(get_current_user)) -> Response:
    request.session.clear()
    return Response(status_code=204)


@router.get("/me", tags=["auth"])
def me(user: User = Depends(get_current_user)) -> dict[str, Any]:
    return public_user(user)
