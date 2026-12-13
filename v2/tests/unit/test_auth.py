"""Simple login: hashing, sessions, lockout. Real Postgres, like the other db tests."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adlc.auth import (
    IDLE,
    LOCK_AFTER,
    WRONG,
    LoginError,
    add_user,
    hash_password,
    login,
    logout,
    password_problem,
    set_password,
    token_hash,
    user_for,
    verify_password,
)
from adlc.core.enums import Role
from adlc.db.tables import UserPassword, UserSession
from tests.conftest import Seed

GOOD = "correct horse battery"
SAM = "sam@example.com"
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def test_a_hash_checks_the_password_and_never_contains_it() -> None:
    stored = hash_password(GOOD)
    assert GOOD not in stored and stored.startswith("scrypt$")
    assert verify_password(GOOD, stored)
    assert not verify_password("wrong horse battery", stored)
    assert hash_password(GOOD) != stored  # a fresh salt each time
    assert not verify_password(GOOD, "garbage")


def test_short_passwords_are_refused() -> None:
    assert password_problem("short") == "Use at least 12 characters"
    assert password_problem(GOOD) is None


async def test_sign_in_gives_a_token_whose_hash_alone_is_stored(
    session: AsyncSession, seed: Seed
) -> None:
    await add_user(
        session, seed.org_a, "Sam@Example.com", "Sam", Role.admin, GOOD, must_change=True
    )
    signed = await login(session, seed.org_a, "sam@example.com", GOOD, NOW)
    assert signed.must_change is True and signed.user.name == "Sam"
    stored = (await session.execute(select(UserSession.token_hash))).scalars().all()
    assert stored == [token_hash(signed.token)] and signed.token not in stored
    found = await user_for(session, seed.org_a, signed.token, NOW)
    assert found is not None and found[0].email == "sam@example.com"
    assert await user_for(session, seed.org_b, signed.token, NOW) is None  # other org


async def test_wrong_email_and_wrong_password_say_the_same_thing(
    session: AsyncSession, seed: Seed
) -> None:
    await add_user(
        session, seed.org_a, "sam@example.com", "Sam", Role.viewer, GOOD, must_change=False
    )
    for email, password in (("nobody@example.com", GOOD), ("sam@example.com", "x" * 12)):
        with pytest.raises(LoginError, match=WRONG):
            await login(session, seed.org_a, email, password, NOW)


async def test_five_wrong_passwords_lock_the_account_for_a_while(
    session: AsyncSession, seed: Seed
) -> None:
    await add_user(
        session, seed.org_a, "sam@example.com", "Sam", Role.viewer, GOOD, must_change=False
    )
    for _ in range(LOCK_AFTER):
        with pytest.raises(LoginError):
            await login(session, seed.org_a, "sam@example.com", "y" * 12, NOW)
    with pytest.raises(LoginError, match="Try again in 15 min"):
        await login(session, seed.org_a, "sam@example.com", GOOD, NOW)  # even the right one
    later = NOW + timedelta(minutes=16)
    assert (await login(session, seed.org_a, "sam@example.com", GOOD, later)).user


async def test_a_session_ends_when_idle_or_signed_out_or_the_password_changes(
    session: AsyncSession, seed: Seed
) -> None:
    user = await add_user(
        session, seed.org_a, "sam@example.com", "Sam", Role.viewer, GOOD, must_change=False
    )
    first = await login(session, seed.org_a, "sam@example.com", GOOD, NOW)
    row = (await session.execute(select(UserSession))).scalar_one()
    row.last_seen_at = NOW - IDLE - timedelta(seconds=1)
    assert await user_for(session, seed.org_a, first.token, NOW) is None

    second = await login(session, seed.org_a, "sam@example.com", GOOD, NOW)
    await logout(session, second.token)
    assert await user_for(session, seed.org_a, second.token, NOW) is None

    third = await login(session, seed.org_a, "sam@example.com", GOOD, NOW)
    await set_password(session, user, "another good password", must_change=False)
    assert await user_for(session, seed.org_a, third.token, NOW) is None
    assert (await session.get(UserPassword, user.id)) is not None


async def test_the_same_email_cannot_get_two_accounts(session: AsyncSession, seed: Seed) -> None:
    await add_user(
        session, seed.org_a, "sam@example.com", "Sam", Role.viewer, GOOD, must_change=False
    )
    with pytest.raises(ValueError, match="already has an account"):
        await add_user(
            session, seed.org_a, "SAM@example.com", "Sam 2", Role.viewer, GOOD, must_change=False
        )
