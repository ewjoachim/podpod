"""HTTP layer: OIDC routes, sessions, admin API, CSRF origin check."""

import fastapi
import httpx
import pytest
from authlib.integrations import starlette_client
from podpod import settings
from podpod.auth import sessions

from . import conftest

pytestmark = pytest.mark.anyio


async def test_healthz(client: httpx.AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200 and response.text == "ok"


async def test_api_requires_a_session(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/me")).status_code == 401
    client.cookies.set(sessions.COOKIE_NAME, "forged")
    assert (await client.get("/api/me")).status_code == 401


async def test_providers_are_listed(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/auth/providers")).json() == [{"name": "google", "label": "Google"}]


async def _oidc_login(
    app: fastapi.FastAPI, client: httpx.AsyncClient, userinfo: dict, invite: str | None
) -> httpx.Response:
    app.state.oauth.client.userinfo = userinfo
    params = {"invite": invite} if invite else {}
    start = await client.get("/auth/login/google", params=params)
    if start.status_code != 302:
        return start
    assert start.headers["location"].startswith(
        "https://idp.test/authorize?redirect_uri=https://podpod.test/auth/callback/google"
    )
    return await client.get("/auth/callback/google", params={"code": "c", "state": "s"})


async def test_full_sign_up_through_oidc(
    app: fastapi.FastAPI, make_account, settings: settings.Settings
) -> None:
    admin = await make_account(admin=True)
    created = (await admin.client.post("/api/admin/invites", json={"note": "for Eve"})).json()
    token = created["url"].removeprefix(f"{conftest.PUBLIC_URL}/invite/")

    async with conftest.make_client(app) as eve:
        assert (await eve.get(f"/api/invites/{token}")).json() == {
            "valid": True,
            "note": "for Eve",
        }
        done = await _oidc_login(
            app,
            eve,
            {"iss": "https://idp.test", "sub": "eve", "email": "eve@example.org"},
            token,
        )
        assert done.status_code == 303 and done.headers["location"] == "/"
        cookie = done.headers["set-cookie"]
        assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie.replace("Lax", "lax")
        me = (await eve.get("/api/me")).json()
        assert me["email"] == "eve@example.org" and me["is_admin"] is False

        # Signing out ends the session server-side, not just in this browser.
        stolen = eve.cookies[sessions.COOKIE_NAME]
        assert (await eve.post("/auth/logout")).status_code == 204
        eve.cookies.set(sessions.COOKIE_NAME, stolen)
        assert (await eve.get("/api/me")).status_code == 401

    invites = (await admin.client.get("/api/admin/invites")).json()
    assert invites[0]["status"] == "used" and invites[0]["used_by"]["email"] == "eve@example.org"
    assert "url" not in invites[0]  # the link is only ever shown at creation


async def test_oidc_without_invite_is_refused(app: fastapi.FastAPI, client: httpx.AsyncClient) -> None:
    done = await _oidc_login(app, client, {"iss": "https://idp.test", "sub": "stranger"}, None)
    assert done.headers["location"] == "/login?error=invite_required"
    assert sessions.COOKIE_NAME not in client.cookies


async def test_oidc_with_a_bad_invite_stops_before_the_provider(
    app: fastapi.FastAPI, client: httpx.AsyncClient
) -> None:
    done = await _oidc_login(app, client, {}, "nope")
    assert done.status_code == 303 and done.headers["location"] == "/login?error=invite_invalid"


async def test_unknown_provider(client: httpx.AsyncClient) -> None:
    for path in ("/auth/login/nope", "/auth/callback/nope"):
        assert (await client.get(path)).headers["location"] == "/login?error=unknown_provider"


@pytest.mark.parametrize(
    ("userinfo", "error"),
    [
        ({"iss": "https://idp.test", "sub": "eve"}, starlette_client.OAuthError("access_denied")),
        ({"iss": "https://idp.test"}, None),
        ({"sub": "eve"}, None),
    ],
)
async def test_failed_oidc_login(
    app: fastapi.FastAPI, client: httpx.AsyncClient, userinfo: dict, error: Exception | None
) -> None:
    app.state.oauth.client.error = error
    done = await _oidc_login(app, client, userinfo, None)
    assert done.headers["location"] == "/login?error=login_failed"
    assert sessions.COOKIE_NAME not in client.cookies


async def test_admin_api_is_admins_only(make_account) -> None:
    member = await make_account()
    for method, path in [
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/invites"),
        ("POST", "/api/admin/invites"),
    ]:
        assert (await member.client.request(method, path, json={})).status_code == 403


async def test_admin_lists_users(make_account) -> None:
    admin = await make_account(admin=True)
    await make_account()
    users = (await admin.client.get("/api/admin/users")).json()
    assert [u["is_admin"] for u in users] == [True, False]
    assert users[0]["active_sessions"] == 1 and users[0]["identities"][0]["issuer"] == "https://idp.test"


async def test_disabling_a_user_signs_them_out(make_account) -> None:
    admin = await make_account(admin=True)
    member = await make_account()
    assert (await member.client.get("/api/me")).status_code == 200
    out = (await admin.client.patch(f"/api/admin/users/{member.user.id}", json={"disabled": True})).json()
    assert out["disabled"] is True and out["active_sessions"] == 0
    assert (await member.client.get("/api/me")).status_code == 401


async def test_user_can_be_enabled_again_and_made_admin(make_account) -> None:
    admin, member = await make_account(admin=True), await make_account()
    path = f"/api/admin/users/{member.user.id}"
    await admin.client.patch(path, json={"disabled": True})
    out = (await admin.client.patch(path, json={"disabled": False, "is_admin": True})).json()
    assert out["disabled"] is False and out["is_admin"] is True


async def test_unknown_user_cannot_be_changed(make_account) -> None:
    admin = await make_account(admin=True)
    assert (await admin.client.patch("/api/admin/users/nope", json={"disabled": True})).status_code == 404


async def test_admin_cannot_change_their_own_account(make_account) -> None:
    admin = await make_account(admin=True)
    response = await admin.client.patch(f"/api/admin/users/{admin.user.id}", json={"is_admin": False})
    assert response.status_code == 400


async def test_revoke_invite(make_account) -> None:
    admin = await make_account(admin=True)
    created = (
        await admin.client.post("/api/admin/invites", json={"grants_admin": True, "expires_in_days": 2})
    ).json()
    assert created["status"] == "pending" and created["grants_admin"] is True
    revoked = (await admin.client.post(f"/api/admin/invites/{created['id']}/revoke")).json()
    assert revoked["status"] == "revoked"
    token = created["url"].rsplit("/", 1)[1]
    assert (await admin.client.get(f"/api/invites/{token}")).status_code == 404
    assert (await admin.client.post(f"/api/admin/invites/{created['id']}/revoke")).status_code == 409


async def test_cross_origin_writes_are_refused(make_account) -> None:
    admin = await make_account(admin=True)
    for headers in ({"Origin": "https://evil.test"}, {"Origin": "null"}):
        assert (await admin.client.post("/api/admin/invites", json={}, headers=headers)).status_code == 403
    del admin.client.headers["Origin"]
    assert (await admin.client.post("/api/admin/invites", json={})).status_code == 403


async def test_web_app_is_served_with_client_side_routes(settings: settings.Settings, tmp_path) -> None:
    import asgi_lifespan  # ruff: ignore[import-outside-top-level]
    from podpod import main  # ruff: ignore[import-outside-top-level]

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html>app")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
    app = main.create_app(settings.model_copy(update={"static_dir": dist}))
    async with asgi_lifespan.LifespanManager(app), conftest.make_client(app) as c:
        for path in ("/", "/admin", "/invite/some-token"):
            r = await c.get(path)
            assert r.status_code == 200 and r.text == "<!doctype html>app", path
            assert r.headers["cache-control"] == "no-cache"
        asset = await c.get("/assets/index-abc123.js")
        assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert (await c.get("/assets/missing.js")).status_code == 404
        assert (await c.get("/api/nope")).status_code == 404  # API typos don't get index.html
        assert (await c.get("/healthz")).text == "ok"  # routes win over the static mount
