"""``podpod`` command: migrate, create-invite, openapi."""

import argparse
import asyncio
import json
import sys

from podpod.auth.invites import create_invite
from podpod.db import make_engine, make_sessionmaker, session_scope
from podpod.settings import get_settings


async def _create_invite(*, admin: bool, days: int | None, note: str | None) -> str:
    settings = get_settings()
    engine = make_engine(settings.database_path)
    try:
        async with session_scope(make_sessionmaker(engine)) as db:
            _, url = await create_invite(
                db, settings, created_by=None, grants_admin=admin, note=note, days=days
            )
        return url
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="podpod")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply database migrations")
    invite = sub.add_parser(
        "create-invite",
        help="print a new invite link (the way to create the first admin)",
    )
    invite.add_argument(
        "--admin",
        action="store_true",
        help="the account created from this link is an admin",
    )
    invite.add_argument("--days", type=int, default=None, help="validity in days")
    invite.add_argument("--note", default=None)
    sub.add_parser("openapi", help="print the OpenAPI schema (for the web app's generated types)")
    args = parser.parse_args(argv)

    if args.command == "migrate":
        from podpod.migrate import upgrade  # ruff: ignore[import-outside-top-level]  # keep alembic out of the other commands

        upgrade(get_settings().database_path)
    elif args.command == "create-invite":
        url = asyncio.run(_create_invite(admin=args.admin, days=args.days, note=args.note))
        sys.stdout.write(url + "\n")
    elif args.command == "openapi":
        from podpod.main import create_app  # ruff: ignore[import-outside-top-level]
        from podpod.settings import Settings  # ruff: ignore[import-outside-top-level]

        app = create_app(Settings(secret_key="openapi"))  # ruff: ignore[hardcoded-password-argument]  # throwaway, schema only
        sys.stdout.write(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
