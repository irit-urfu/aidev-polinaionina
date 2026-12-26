"""Роутер администратора: вход, проверка сессии, выход.

`api.md` §6.
"""

import contextlib
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin
from app.core.clock import get_now
from app.core.errors import (
    GENERIC_MESSAGE,
    DomainValidationError,
    FieldError,
    InvalidCredentialsError,
    LockedError,
    RateLimitedError,
)
from app.core.rate_limit import RateLimiter
from app.db.models import AdminUser
from app.db.repositories import admin_session as repository
from app.db.session import get_session
from app.domain.admin_session import Authenticator, SessionPolicy

_login_limiter = RateLimiter(name="admin_login")

router = APIRouter(prefix="/admin")

SessionDep = Annotated[Session, Depends(get_session)]
NowDep = Annotated[datetime, Depends(get_now)]


class _LoginIn(BaseModel):
    email: str
    password: str


class _AdminOut(BaseModel):
    email: str


@router.post("/session", response_model=_AdminOut)
def login(
    request: Request,
    body: _LoginIn,
    response: Response,
    session: SessionDep,
    now: NowDep,
) -> dict[str, object]:
    """Вход администратора по email/паролю."""
    client_ip = request.client.host if request.client else "unknown"
    if not _login_limiter.is_allowed(client_ip, now):
        raise RateLimitedError()

    if not body.email:
        raise DomainValidationError([FieldError("email", GENERIC_MESSAGE)])
    if not body.password:
        raise DomainValidationError([FieldError("password", GENERIC_MESSAGE)])

    user = repository.find_user_by_email(session, body.email)
    if user is None:
        raise InvalidCredentialsError()

    authenticator = Authenticator(lambda: now)
    outcome = authenticator.authenticate(
        password=body.password,
        password_hash=user.password_hash,
        failed_attempts=user.failed_attempts,
        locked_until=user.locked_until,
    )

    repository.update_failed_attempts(
        session, user.id, outcome.failed_attempts, outcome.locked_until
    )

    if outcome.reason == "locked":
        raise LockedError()
    if not outcome.success:
        raise InvalidCredentialsError()

    session_id = repository.create_session(session, user.id, now)
    response.set_cookie(
        key="tropa_session",
        value=str(session_id),
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
        expires=SessionPolicy.expires_at(now),
    )
    return {"email": user.email}


@router.get("/session", response_model=_AdminOut)
def check_session(
    admin: Annotated[AdminUser, Depends(require_admin)],
) -> dict[str, object]:
    """Проверить действующую сессию."""
    return {"email": admin.email}


@router.delete("/session", status_code=204)
def logout(
    response: Response,
    admin: Annotated[AdminUser, Depends(require_admin)],
    session: SessionDep,
    tropa_session: Annotated[str | None, Cookie(alias="tropa_session")] = None,
) -> None:
    """Выйти и удалить сессию."""
    if tropa_session is not None:
        with contextlib.suppress(ValueError):
            repository.delete_session(session, UUID(tropa_session))
    response.delete_cookie(
        key="tropa_session",
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
