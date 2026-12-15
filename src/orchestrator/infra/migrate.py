"""Run Alembic migrations programmatically: ``python -m orchestrator.infra.migrate``."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from orchestrator.config import get_settings
from orchestrator.infra.db import async_url

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def alembic_config(database_url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    # configparser treats '%' as interpolation; escape it (e.g. in passwords).
    config.set_main_option("sqlalchemy.url", async_url(database_url).replace("%", "%%"))
    return config


def upgrade(database_url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(database_url), revision)


def downgrade(database_url: str, revision: str = "base") -> None:
    command.downgrade(alembic_config(database_url), revision)


if __name__ == "__main__":  # pragma: no cover
    upgrade(get_settings().database_url)
