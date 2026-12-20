"""Shared test fixtures.

Every test gets its own temporary SQLite database and storage folder, so tests
never touch the real ``data/app.db`` or ``data/storage`` and never affect each other.
The app runs storage garbage collection at startup, so this isolation matters.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND_DIR, REPO_ROOT, Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app


def make_alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture(autouse=True)
def isolated_app_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point any ``Settings()`` created during a test at temporary paths."""
    monkeypatch.setenv("APP_DATABASE_URL", f"sqlite:///{tmp_path / 'isolated-app.db'}")
    monkeypatch.setenv("APP_STORAGE_DIR", str(tmp_path / "app-storage"))
    monkeypatch.setenv("APP_WORK_DIR", str(tmp_path / "app-work"))
    monkeypatch.setenv("APP_CACHE_DIR", str(tmp_path / "app-cache"))


def assert_not_real_data(settings: Settings) -> None:
    real_data = (REPO_ROOT / "data").resolve()
    assert not settings.resolved_storage_dir.resolve().is_relative_to(real_data)
    assert not settings.resolved_work_dir.resolve().is_relative_to(real_data)
    assert not settings.resolved_cache_dir.resolve().is_relative_to(real_data)


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def migrated_database_url(database_url: str) -> str:
    command.upgrade(make_alembic_config(database_url), "head")
    return database_url


def build_client(engine: Engine) -> Iterator[TestClient]:
    # Storage comes from the isolated_app_paths fixture (a temporary folder).
    settings = Settings(env="test", database_url=engine.url.render_as_string(hide_password=False))
    assert_not_real_data(settings)
    app = create_app(settings)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(
        app,
        base_url="http://localhost:8000",
        raise_server_exceptions=False,
        headers={
            "X-Requested-With": "untitled-uni-tutor",
            "Origin": "http://localhost:3000",
            "Content-Type": "application/json",
        },
    ) as client:
        yield client
    engine.dispose()


@pytest.fixture
def client(migrated_database_url: str) -> Iterator[TestClient]:
    """A test client backed by a fully migrated temporary database."""
    yield from build_client(create_db_engine(migrated_database_url))
