"""Create the first admin (decision 0004, A7). There is no HTTP route for this on purpose.

    ADMIN_EMAIL=you@example.com ADMIN_PASSWORD='a long password' \\
        uv run python -m testoriumz.platform.seed_admin

The password comes from the environment, never from command-line arguments, which show up
in the process list and the shell history. `ADMIN_NAME` is optional.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
from collections.abc import Mapping
from typing import Literal

from testoriumz.config import Settings
from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.platform.accounts import looks_like_email, normalize_email
from testoriumz.platform.passwords import (
    MAX_LENGTH,
    MIN_LENGTH,
    hash_password,
    password_problems,
)
from testoriumz.platform.sql import SqlPlatformStore
from testoriumz.platform.store import PlatformStore


async def seed_admin(
    store: PlatformStore,
    *,
    tenant_id: str,
    email: str,
    password: str,
    now: dt.datetime,
    name: str = "Admin",
) -> Literal["created", "promoted"]:
    """Creates an active admin, or makes an existing user an active admin with this
    password. Raises ValueError for a password that breaks the rule."""
    problems = password_problems(password)
    if problems:
        raise ValueError(", ".join(problems))
    email = normalize_email(email)
    hashed = await asyncio.to_thread(hash_password, password)
    existing = await store.find_user(tenant_id, email)
    if existing is not None:
        await store.update_user(
            existing.id, {"role": "admin", "status": "active", "password_hash": hashed}
        )
        return "promoted"
    created = await store.add_user(
        tenant_id=tenant_id,
        email=email,
        name=name,
        password_hash=hashed,
        role="admin",
        status="active",
        now=now,
    )
    if created is None:  # added by someone else at the same moment
        raise RuntimeError("The email was taken while the admin was being created; run again")
    return "created"


async def _run(settings: Settings, email: str, password: str, name: str) -> str:
    engine = make_engine(settings, null_pool=True)
    try:
        store = SqlPlatformStore(make_sessionmaker(engine))
        return await seed_admin(
            store,
            tenant_id=settings.tenant_id,
            email=email,
            password=password,
            name=name,
            now=dt.datetime.now(dt.UTC),
        )
    finally:
        await engine.dispose()


def main(environ: Mapping[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    email = env.get("ADMIN_EMAIL", "").strip()
    password = env.get("ADMIN_PASSWORD", "")
    if not email or not password:
        print("Set ADMIN_EMAIL and ADMIN_PASSWORD in the environment.", file=sys.stderr)
        return 2
    if not looks_like_email(email):
        print("ADMIN_EMAIL is not a valid email address.", file=sys.stderr)
        return 2
    if password_problems(password):
        print(f"ADMIN_PASSWORD must be {MIN_LENGTH} to {MAX_LENGTH} characters.", file=sys.stderr)
        return 2
    result = asyncio.run(_run(Settings(), email, password, env.get("ADMIN_NAME", "Admin")))
    print(f"Admin {normalize_email(email)}: {result}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
