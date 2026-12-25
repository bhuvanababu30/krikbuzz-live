"""New, empty databases for the tests. They never touch a real one.

Tests use SQLite files in a temporary folder. To use PostgreSQL instead, set
TEST_POSTGRES_URL to a server where databases may be created, for example
postgresql://tester@127.0.0.1:5432/postgres. Each test database gets a new
random name and is dropped when the tests end. The database named in the
address is only used to log in.
"""
import atexit
import os
import uuid
from contextlib import contextmanager

from sqlalchemy import create_engine, make_url, text
from sqlalchemy.pool import NullPool

SERVER = os.environ.get("TEST_POSTGRES_URL")


def _on_server(statement):
    url = make_url(SERVER).set(drivername="postgresql+psycopg")
    engine = create_engine(
        url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(statement))


def new_database(folder) -> str:
    """The address of a database that has no tables yet."""
    name = f"krikbuzz_test_{uuid.uuid4().hex[:12]}"
    if not SERVER:
        return f"sqlite:///{(folder / name).as_posix()}.db"
    _on_server(f"CREATE DATABASE {name}")
    atexit.register(
        _on_server, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
    # Written the way hosting companies write it.
    return make_url(SERVER).set(
        drivername="postgresql", database=name
    ).render_as_string(hide_password=False)


@contextmanager
def open_database(url):
    """A connection that commits at the end, for plain SQL."""
    url = make_url(url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:
        yield lambda sql, *rows: connection.execute(
            text(sql), *([list(rows)] if rows else []))
