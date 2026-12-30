"""Run Alembic migrations programmatically (the container entrypoint runs `podpod migrate`)."""

from pathlib import Path

lazy from alembic import command
lazy from alembic.config import Config

MIGRATIONS = Path(__file__).parent / "migrations"


def alembic_config(database_path: Path | str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["database_path"] = str(database_path)
    return config


def upgrade(database_path: Path | str, revision: str = "head") -> None:
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(database_path), revision)
