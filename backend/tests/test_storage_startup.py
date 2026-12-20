"""Startup storage recovery and size-limit settings (FileStore, #29)."""

import io
import logging
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import (
    DEFAULT_COURSE_RESOURCE_MAX_BYTES,
    DEFAULT_UPLOAD_MAX_BYTES,
    Settings,
)
from app.main import create_app
from app.services.files import DEFAULT_GC_MIN_AGE, build_file_store
from tests.conftest import assert_not_real_data


def make_settings(database_url: str, storage: Path) -> Settings:
    settings = Settings(env="test", database_url=database_url, storage_dir=storage)
    assert_not_real_data(settings)
    return settings


def age(path: Path, seconds: float) -> None:
    past = time.time() - seconds
    os.utime(path, (past, past))


# ------------------------------------------------------------------- startup GC


def test_startup_collects_garbage_with_the_grace_period(migrated_database_url, tmp_path):
    storage = tmp_path / "storage"
    settings = make_settings(migrated_database_url, storage)
    store, engine = build_file_store(settings)
    kept = store.ingest(io.BytesIO(b"recent, unreferenced"), max_bytes=100).file
    engine.dispose()

    (storage / "tmp").mkdir(parents=True, exist_ok=True)
    stale = storage / "tmp" / "stale.part"
    stale.write_bytes(b"interrupted long ago")
    age(stale, DEFAULT_GC_MIN_AGE.total_seconds() + 60)
    fresh = storage / "tmp" / "fresh.part"
    fresh.write_bytes(b"maybe still being written")

    with TestClient(create_app(settings), base_url="http://localhost:8000") as client:
        assert client.get("/api/health").status_code == 200

    assert not stale.exists()
    assert fresh.exists()  # not zero-age cleanup
    assert (storage / kept.storage_relpath).exists()


def test_startup_garbage_collection_failure_does_not_block_startup(database_url, tmp_path, caplog):
    # An empty, unmigrated database: the FileStore tables do not exist yet.
    settings = make_settings(database_url, tmp_path / "storage")
    with (
        caplog.at_level(logging.WARNING),
        TestClient(create_app(settings), base_url="http://localhost:8000") as client,
    ):
        assert client.get("/api/health").json()["status"] == "degraded"
    assert "Startup storage cleanup failed" in caplog.text


def test_default_test_settings_never_point_at_real_data():
    assert_not_real_data(Settings())


# ---------------------------------------------------------------- size settings


def test_size_limit_defaults():
    settings = Settings()
    assert settings.upload_max_bytes == DEFAULT_UPLOAD_MAX_BYTES == 50 * 1024 * 1024
    assert settings.course_resource_max_bytes == DEFAULT_COURSE_RESOURCE_MAX_BYTES
    assert DEFAULT_COURSE_RESOURCE_MAX_BYTES == 200 * 1024 * 1024


def test_size_limits_come_from_app_settings(monkeypatch):
    monkeypatch.setenv("APP_UPLOAD_MAX_BYTES", "1048576")
    monkeypatch.setenv("APP_COURSE_RESOURCE_MAX_BYTES", "2097152")
    settings = Settings()
    assert settings.upload_max_bytes == 1048576
    assert settings.course_resource_max_bytes == 2097152


@pytest.mark.parametrize("value", ["0", "-1", "abc", str(11 * 1024**3)])
def test_invalid_size_limits_are_rejected(monkeypatch, value):
    monkeypatch.setenv("APP_UPLOAD_MAX_BYTES", value)
    with pytest.raises(ValidationError):
        Settings()


def test_startup_sweeps_old_parser_workspaces(migrated_database_url, tmp_path):
    settings = Settings(
        env="test",
        database_url=migrated_database_url,
        storage_dir=tmp_path / "storage",
        work_dir=tmp_path / "work",
    )
    assert_not_real_data(settings)
    old = tmp_path / "work" / "parse" / "crashed-job"
    old.mkdir(parents=True)
    age(old, 7200)
    fresh = tmp_path / "work" / "parse" / "running-job"
    fresh.mkdir()

    with TestClient(create_app(settings), base_url="http://localhost:8000"):
        pass

    assert not old.exists()
    assert fresh.exists()
