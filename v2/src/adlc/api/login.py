"""Login for the dashboard API (phase D): who is asking, and what their role lets them do.

ADLC_LOGIN=off (the default) keeps the single-user mode: everyone is the --user name.
ADLC_LOGIN=password asks for an email and password, and checks every /api/v1 call:

- not signed in: 401, except the login routes and /health
- a temporary password: only changing it is allowed (403 otherwise)
- viewer: may read, never write
- approver: may decide at gates, start runs, sync Jira, check and test settings
- admin: also saves settings, edits agents and manages people
"""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from adlc import auth
from adlc.api import views
from adlc.core.enums import Role
from adlc.db.tables import User, UserPassword
from adlc.wiring import Harness

PUBLIC = {"/api/v1/auth/status", "/api/v1/auth/login"}
WHILE_MUST_CHANGE = {"/api/v1/auth/password", "/api/v1/auth/logout", "/api/v1/me"}
ADMIN_WRITES = ("/api/v1/settings", "/api/v1/agents", "/api/v1/users", "/api/v1/projects")
READ_ONLY_POSTS = ("/api/v1/settings/check", "/api/v1/settings/test/", "/api/v1/projects/check")


class LoginRequest(BaseModel):
    email: str
    password: str


class PasswordRequest(BaseModel):
    current: str
    new: str


class NewUserRequest(BaseModel):
    email: str
    name: str
    role: Role


def needed_role(method: str, path: str) -> Role:
    """The least role that may make this call."""
    if method in ("GET", "HEAD", "OPTIONS") or path.startswith("/api/v1/auth/"):
        return Role.viewer
    if path.startswith(READ_ONLY_POSTS):
        return Role.approver
    if path.startswith(ADMIN_WRITES):
        return Role.admin
    return Role.approver


RANK = {Role.viewer: 0, Role.approver: 1, Role.admin: 2}


def who(request: Request, default: str) -> str:
    """The name that goes on approvals, events and settings history."""
    user: User | None = getattr(request.state, "user", None)
    return user.name if user else default


def temporary_password() -> str:
    return secrets.token_urlsafe(12)  # 16 characters, shown to the admin once


def install(app: FastAPI, harness: Harness, mode: Literal["off", "password"]) -> None:
    sessions, org = harness.sessions, harness.org_id
    secure = harness.settings.adlc_secure_cookie

    async def guard(request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if mode == "off" or not path.startswith("/api/v1/") or path in PUBLIC:
            return await call_next(request)
        async with sessions() as session:
            found = await auth.user_for(
                session, org, request.cookies.get(auth.COOKIE), datetime.now(UTC)
            )
            await session.commit()
        if found is None:
            return JSONResponse({"detail": "Sign in first"}, status_code=401)
        user, must_change = found
        if must_change and path not in WHILE_MUST_CHANGE:
            return JSONResponse({"detail": "Change your temporary password first"}, 403)
        if RANK[Role(user.role)] < RANK[needed_role(request.method, path)]:
            return JSONResponse({"detail": f"A {user.role} cannot do this"}, status_code=403)
        request.state.user = user
        request.state.must_change = must_change
        return await call_next(request)

    app.add_middleware(BaseHTTPMiddleware, dispatch=guard)

    def set_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            auth.COOKIE,
            token,
            max_age=int(auth.IDLE.total_seconds()),
            httponly=True,  # page scripts cannot read it
            samesite="strict",  # other sites cannot send it
            secure=secure,
            path="/",
        )

    @app.get("/api/v1/auth/status")
    async def status(request: Request) -> dict[str, Any]:
        if mode == "off":
            return {"mode": "off", "signed_in": True}
        async with sessions() as session:
            found = await auth.user_for(
                session, org, request.cookies.get(auth.COOKIE), datetime.now(UTC)
            )
            await session.commit()
        if found is None:
            return {"mode": "password", "signed_in": False}
        return {
            "mode": "password",
            "signed_in": True,
            "user": views.user(found[0]),
            "must_change": found[1],
        }

    @app.post("/api/v1/auth/login")
    async def login(body: LoginRequest, response: Response) -> dict[str, Any]:
        if mode == "off":
            raise HTTPException(409, "login is off: set ADLC_LOGIN=password")
        async with sessions() as session:
            try:
                signed = await auth.login(session, org, body.email, body.password, now())
            except auth.LoginError as error:
                await session.commit()  # keep the failed-attempt count
                raise HTTPException(401, str(error)) from error
            await session.commit()
        set_cookie(response, signed.token)
        return {"user": views.user(signed.user), "must_change": signed.must_change}

    @app.post("/api/v1/auth/logout")
    async def logout(request: Request, response: Response) -> dict[str, bool]:
        async with sessions() as session:
            await auth.logout(session, request.cookies.get(auth.COOKIE))
            await session.commit()
        response.delete_cookie(auth.COOKIE, path="/")
        return {"signed_out": True}

    @app.post("/api/v1/auth/password")
    async def change_password(
        body: PasswordRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        user: User | None = getattr(request.state, "user", None)
        if user is None:
            raise HTTPException(409, "login is off")
        if problem := auth.password_problem(body.new):
            raise HTTPException(422, problem)
        async with sessions() as session:
            row = await session.get(UserPassword, user.id)
            if row is None or not auth.verify_password(body.current, row.password_hash):
                raise HTTPException(403, "The current password is wrong")
            fresh = await session.get(User, user.id)
            assert fresh is not None
            await auth.set_password(session, fresh, body.new, must_change=False)
            signed = await auth.login(session, org, fresh.email, body.new, now())  # a new session
            await session.commit()
        set_cookie(response, signed.token)
        return {"changed": True}

    @app.get("/api/v1/users")
    async def users() -> list[dict[str, Any]]:
        async with sessions() as session:
            stmt = (
                select(User, UserPassword)
                .outerjoin(UserPassword, UserPassword.user_id == User.id)
                .where(User.org_id == org)
                .order_by(User.created_at)
            )
            rows = (await session.execute(stmt)).all()
        current = now()
        return [
            views.user(user)
            | {
                "can_sign_in": password is not None and user.is_active,
                "locked": bool(
                    password and password.locked_until and password.locked_until > current
                ),
                "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
            }
            for user, password in rows
            if not user.email.endswith("@local.invalid")  # names from single-user mode
        ]

    @app.post("/api/v1/users")
    async def add_user(body: NewUserRequest) -> dict[str, Any]:
        """A new person with a temporary password, shown once, to hand over in person."""
        password = temporary_password()
        async with sessions() as session:
            try:
                user = await auth.add_user(
                    session, org, body.email, body.name, body.role, password, must_change=True
                )
            except ValueError as error:
                raise HTTPException(409, str(error)) from error
            await session.commit()
        return views.user(user) | {"temporary_password": password}

    @app.post("/api/v1/users/{user_id}/reset")
    async def reset(user_id: str) -> dict[str, Any]:
        password = temporary_password()
        async with sessions() as session:
            user = (
                await session.execute(
                    select(User).where(User.org_id == org, User.id == parse_uuid(user_id))
                )
            ).scalar_one_or_none()
            if user is None:
                raise HTTPException(404, "no such person")
            await auth.set_password(session, user, password, must_change=True)  # ends sessions
            await session.commit()
        return views.user(user) | {"temporary_password": password}


def now() -> datetime:
    return datetime.now(UTC)


def parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as error:
        raise HTTPException(404, "no such person") from error
