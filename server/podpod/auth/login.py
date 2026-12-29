"""What happens once a provider has vouched for someone (independent of the HTTP flow)."""

import enum
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from podpod.auth.invites import find_pending_invite
from podpod.db import utcnow
from podpod.models import Identity, User


class LoginError(enum.StrEnum):
    INVITE_REQUIRED = "invite_required"
    ACCOUNT_DISABLED = "account_disabled"


@dataclass(frozen=True)
class Claims:
    issuer: str
    subject: str
    email: str | None = None
    email_verified: bool = False
    name: str | None = None


async def resolve_login(db: AsyncSession, claims: Claims, invite_token: str | None) -> User | LoginError:
    """Find the user for these claims, or create one from a pending invite.

    Identity is (issuer, subject). Email is never used to match an existing account: linking
    by email would let anyone who controls an address at *some* provider take the account over.
    """
    now = utcnow()
    identity = await db.scalar(
        select(Identity)
        .options(joinedload(Identity.user))
        .where(Identity.issuer == claims.issuer, Identity.subject == claims.subject)
    )
    if identity is not None:
        user = identity.user
        if user.disabled_at is not None:
            return LoginError.ACCOUNT_DISABLED
        identity.last_login_at = now
        identity.email = claims.email or identity.email
        identity.email_verified = claims.email_verified
        user.email = user.email or claims.email
        user.display_name = user.display_name or claims.name
        return user

    invite = await find_pending_invite(db, invite_token)
    if invite is None:
        return LoginError.INVITE_REQUIRED

    user = User(
        display_name=claims.name,
        email=claims.email,
        is_admin=invite.grants_admin,
        invited_by_id=invite.created_by_id,
        created_at=now,
    )
    db.add(user)
    await db.flush()
    db.add(
        Identity(
            user_id=user.id,
            issuer=claims.issuer,
            subject=claims.subject,
            email=claims.email,
            email_verified=claims.email_verified,
            created_at=now,
            last_login_at=now,
        )
    )
    invite.used_at = now
    invite.used_by_id = user.id
    return user
