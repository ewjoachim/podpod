# Web app: built with Vite, served by the API container (single origin).
FROM node:26-slim@sha256:0266f6c9d930c7e62881a56f737231ea23fc02b0e96703da0784a09032f71389 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run check
ARG BUILD_VERSION=0.0.0
RUN VITE_VERSION="$BUILD_VERSION" npm run build

FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_FROZEN=1 \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PODPOD_DATABASE_PATH=/data/podpod.db \
    PODPOD_AUDIO_DIR=/data/audio \
    PODPOD_STATIC_DIR=/app/web/dist

WORKDIR /app

# Dependencies only, cached until the lockfile changes. BUILD_VERSION feeds
# uv-dynamic-versioning (CI passes the release version).
ARG BUILD_VERSION=0.0.0
COPY pyproject.toml README.md uv.lock ./
RUN UV_DYNAMIC_VERSIONING_BYPASS="$BUILD_VERSION" uv sync --no-default-groups --no-install-project

RUN groupadd -g 10001 app \
    && useradd -u 10001 -g 10001 -m app \
    && mkdir -p /data \
    && chown 10001:10001 /data

# /app stays root-owned: the app can only write to /data.
COPY server/ server/
COPY docker-entrypoint.sh ./
RUN UV_DYNAMIC_VERSIONING_BYPASS="$BUILD_VERSION" uv sync --no-default-groups
COPY --from=web /web/dist web/dist

USER 10001:10001

VOLUME /data
EXPOSE 8000

# Lets the container host detect a bad image.
# The slim base has no curl, so use Python's stdlib.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"

ENTRYPOINT ["./docker-entrypoint.sh"]
