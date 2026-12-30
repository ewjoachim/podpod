"""OIDC sign-in (authorization code + PKCE) via Authlib, plus sign-out.

The login transaction (state, nonce, PKCE verifier, pending invite token) lives in a signed,
short-lived cookie scoped to /auth (Starlette's SessionMiddleware). The real session is a DB row.
"""

import logging

import fastapi
import fastapi.responses
import pydantic
from authlib.integrations import starlette_client

from podpod import deps, settings
from podpod.auth import invites, login, sessions

logger = logging.getLogger(__name__)

router = fastapi.APIRouter()


def build_oauth(config: settings.Settings) -> starlette_client.OAuth:
    oauth = starlette_client.OAuth()
    for provider in config.oidc_providers:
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


def _login_error(code: str) -> fastapi.responses.RedirectResponse:
    return fastapi.responses.RedirectResponse(
        f"/login?error={code}", status_code=fastapi.status.HTTP_303_SEE_OTHER
    )


@router.get("/auth/login/{provider}", include_in_schema=False)
async def start_login(
    request: fastapi.Request,
    provider: str,
    session: deps.DB,
    config: deps.SettingsDep,
    invite: str | None = None,
) -> fastapi.responses.Response:
    client = request.app.state.oauth.create_client(provider)
    if client is None or config.provider(provider) is None:
        return _login_error("unknown_provider")
    request.session.clear()
    if invite is not None:
        if await invites.find_pending_invite(session, invite) is None:
            return _login_error("invite_invalid")
        request.session["invite"] = invite
    redirect_uri = f"{config.public_url}/auth/callback/{provider}"
    return await client.authorize_redirect(request, redirect_uri)


@router.get("/auth/callback/{provider}", include_in_schema=False)
async def callback(
    request: fastapi.Request, provider: str, session: deps.DB, config: deps.SettingsDep
) -> fastapi.responses.Response:
    client = request.app.state.oauth.create_client(provider)
    if client is None:
        return _login_error("unknown_provider")
    try:
        token = await client.authorize_access_token(request)
    except starlette_client.OAuthError as exc:
        logger.warning("OIDC callback failed for %s: %s", provider, exc.error)
        return _login_error("login_failed")
    userinfo = token.get("userinfo") or {}
    if not userinfo.get("iss") or not userinfo.get("sub"):
        logger.warning("OIDC callback for %s without iss/sub", provider)
        return _login_error("login_failed")

    claims = login.Claims(
        issuer=userinfo["iss"],
        subject=str(userinfo["sub"]),
        email=userinfo.get("email"),
        email_verified=bool(userinfo.get("email_verified")),
        name=userinfo.get("name"),
    )
    invite_token = request.session.pop("invite", None)
    request.session.clear()

    result = await login.resolve_login(session, claims, invite_token)
    if isinstance(result, login.LoginError):
        return _login_error(result.value)

    session_token = await sessions.create_session(session, result, config, request.headers.get("user-agent"))
    response = fastapi.responses.RedirectResponse("/", status_code=fastapi.status.HTTP_303_SEE_OTHER)
    sessions.set_session_cookie(response, session_token, config)
    return response


@router.post("/auth/logout", status_code=fastapi.status.HTTP_204_NO_CONTENT, include_in_schema=False)
async def logout(
    request: fastapi.Request, session: deps.DB, config: deps.SettingsDep
) -> fastapi.responses.Response:
    await sessions.end_session(session, request.cookies.get(sessions.COOKIE_NAME))
    response = fastapi.responses.Response(status_code=fastapi.status.HTTP_204_NO_CONTENT)
    sessions.clear_session_cookie(response, config)
    return response


class ProviderOut(pydantic.BaseModel):
    name: str
    label: str


@router.get("/api/auth/providers", tags=["auth"])
async def providers(config: deps.SettingsDep) -> list[ProviderOut]:
    return [ProviderOut(name=p.name, label=p.label) for p in config.oidc_providers]


class InviteCheckOut(pydantic.BaseModel):
    valid: bool
    note: str | None = None


@router.get("/api/invites/{token}", tags=["auth"])
async def check_invite(token: str, session: deps.DB) -> InviteCheckOut:
    """Public: lets the invite landing page say whether the link still works."""
    invite = await invites.find_pending_invite(session, token)
    if invite is None:
        raise fastapi.HTTPException(fastapi.status.HTTP_404_NOT_FOUND, "invite not valid")
    return InviteCheckOut(valid=True, note=invite.note)
