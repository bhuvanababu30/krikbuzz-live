from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app import models  # noqa: F401  (registers the tables)
from app.database import DATABASE_URL, Base

fileConfig(context.config.config_file_name, disable_existing_loggers=False)

# A separate engine: SQLite table rebuilds need foreign keys left off.
engine = create_engine(DATABASE_URL, poolclass=pool.NullPool)

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()
