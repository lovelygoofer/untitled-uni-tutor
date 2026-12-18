from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import REPO_ROOT, Settings


def test_relative_database_path_resolves_against_repository_root():
    settings = Settings(database_url="sqlite:///./data/app.db")

    expected_path = (REPO_ROOT / "data" / "app.db").resolve()
    assert settings.resolved_database_url == f"sqlite:///{expected_path}"


def test_absolute_database_path_is_kept(tmp_path: Path):
    url = f"sqlite:///{tmp_path / 'app.db'}"

    assert Settings(database_url=url).resolved_database_url == url


def test_relative_storage_dir_resolves_against_repository_root():
    settings = Settings(storage_dir=Path("data/storage"))

    assert settings.resolved_storage_dir == (REPO_ROOT / "data" / "storage").resolve()


def test_cors_origins_are_split_on_commas():
    settings = Settings(cors_origins="http://localhost:3000, http://127.0.0.1:3000,")

    assert settings.cors_origin_list == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_non_sqlite_database_is_rejected():
    with pytest.raises(ValidationError, match="SQLite"):
        Settings(database_url="postgresql://localhost/app")


def test_environment_variables_override_defaults(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")

    assert Settings().env == "production"
