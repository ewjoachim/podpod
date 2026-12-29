"""OIDC sign-in (authorization code + PKCE) via Authlib, plus sign-out.

The login transaction (state, nonce, PKCE verifier, pending invite token) lives in a signed,
short-lived cookie scoped to /auth (Starlette's SessionMiddleware). The real session is a DB row.
"""

import logging

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel

from podpod.auth.invites import find_pending_invite
from podpod.auth.login import Claims, LoginError, resolve_login
from podpod.auth.sessions import (
    COOKIE_NAME,
    clear_session_cookie,
    create_session,
    end_session,
    set_session_cookie,
)
from podpod.deps import DB, SettingsDep
from podpod.settings import Settings

logger = logging.getLogger(__name__)

router = APIRouter()


def build_oauth(settings: Settings) -> OAuth:
    oauth = OAuth()
    for provider in settings.oidc_providers:
        oauth.register(
            name=provider.name,
            client_id=provider.client_id,
            client_secret=provider.client_secret.get_secret_value() if provider.client_secret else None,
            server_metadata_url=provider.metadata_url,
            client_kwargs={
                "scope": "openid email profile",
                "code_challenge_method": "S256",
            },
        )
    return oauth


def _login_error(code: str) -> RedirectResponse:
    return RedirectResponse(f"/login?error={code}", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/auth/login/{provider}", include_in_schema=False)
async def login(
    request: Request,
    provider: str,
    db: DB,
    settings: SettingsDep,
    invite: str | None = None,
) -> Response:
    client = request.app.state.oauth.create_client(provider)
    if client is None or settings.provider(provider) is None:
        return _login_error("unknown_provider")
    request.session.clear()
    if invite is not None:
        if await find_pending_invite(db, invite) is None:
            return _login_error("invite_invalid")
        request.session["invite"] = invite
    redirect_uri = f"{settings.public_url}/auth/callback/{provider}"
    return await client.authorize_redirect(request, redirect_uri)


@router.get("/auth/callback/{provider}", include_in_schema=False)
async def callback(request: Request, provider: str, db: DB, settings: SettingsDep) -> Response:
    client = request.app.state.oauth.create_client(provider)
    if client is None:
        return _login_error("unknown_provider")
    try:
        token = await client.authorize_access_token(request)
    except OAuthError as exc:
        logger.warning("OIDC callback failed for %s: %s", provider, exc.error)
        return _login_error("login_failed")
    userinfo = token.get("userinfo") or {}
    if not userinfo.get("iss") or not userinfo.get("sub"):
        logger.warning("OIDC callback for %s without iss/sub", provider)
        return _login_error("login_failed")

    claims = Claims(
        issuer=userinfo["iss"],
        subject=str(userinfo["sub"]),
        email=userinfo.get("email"),
        email_verified=bool(userinfo.get("email_verified")),
        name=userinfo.get("name"),
    )
    invite_token = request.session.pop("invite", None)
    request.session.clear()

    result = await resolve_login(db, claims, invite_token)
    if isinstance(result, LoginError):
        return _login_error(result.value)

    session_token = await create_session(db, result, settings, request.headers.get("user-agent"))
    response = RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, session_token, settings)
    return response


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
async def logout(request: Request, db: DB, settings: SettingsDep) -> Response:
    await end_session(db, request.cookies.get(COOKIE_NAME))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, settings)
    return response


class ProviderOut(BaseModel):
    name: str
    label: str


@router.get("/api/auth/providers", tags=["auth"])
async def providers(settings: SettingsDep) -> list[ProviderOut]:
    return [ProviderOut(name=p.name, label=p.label) for p in settings.oidc_providers]


class InviteCheckOut(BaseModel):
    valid: bool
    note: str | None = None


@router.get("/api/invites/{token}", tags=["auth"])
async def check_invite(token: str, db: DB) -> InviteCheckOut:
    """Public: lets the invite landing page say whether the link still works."""
    invite = await find_pending_invite(db, token)
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "invite not valid")
    return InviteCheckOut(valid=True, note=invite.note)
