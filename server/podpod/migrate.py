"""Run Alembic migrations programmatically (the container entrypoint runs `podpod migrate`)."""

import pathlib

lazy import alembic.command
lazy import alembic.config

MIGRATIONS = pathlib.Path(__file__).parent / "migrations"


def alembic_config(database_path: pathlib.Path | str) -> alembic.config.Config:
    config = alembic.config.Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["database_path"] = str(database_path)
    return config


def upgrade(database_path: pathlib.Path | str, revision: str = "head") -> None:
    pathlib.Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    alembic.command.upgrade(alembic_config(database_path), revision)
