"""Runtime configuration, read from ``PODPOD_*`` environment variables.

OIDC providers are configured as JSON in ``PODPOD_OIDC_PROVIDERS`` (non-secret: name, label,
issuer, client id). Each provider's client secret comes from its own variable,
``PODPOD_OIDC_<NAME>_CLIENT_SECRET``, so it can be injected from a secret store on its own.
"""

import functools
import os
import pathlib
import urllib.parse

import pydantic
import pydantic_settings


class OIDCProvider(pydantic.BaseModel):
    name: str  # URL-safe identifier, used in /auth/login/<name>
    label: str  # shown on the login button
    issuer: str  # e.g. https://accounts.google.com
    client_id: str
    client_secret: pydantic.SecretStr | None = None

    @pydantic.field_validator("name")
    @classmethod
    def _name_is_slug(cls, v: str) -> str:
        if not v.isascii() or not v.replace("-", "").isalnum() or v.lower() != v:
            msg = "provider name must be lowercase letters, digits and dashes"
            raise ValueError(msg)
        return v

    @property
    def metadata_url(self) -> str:
        return self.issuer.rstrip("/") + "/.well-known/openid-configuration"


class Settings(pydantic_settings.BaseSettings):
    model_config = pydantic_settings.SettingsConfigDict(env_prefix="PODPOD_")

    database_path: pathlib.Path = pathlib.Path("data/podpod.db")
    audio_dir: pathlib.Path = pathlib.Path("data/audio")
    # Built web app (web/dist). None = API only (tests, or `vite dev` serving the front).
    static_dir: pathlib.Path | None = None
    # Signs the short-lived OIDC login-transaction cookie. Sessions themselves are DB rows.
    secret_key: pydantic.SecretStr
    # The origin users reach the app on. Used for OIDC redirect URIs, invite links and the
    # Origin check on state-changing requests. Never derived from the request's Host header.
    public_url: str = "http://localhost:8000"
    oidc_providers: list[OIDCProvider] = []
    session_days: int = 400
    invite_default_days: int = 7
    feed_refresh_minutes: int = 30
    # Feed refresh loop inside the app process. Off in tests, which drive refreshes directly.
    background_jobs: bool = True

    @pydantic.field_validator("public_url")
    @classmethod
    def _public_url_is_origin(cls, v: str) -> str:
        parts = urllib.parse.urlsplit(v)
        if parts.scheme not in {"http", "https"} or not parts.netloc or parts.path not in {"", "/"}:
            msg = "public_url must be an origin like https://podpod.example.org"
            raise ValueError(msg)
        return f"{parts.scheme}://{parts.netloc}"

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")

    def model_post_init(self, _context: object) -> None:
        for provider in self.oidc_providers:
            if provider.client_secret is None:
                secret = os.environ.get(
                    f"PODPOD_OIDC_{provider.name.upper().replace('-', '_')}_CLIENT_SECRET"
                )
                if secret:
                    provider.client_secret = pydantic.SecretStr(secret)

    def provider(self, name: str) -> OIDCProvider | None:
        return next((p for p in self.oidc_providers if p.name == name), None)


@functools.cache
def get_settings() -> Settings:
    return Settings()  # secret_key etc. come from the environment
