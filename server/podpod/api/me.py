from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from podpod.api.schemas import IdentityOut
from podpod.auth.sessions import CurrentUser
from podpod.deps import DB
from podpod.models import Identity

router = APIRouter(prefix="/api", tags=["me"])


class MeOut(BaseModel):
    id: str
    display_name: str | None
    email: str | None
    is_admin: bool
    identities: list[IdentityOut]


@router.get("/me")
async def me(user: CurrentUser, db: DB) -> MeOut:
    identities = (await db.scalars(select(Identity).where(Identity.user_id == user.id))).all()
    return MeOut(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        identities=[IdentityOut.model_validate(i, from_attributes=True) for i in identities],
    )
