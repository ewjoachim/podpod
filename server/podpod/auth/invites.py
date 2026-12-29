"""Invite links: the only way to create an account."""

import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from podpod.auth.tokens import hash_token, new_token
from podpod.db import utcnow
from podpod.models import Invite, User
from podpod.settings import Settings


def invite_url(settings: Settings, token: str) -> str:
    return f"{settings.public_url}/invite/{token}"


async def create_invite(
    db: AsyncSession,
    settings: Settings,
    *,
    created_by: User | None,
    grants_admin: bool = False,
    note: str | None = None,
    days: int | None = None,
) -> tuple[Invite, str]:
    """Create an invite. Returns it with its URL, which can't be shown again later."""
    token = new_token()
    now = utcnow()
    invite = Invite(
        token_hash=hash_token(token),
        grants_admin=grants_admin,
        note=note or None,
        created_by_id=created_by.id if created_by else None,
        created_at=now,
        expires_at=now + dt.timedelta(days=days or settings.invite_default_days),
    )
    db.add(invite)
    await db.flush()
    return invite, invite_url(settings, token)


async def find_pending_invite(db: AsyncSession, token: str | None) -> Invite | None:
    if not token:
        return None
    invite = await db.scalar(select(Invite).where(Invite.token_hash == hash_token(token)))
    if invite is None or invite.status(utcnow()) != "pending":
        return None
    return invite
