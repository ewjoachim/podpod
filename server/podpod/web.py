"""Serves the built web app (web/dist) from the same origin as the API.

Unknown paths without a file extension fall back to index.html, so client-side routes
(/admin, /invite/<token>, ...) work on reload. Server prefixes (/api, /auth) never do: a
mistyped API path must be a JSON 404, not an HTML page the client tries to parse. Vite's hashed files under /assets are cached
forever; everything else (index.html, sw.js, manifest) is revalidated on every load.
"""

from starlette import exceptions, responses, staticfiles, types

IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"
SERVER_PREFIXES = ("api/", "auth/")


class SPAStaticFiles(staticfiles.StaticFiles):
    async def get_response(self, path: str, scope: types.Scope) -> responses.Response:
        try:
            response = await super().get_response(path, scope)
        except exceptions.HTTPException as exc:
            if exc.status_code != 404 or "." in path.rsplit("/", 1)[-1] or path.startswith(SERVER_PREFIXES):
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        response.headers["cache-control"] = IMMUTABLE if path.startswith("assets/") else REVALIDATE
        return response
