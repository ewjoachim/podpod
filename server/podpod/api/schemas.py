"""API response/request models shared by several routers."""

import datetime as dt

import pydantic


class UserRef(pydantic.BaseModel):
    id: str
    display_name: str | None
    email: str | None


class IdentityOut(pydantic.BaseModel):
    issuer: str
    email: str | None
    email_verified: bool
    last_login_at: dt.datetime | None
