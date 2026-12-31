# PodPod

A personal podcast player for iPhone + Mac built around one deterministic listening stack.

## Layout

- `server/`: FastAPI app (`podpod` package), Alembic migrations, tests.
- `browser_tests/`: the web app and the server together, in a real browser.
- `web/`: Svelte 5 + TypeScript web app, built by Vite and served by the server.
- `Dockerfile`: one image with both; `docker-entrypoint.sh` migrates then starts granian.

## Development

```sh
uv sync                 # Python deps (incl. lint + test groups)
uv run prek install     # git hooks: ruff, ty, zizmor, lockfile check
uv run pytest

cd web && npm ci && npm run check
```

Browser tests, against the built web app and fake podcasts (needs Google Chrome):

```sh
(cd web && npm run build)
uv run --group browser pytest browser_tests --browser-channel chrome -n 4    # --headed to watch
```

Run locally (API on :8000, Vite on :5173 proxying to it):

```sh
export PODPOD_SECRET_KEY=dev PODPOD_PUBLIC_URL=http://localhost:5173
export PODPOD_OIDC_PROVIDERS='[{"name":"google","label":"Google","issuer":"https://accounts.google.com","client_id":"…"}]'
export PODPOD_OIDC_GOOGLE_CLIENT_SECRET=…
uv run podpod migrate
uv run podpod create-invite --admin      # open the printed link to create the first account
uv run granian --interface asgi --factory --reload podpod.main:create_app &
cd web && npm run dev
```

After changing an API route or schema, regenerate the web app's types: `cd web && npm run api`
(CI fails if they're stale).

## Configuration

All environment variables, prefixed `PODPOD_`:

| Variable | Default | |
|---|---|---|
| `SECRET_KEY` | (required) | Signs the short-lived OIDC login cookie. Secret. |
| `PUBLIC_URL` | `http://localhost:8000` | The origin users reach; used for OIDC redirects, invite links and the CSRF Origin check. |
| `OIDC_PROVIDERS` | `[]` | JSON list of `{name, label, issuer, client_id}`. |
| `OIDC_<NAME>_CLIENT_SECRET` | | One per provider. Secret. |
| `DATABASE_PATH` | `data/podpod.db` | `/data/podpod.db` in the image. |
| `AUDIO_DIR` | `data/audio` | `/data/audio` in the image; not worth backing up. |
| `STATIC_DIR` | unset | Built web app; set in the image. |

### Google sign-in

In a Google Cloud project of your own, under Google Auth Platform
(`https://console.cloud.google.com/auth/overview`):

1. **Branding**: app name and support email. Leave the logo empty: for an external app, a
   logo means Google has to verify the app.
2. **Audience**: External, then **Publish app**. In "Testing" mode only listed test users can
   sign in, so invite links wouldn't work. `openid`, `email` and `profile` need no review.
3. **Clients → Create client → Web application**, with authorized redirect URI
   `https://<your host>/auth/callback/google` (and `http://localhost:5173/auth/callback/google`
   for local dev).

The issuer is `https://accounts.google.com`. The client ID goes in `PODPOD_OIDC_PROVIDERS`;
the client secret in `PODPOD_OIDC_GOOGLE_CLIENT_SECRET`.
