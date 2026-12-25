"""Database engine and session management."""

from collections.abc import Callable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    # SQLite ignores foreign keys unless this is enabled on every connection.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLite engine, creating the database's folder if needed."""
    url = make_url(database_url)
    if url.database and url.database != ":memory:":
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)

    # check_same_thread=False lets FastAPI use a connection from its worker threads.
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


@lru_cache
def get_engine() -> Engine:
    return create_db_engine(get_settings().resolved_database_url)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def session_dependency(engine: Engine) -> Callable[[], Iterator[Session]]:
    """A ``get_db`` replacement that uses ``engine`` instead of the shared one."""
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def get_engine_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    return get_engine_db


def get_db() -> Iterator[Session]:
    """FastAPI dependency that provides a session and always closes it."""
    with get_session_factory()() as session:
        yield session
