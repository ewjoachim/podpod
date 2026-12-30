import fastapi
import pydantic
import sqlalchemy as sa

from podpod import deps, models
from podpod.api import schemas
from podpod.auth import sessions

router = fastapi.APIRouter(prefix="/api", tags=["me"])


class MeOut(pydantic.BaseModel):
    id: str
    display_name: str | None
    email: str | None
    is_admin: bool
    identities: list[schemas.IdentityOut]


@router.get("/me")
async def me(user: sessions.CurrentUser, session: deps.DB) -> MeOut:
    identities = (
        await session.scalars(sa.select(models.Identity).where(models.Identity.user_id == user.id))
    ).all()
    return MeOut(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        identities=[schemas.IdentityOut.model_validate(i, from_attributes=True) for i in identities],
    )
