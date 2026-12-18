"""Shared test fixtures.

Every test gets its own temporary SQLite database, so tests never touch the
real ``data/app.db`` and never affect each other.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app


def make_alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def migrated_database_url(database_url: str) -> str:
    command.upgrade(make_alembic_config(database_url), "head")
    return database_url


def build_client(engine: Engine) -> Iterator[TestClient]:
    settings = Settings(env="test")
    app = create_app(settings)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    engine.dispose()


@pytest.fixture
def client(migrated_database_url: str) -> Iterator[TestClient]:
    """A test client backed by a fully migrated temporary database."""
    yield from build_client(create_db_engine(migrated_database_url))
