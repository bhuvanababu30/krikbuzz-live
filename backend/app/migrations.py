"""Startup check that the database matches the latest Alembic migration."""
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.config import BACKEND_DIR
from app.database import engine


def require_current_schema() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    expected = set(ScriptDirectory.from_config(config).get_heads())

    with engine.connect() as connection:
        current = set(MigrationContext.configure(connection).get_current_heads())

    if current != expected:
        raise RuntimeError(
            "The database is not up to date. Back it up, then run this in "
            "the backend folder: python -m alembic upgrade head"
        )
