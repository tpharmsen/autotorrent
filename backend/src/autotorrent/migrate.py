"""Applies database migrations. Runs at startup, before the app opens the file."""

from pathlib import Path

from alembic import command
from alembic.config import Config


def config_for(database_path: Path) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.set_main_option("path_separator", "os")
    # ConfigParser treats % as interpolation.
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}".replace("%", "%%"))
    return config


def migrate(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(config_for(database_path), "head")
