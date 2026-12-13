"""Simple email and password login (phase D). Standard library only: hashlib.scrypt and secrets.

- A password is stored only as a salted scrypt hash. scrypt is slow and memory-hard on
  purpose, so a stolen table is expensive to guess through (bcrypt's job, without a package).
- A session is a random token in an http-only cookie. The database keeps only its SHA-256,
  so a leaked table cannot be replayed as a cookie.
- Five wrong passwords in a row lock the account for 15 minutes.
"""

import asyncio
import hashlib
import hmac
import math
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from adlc.core.enums import Role
from adlc.db.tables import User, UserPassword, UserSession

COOKIE = "adlc_session"
IDLE = timedelta(hours=12)  # a session ends after this long without a request
LOCK_AFTER = 5
LOCK_FOR = timedelta(minutes=15)
MIN_LENGTH = 12
N, R, P = 2**15, 8, 1  # about 50 ms and 32 MB per check
WRONG = "Wrong email or password"  # the same words either way: no hint which part was wrong


class LoginError(Exception):
    """A sign-in that failed, with a message safe to show."""


@dataclass
class SignedIn:
    user: User
    token: str  # goes in the cookie, once; only its hash is stored
    must_change: bool


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, maxmem=2**26)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if kind != "scrypt":
        return False
    found = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), maxmem=2**26
    )
    return hmac.compare_digest(found.hex(), digest)  # constant time: no timing hint


# A hash to check against when the email is unknown, so both cases take the same time.
DUMMY = hash_password(secrets.token_hex(8))


def password_problem(password: str) -> str | None:
    """Why this password is too weak, or None. Length beats rules about symbols."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters"
    return None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def find_user(session: AsyncSession, org_id: uuid.UUID, email: str) -> User | None:
    stmt = select(User).where(
        User.org_id == org_id, func.lower(User.email) == email.strip().lower()
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def set_password(
    session: AsyncSession, user: User, password: str, *, must_change: bool
) -> None:
    """Set or replace a password. Every session of that user ends."""
    if problem := password_problem(password):
        raise ValueError(problem)
    hashed = await asyncio.to_thread(hash_password, password)  # slow on purpose: off the loop
    row = await session.get(UserPassword, user.id)
    if row is None:
        row = UserPassword(user_id=user.id, org_id=user.org_id, password_hash=hashed)
        session.add(row)
    row.password_hash = hashed
    row.must_change = must_change
    row.failed_count = 0
    row.locked_until = None
    row.changed_at = datetime.now(UTC)
    await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await session.flush()


async def add_user(
    session: AsyncSession,
    org_id: uuid.UUID,
    email: str,
    name: str,
    role: Role,
    password: str,
    *,
    must_change: bool,
) -> User:
    if await find_user(session, org_id, email):
        raise ValueError(f"{email} already has an account")
    user = User(org_id=org_id, email=email.strip().lower(), name=name.strip(), role=role)
    session.add(user)
    await session.flush()
    await set_password(session, user, password, must_change=must_change)
    return user


async def login(
    session: AsyncSession, org_id: uuid.UUID, email: str, password: str, now: datetime
) -> SignedIn:
    user = await find_user(session, org_id, email)
    row = await session.get(UserPassword, user.id) if user else None
    if user is None or row is None or not user.is_active:
        await asyncio.to_thread(verify_password, password, DUMMY)  # same time as a real check
        raise LoginError(WRONG)
    if row.locked_until and row.locked_until > now:
        minutes = math.ceil((row.locked_until - now).total_seconds() / 60)
        raise LoginError(f"Too many wrong passwords. Try again in {minutes} min")
    if not await asyncio.to_thread(verify_password, password, row.password_hash):
        row.failed_count += 1
        if row.failed_count >= LOCK_AFTER:
            row.failed_count, row.locked_until = 0, now + LOCK_FOR
        await session.flush()
        raise LoginError(WRONG)
    row.failed_count, row.locked_until = 0, None
    user.last_login_at = now
    token = secrets.token_urlsafe(32)
    session.add(UserSession(org_id=org_id, user_id=user.id, token_hash=token_hash(token)))
    await session.flush()
    return SignedIn(user, token, row.must_change)


async def user_for(
    session: AsyncSession, org_id: uuid.UUID, token: str | None, now: datetime
) -> tuple[User, bool] | None:
    """The signed-in user and whether they must change their password; None if not signed in."""
    if not token:
        return None
    stmt = select(UserSession, User, UserPassword).join(User, User.id == UserSession.user_id)
    stmt = stmt.join(UserPassword, UserPassword.user_id == User.id).where(
        UserSession.org_id == org_id, UserSession.token_hash == token_hash(token)
    )
    found = (await session.execute(stmt)).first()
    if found is None:
        return None
    row, user, password = found
    if now - row.last_seen_at > IDLE or not user.is_active:
        await session.delete(row)
        await session.flush()
        return None
    if now - row.last_seen_at > timedelta(minutes=1):  # one write a minute, not one per request
        row.last_seen_at = now
        await session.flush()
    return user, password.must_change


async def logout(session: AsyncSession, token: str | None) -> None:
    if token:
        await session.execute(
            delete(UserSession).where(UserSession.token_hash == token_hash(token))
        )
        await session.flush()
