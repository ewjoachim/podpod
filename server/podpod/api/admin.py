"""Admin API: users and invite links. Admins only."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from podpod.api.schemas import IdentityOut, UserRef
from podpod.auth.invites import create_invite
from podpod.auth.sessions import AdminUser, end_all_sessions
from podpod.db import utcnow
from podpod.deps import DB, SettingsDep
from podpod.models import AuthSession, Invite, User

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _ref(user: User | None) -> UserRef | None:
    return None if user is None else UserRef(id=user.id, display_name=user.display_name, email=user.email)


class AdminUserOut(BaseModel):
    id: str
    display_name: str | None
    email: str | None
    is_admin: bool
    disabled: bool
    created_at: dt.datetime
    last_seen_at: dt.datetime | None
    invited_by: UserRef | None
    identities: list[IdentityOut]
    active_sessions: int


class UserPatch(BaseModel):
    is_admin: bool | None = None
    disabled: bool | None = None


async def _user_out(db: DB, user: User) -> AdminUserOut:
    now = utcnow()
    sessions = await db.scalar(
        select(func.count())
        .select_from(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.expires_at > now)
    )
    return AdminUserOut(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        disabled=user.disabled_at is not None,
        created_at=user.created_at,
        last_seen_at=user.last_seen_at,
        invited_by=_ref(user.invited_by),
        identities=[IdentityOut.model_validate(i, from_attributes=True) for i in user.identities],
        active_sessions=sessions or 0,
    )


def _users_query():
    return select(User).options(selectinload(User.identities), selectinload(User.invited_by))


@router.get("/users")
async def list_users(_admin: AdminUser, db: DB) -> list[AdminUserOut]:
    users = (await db.scalars(_users_query().order_by(User.created_at))).all()
    return [await _user_out(db, u) for u in users]


@router.patch("/users/{user_id}")
async def update_user(user_id: str, patch: UserPatch, admin: AdminUser, db: DB) -> AdminUserOut:
    if user_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "you can't change your own account here")
    user = await db.scalar(_users_query().where(User.id == user_id))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such user")
    if patch.is_admin is not None:
        user.is_admin = patch.is_admin
    if patch.disabled is True and user.disabled_at is None:
        user.disabled_at = utcnow()
        await end_all_sessions(db, user.id)
    elif patch.disabled is False:
        user.disabled_at = None
    await db.flush()
    return await _user_out(db, user)


class InviteOut(BaseModel):
    id: str
    note: str | None
    grants_admin: bool
    status: Literal["pending", "used", "expired", "revoked"]
    created_at: dt.datetime
    expires_at: dt.datetime
    created_by: UserRef | None
    used_at: dt.datetime | None
    used_by: UserRef | None
    revoked_at: dt.datetime | None


class InviteCreate(BaseModel):
    note: Annotated[str | None, Field(max_length=200)] = None
    grants_admin: bool = False
    expires_in_days: Annotated[int, Field(ge=1, le=90)] = 7


class InviteCreated(InviteOut):
    url: str  # shown once: only a hash of the token is stored


def _invite_out(invite: Invite) -> InviteOut:
    return InviteOut(
        id=invite.id,
        note=invite.note,
        grants_admin=invite.grants_admin,
        status=invite.status(utcnow()),  # ty: ignore[invalid-argument-type]
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        created_by=_ref(invite.created_by),
        used_at=invite.used_at,
        used_by=_ref(invite.used_by),
        revoked_at=invite.revoked_at,
    )


def _invites_query():
    return select(Invite).options(selectinload(Invite.created_by), selectinload(Invite.used_by))


@router.get("/invites")
async def list_invites(_admin: AdminUser, db: DB) -> list[InviteOut]:
    invites = (await db.scalars(_invites_query().order_by(Invite.created_at.desc()))).all()
    return [_invite_out(i) for i in invites]


@router.post("/invites", status_code=status.HTTP_201_CREATED)
async def new_invite(body: InviteCreate, admin: AdminUser, db: DB, settings: SettingsDep) -> InviteCreated:
    invite, url = await create_invite(
        db,
        settings,
        created_by=admin,
        grants_admin=body.grants_admin,
        note=body.note,
        days=body.expires_in_days,
    )
    invite = await db.scalar(_invites_query().where(Invite.id == invite.id))
    assert invite is not None  # ruff: ignore[assert]  # just created in this transaction
    return InviteCreated(**_invite_out(invite).model_dump(), url=url)


@router.post("/invites/{invite_id}/revoke")
async def revoke_invite(invite_id: str, _admin: AdminUser, db: DB) -> InviteOut:
    invite = await db.scalar(_invites_query().where(Invite.id == invite_id))
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such invite")
    if invite.status(utcnow()) != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"invite is {invite.status(utcnow())}")
    invite.revoked_at = utcnow()
    return _invite_out(invite)
