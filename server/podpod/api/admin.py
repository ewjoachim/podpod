"""Admin API: users and invite links. Admins only."""

import datetime as dt
from typing import Annotated, Literal

import fastapi
import pydantic
import sqlalchemy as sa
from sqlalchemy import orm

from podpod import db, deps, models
from podpod.api import schemas
from podpod.auth import invites, sessions

router = fastapi.APIRouter(prefix="/api/admin", tags=["admin"])


def _ref(user: models.User | None) -> schemas.UserRef | None:
    return (
        None
        if user is None
        else schemas.UserRef(id=user.id, display_name=user.display_name, email=user.email)
    )


class AdminUserOut(pydantic.BaseModel):
    id: str
    display_name: str | None
    email: str | None
    is_admin: bool
    disabled: bool
    created_at: dt.datetime
    last_seen_at: dt.datetime | None
    invited_by: schemas.UserRef | None
    identities: list[schemas.IdentityOut]
    active_sessions: int


class UserPatch(pydantic.BaseModel):
    is_admin: bool | None = None
    disabled: bool | None = None


async def _user_out(session: deps.DB, user: models.User) -> AdminUserOut:
    now = db.utcnow()
    sessions = await session.scalar(
        sa.select(sa.func.count())
        .select_from(models.AuthSession)
        .where(models.AuthSession.user_id == user.id, models.AuthSession.expires_at > now)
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
        identities=[schemas.IdentityOut.model_validate(i, from_attributes=True) for i in user.identities],
        active_sessions=sessions or 0,
    )


def _users_query():
    return sa.select(models.User).options(
        orm.selectinload(models.User.identities), orm.selectinload(models.User.invited_by)
    )


@router.get("/users")
async def list_users(_admin: sessions.AdminUser, session: deps.DB) -> list[AdminUserOut]:
    users = (await session.scalars(_users_query().order_by(models.User.created_at))).all()
    return [await _user_out(session, u) for u in users]


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str, patch: UserPatch, admin: sessions.AdminUser, session: deps.DB
) -> AdminUserOut:
    if user_id == admin.id:
        raise fastapi.HTTPException(
            fastapi.status.HTTP_400_BAD_REQUEST, "you can't change your own account here"
        )
    user = await session.scalar(_users_query().where(models.User.id == user_id))
    if user is None:
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "no such user")
    if patch.is_admin is not None:
        user.is_admin = patch.is_admin
    if patch.disabled is True and user.disabled_at is None:
        user.disabled_at = db.utcnow()
        await sessions.end_all_sessions(session, user.id)
    elif patch.disabled is False:
        user.disabled_at = None
    await session.flush()
    return await _user_out(session, user)


class InviteOut(pydantic.BaseModel):
    id: str
    note: str | None
    grants_admin: bool
    status: Literal["pending", "used", "expired", "revoked"]
    created_at: dt.datetime
    expires_at: dt.datetime
    created_by: schemas.UserRef | None
    used_at: dt.datetime | None
    used_by: schemas.UserRef | None
    revoked_at: dt.datetime | None


class InviteCreate(pydantic.BaseModel):
    note: Annotated[str | None, pydantic.Field(max_length=200)] = None
    grants_admin: bool = False
    expires_in_days: Annotated[int, pydantic.Field(ge=1, le=90)] = 7


class InviteCreated(InviteOut):
    url: str  # shown once: only a hash of the token is stored


def _invite_out(invite: models.Invite) -> InviteOut:
    return InviteOut(
        id=invite.id,
        note=invite.note,
        grants_admin=invite.grants_admin,
        status=invite.status(db.utcnow()),  # ty: ignore[invalid-argument-type]
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        created_by=_ref(invite.created_by),
        used_at=invite.used_at,
        used_by=_ref(invite.used_by),
        revoked_at=invite.revoked_at,
    )


def _invites_query():
    return sa.select(models.Invite).options(
        orm.selectinload(models.Invite.created_by), orm.selectinload(models.Invite.used_by)
    )


@router.get("/invites")
async def list_invites(_admin: sessions.AdminUser, session: deps.DB) -> list[InviteOut]:
    invites = (await session.scalars(_invites_query().order_by(models.Invite.created_at.desc()))).all()
    return [_invite_out(i) for i in invites]


@router.post("/invites", status_code=fastapi.status.HTTP_201_CREATED)
async def new_invite(
    body: InviteCreate, admin: sessions.AdminUser, session: deps.DB, config: deps.SettingsDep
) -> InviteCreated:
    invite, url = await invites.create_invite(
        session,
        config,
        created_by=admin,
        grants_admin=body.grants_admin,
        note=body.note,
        days=body.expires_in_days,
    )
    invite = await session.scalar(_invites_query().where(models.Invite.id == invite.id))
    assert invite is not None  # ruff: ignore[assert]  # just created in this transaction
    return InviteCreated(**_invite_out(invite).model_dump(), url=url)


@router.post("/invites/{invite_id}/revoke")
async def revoke_invite(invite_id: str, _admin: sessions.AdminUser, session: deps.DB) -> InviteOut:
    invite = await session.scalar(_invites_query().where(models.Invite.id == invite_id))
    if invite is None:
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "no such invite")
    if invite.status(db.utcnow()) != "pending":
        raise fastapi.HTTPException(
            fastapi.status.HTTP_409_CONFLICT, f"invite is {invite.status(db.utcnow())}"
        )
    invite.revoked_at = db.utcnow()
    return _invite_out(invite)
