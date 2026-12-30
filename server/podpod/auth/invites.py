"""Invite links: the only way to create an account."""

import datetime as dt

import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sa_asyncio

from podpod import db, models, settings
from podpod.auth import tokens


def invite_url(config: settings.Settings, token: str) -> str:
    return f"{config.public_url}/invite/{token}"


async def create_invite(
    session: sa_asyncio.AsyncSession,
    config: settings.Settings,
    *,
    created_by: models.User | None,
    grants_admin: bool = False,
    note: str | None = None,
    days: int | None = None,
) -> tuple[models.Invite, str]:
    """Create an invite. Returns it with its URL, which can't be shown again later."""
    token = tokens.new_token()
    now = db.utcnow()
    invite = models.Invite(
        token_hash=tokens.hash_token(token),
        grants_admin=grants_admin,
        note=note or None,
        created_by_id=created_by.id if created_by else None,
        created_at=now,
        expires_at=now + dt.timedelta(days=days or config.invite_default_days),
    )
    session.add(invite)
    await session.flush()
    return invite, invite_url(config, token)


async def find_pending_invite(session: sa_asyncio.AsyncSession, token: str | None) -> models.Invite | None:
    if not token:
        return None
    invite = await session.scalar(
        sa.select(models.Invite).where(models.Invite.token_hash == tokens.hash_token(token))
    )
    if invite is None or invite.status(db.utcnow()) != "pending":
        return None
    return invite
