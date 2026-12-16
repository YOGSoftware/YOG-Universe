"""Authenticated accounts with server-revocable, opaque bearer sessions."""

from __future__ import annotations

import re
from typing import Annotated, Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuditEvent, AuthSession, RateLimitBucket, User
from .security import (
    hash_password,
    new_token,
    password_needs_rehash,
    token_hash,
    utc_now,
    verify_password,
)

router = APIRouter(prefix="/v1/auth", tags=["Authentication"])
_bearer = HTTPBearer(auto_error=False)
_token_pattern = re.compile(r"^hw_[A-Za-z0-9_-]{43}$")
_email_pattern = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}$")
SESSION_COOKIE = "howgwartz_session"


def _same_origin_browser(request: Request) -> None:
    """Cookie mutations are same-origin only, including login (login CSRF).

    Compare the trusted Host rather than the ASGI scheme: TLS terminates at the
    production proxy. API clients continue to use explicit bearer credentials.
    """
    try:
        origin = urlsplit(request.headers.get("origin", ""))
        valid = (request.headers.get("x-howgwartz-client") == "learning"
                 and origin.scheme in {"https", "http"}
                 and bool(origin.hostname) and not origin.username and not origin.password
                 and not origin.path and not origin.query and not origin.fragment
                 and origin.netloc.casefold() == request.headers.get("host", "").casefold()
                 and origin.scheme == ("https" if request.app.state.settings.env == "production" else request.url.scheme))
        if not valid:
            raise ValueError("not same origin")
    except ValueError as error:
        raise HTTPException(status_code=403, detail="A same-origin learning-app request is required") from error


def _browser_session(request: Request, response: Response, result: dict[str, Any]) -> dict[str, Any]:
    if request.headers.get("x-howgwartz-client") == "learning":
        response.set_cookie(SESSION_COOKIE, result["access_token"], max_age=result["expires_in"],
                            httponly=True, secure=request.app.state.settings.env == "production",
                            samesite="strict", path="/")
    return result


def normalize_email(value: str) -> str:
    """A conservative, documented account identifier; not mailbox verification."""
    normalized = value.strip().lower()
    if len(normalized) > 254 or not _email_pattern.fullmatch(normalized):
        raise ValueError("Enter a valid email address")
    local, domain = normalized.split("@")
    if len(local) > 64 or ".." in normalized or local.startswith(".") or local.endswith("."):
        raise ValueError("Enter a valid email address")
    if any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in domain.split(".")):
        raise ValueError("Enter a valid email address")
    return normalized


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    _normalize_email = field_validator("email")(normalize_email)

    @field_validator("password")
    @classmethod
    def unicode_password(cls, value: str) -> str:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("Password must contain valid Unicode") from error
        return value


class Registration(Credentials):
    password: str = Field(min_length=15, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)

    @field_validator("display_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("Display name must contain valid Unicode") from error
        if not value or any(ord(character) < 32 for character in value):
            raise ValueError("Display name must contain visible text")
        return value


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=15, max_length=128)

    _unicode_password = field_validator("current_password", "new_password")(Credentials.unicode_password)


def public_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "roles": user.roles,
        "organization": user.organization,
        "created_at": user.created_at,
    }


def consume_rate_limit(
    request: Request, key: str, *, limit: int, window_seconds: int
) -> None:
    """An atomic shared-database counter that survives failed request rollbacks.

    Keys are opaque hashes. Forwarded headers are never read here: only a trusted
    reverse proxy configured at the ASGI server may supply request.client.host.
    """
    now = utc_now()
    window = now - now % window_seconds
    factory = request.app.state.session_factory
    with factory() as rate_db:
        dialect = rate_db.get_bind().dialect.name
        insert = pg_insert if dialect == "postgresql" else sqlite_insert
        statement = insert(RateLimitBucket).values(
            key=token_hash(key), window_start=window, count=1,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[RateLimitBucket.key],
            set_={
                "window_start": window,
                "count": case(
                    (RateLimitBucket.window_start == window, RateLimitBucket.count + 1),
                    else_=1,
                ),
            },
        ).returning(RateLimitBucket.count)
        count = rate_db.execute(statement).scalar_one()
        rate_db.commit()
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts; try again later",
            headers={"Retry-After": str(window + window_seconds - now)},
        )


def _auth_limit(request: Request, action: str, email: str = "") -> None:
    settings = request.app.state.settings
    client = request.client.host if request.client else "unknown"
    limit = settings.auth_register_limit if action == "register" else settings.auth_login_limit
    consume_rate_limit(
        request, f"auth:{action}:ip:{client}",
        limit=limit * (1 if action == "register" else 10),
        window_seconds=settings.auth_window_seconds,
    )
    if email:
        consume_rate_limit(
            request, f"auth:{action}:account:{email}", limit=limit,
            window_seconds=settings.auth_window_seconds,
        )


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401, detail="Invalid or expired credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _password_limit(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    # Run before get_current_user opens the request's SQLite transaction. A
    # separate limiter transaction cannot write while that transaction is open.
    identifier = "anonymous"
    candidate = credentials.credentials if credentials else request.cookies.get(SESSION_COOKIE, "")
    if _token_pattern.fullmatch(candidate):
        with request.app.state.session_factory() as db:
            identifier = db.scalar(select(AuthSession.user_id).where(
                AuthSession.token_hash == token_hash(candidate),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > utc_now(),
            )) or "anonymous"
    _auth_limit(request, "password", identifier)


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db, scope="function")],
) -> User:
    # An explicitly supplied but malformed Authorization header must not silently
    # fall back to another account's browser cookie.
    if "authorization" in request.headers and credentials is None:
        raise _unauthorized()
    token = credentials.credentials if credentials else request.cookies.get(SESSION_COOKIE, "")
    if not _token_pattern.fullmatch(token):
        raise _unauthorized()
    if credentials is None and request.method not in {"GET", "HEAD", "OPTIONS"}:
        _same_origin_browser(request)
    session = db.scalar(select(AuthSession).where(
        AuthSession.token_hash == token_hash(token),
        AuthSession.revoked_at.is_(None),
        AuthSession.expires_at > utc_now(),
    ))
    if session is None:
        raise _unauthorized()
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise _unauthorized()
    request.state.auth_session_id = session.id
    return user


def require_roles(*roles: str):  # type: ignore[no-untyped-def]
    def authorized(user: Annotated[User, Depends(get_current_user)]) -> User:
        if not set(roles).intersection(user.roles):
            raise HTTPException(status_code=403, detail="This action requires an authorized role")
        return user

    return authorized


def _issue_session(db: Session, user: User, ttl_seconds: int) -> dict[str, Any]:
    now = utc_now()
    token = new_token()
    db.add(AuthSession(
        id=str(uuid4()), user_id=user.id, token_hash=token_hash(token),
        created_at=now, expires_at=now + ttl_seconds,
    ))
    db.flush()
    return {"access_token": token, "token_type": "bearer", "expires_in": ttl_seconds, "user": public_user(user)}


def _audit(db: Session, user: User, action: str) -> None:
    db.add(AuditEvent(actor_id=user.id, action=action, resource_id=user.id, details={}))


@router.get("/options")
def account_options(request: Request) -> dict[str, bool]:
    return {"self_registration": request.app.state.settings.allow_self_registration}


@router.post("/register", status_code=201)
def register(
    payload: Registration, request: Request, response: Response,
    db: Annotated[Session, Depends(get_db, scope="function")]
) -> dict[str, Any]:
    if not request.app.state.settings.allow_self_registration:
        raise HTTPException(status_code=403, detail="Account creation is closed on this installation. You can study as a guest or sign in with an existing account.")
    if request.headers.get("x-howgwartz-client") == "learning":
        _same_origin_browser(request)
    _auth_limit(request, "register", payload.email)
    user = User(
        id=str(uuid4()), email=payload.email, display_name=payload.display_name,
        password_hash=hash_password(payload.password), roles=["learner"],
        is_active=True, organization=None, created_at=utc_now(),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="Account could not be registered") from error
    _audit(db, user, "auth.register")
    return _browser_session(request, response, _issue_session(db, user, request.app.state.settings.session_ttl_seconds))


@router.post("/login")
def login(
    payload: Credentials, request: Request, response: Response,
    db: Annotated[Session, Depends(get_db, scope="function")]
) -> dict[str, Any]:
    if request.headers.get("x-howgwartz-client") == "learning":
        _same_origin_browser(request)
    _auth_limit(request, "login", payload.email)
    user = db.scalar(select(User).where(User.email == payload.email))
    valid = verify_password(payload.password, user.password_hash if user else None)
    if user is None or not valid or not user.is_active:
        raise _unauthorized()
    verified_hash = user.password_hash
    upgraded_hash = hash_password(payload.password) if password_needs_rehash(verified_hash) else verified_hash
    # A guarded write serializes login with password changes/disable operations.
    # A concurrently replaced hash must not authorize a fresh session.
    changed = db.execute(update(User).where(
        User.id == user.id, User.password_hash == verified_hash, User.is_active.is_(True),
    ).values(password_hash=upgraded_hash))
    if changed.rowcount != 1:
        raise _unauthorized()
    _audit(db, user, "auth.login")
    return _browser_session(request, response, _issue_session(db, user, request.app.state.settings.session_ttl_seconds))


@router.get("/me")
def me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, Any]:
    return public_user(user)


@router.post("/logout", status_code=204, response_class=Response, response_model=None)
def logout(
    request: Request,
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db, scope="function")],
) -> None:
    db.execute(update(AuthSession).where(
        AuthSession.id == request.state.auth_session_id,
        AuthSession.user_id == user.id,
    ).values(revoked_at=utc_now()))
    _audit(db, user, "auth.logout")
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict",
                           secure=request.app.state.settings.env == "production")


@router.post("/logout-all", status_code=204, response_class=Response, response_model=None)
def logout_all(
    request: Request, response: Response,
    user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db, scope="function")]
) -> None:
    db.execute(update(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
    ).values(revoked_at=utc_now()))
    _audit(db, user, "auth.logout_all")
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict",
                           secure=request.app.state.settings.env == "production")


@router.post(
    "/password", status_code=204, response_class=Response, response_model=None,
    dependencies=[Depends(_password_limit)],
)
def change_password(
    payload: PasswordChange,
    request: Request,
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db, scope="function")],
) -> None:
    if not verify_password(payload.current_password, user.password_hash):
        raise _unauthorized()
    changed = db.execute(update(User).where(
        User.id == user.id, User.password_hash == user.password_hash, User.is_active.is_(True),
    ).values(password_hash=hash_password(payload.new_password)))
    if changed.rowcount != 1:
        raise _unauthorized()
    db.execute(update(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
    ).values(revoked_at=utc_now()))
    _audit(db, user, "auth.password_change")
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict",
                           secure=request.app.state.settings.env == "production")
