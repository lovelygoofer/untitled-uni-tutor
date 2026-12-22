from datetime import UTC, datetime, timedelta, timezone

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import create_db_engine
from app.models import AuditEvent
from tests.conftest import make_alembic_config


def test_upgrade_creates_tables_and_downgrade_removes_them(database_url):
    config = make_alembic_config(database_url)
    engine = create_db_engine(database_url)

    tables = {
        "ai_operations",
        "audit_events",
        "stored_files",
        "file_references",
        "extractions",
        "extraction_blocks",
        "courses",
        "import_runs",
        "syllabus_items",
        "assignments",
        "resources",
        "resource_summaries",
        "evaluations",
        "evaluation_items",
        "evaluation_reviews",
        "submissions",
        "submission_files",
    }

    command.upgrade(config, "head")
    assert tables <= set(inspect(engine).get_table_names())

    command.downgrade(config, "base")
    assert not tables & set(inspect(engine).get_table_names())
    engine.dispose()


def test_models_match_migrations(migrated_database_url):
    """Fails if a model changed without a matching migration.

    Fix it by running:  alembic revision --autogenerate -m "describe the change"
    """
    engine = create_db_engine(migrated_database_url)
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()

    assert differences == []


def test_foreign_keys_are_enforced(database_url):
    engine = create_db_engine(database_url)
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
    engine.dispose()


def test_audit_event_round_trip_keeps_utc(migrated_database_url):
    engine = create_db_engine(migrated_database_url)
    created = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=7)))

    with Session(engine) as session:
        session.add(
            AuditEvent(
                event_type="example",
                entity_type="course",
                entity_id="c1",
                event_data={"a": 1},
                created_at=created,
            )
        )
        session.commit()

    with Session(engine) as session:
        event = session.query(AuditEvent).one()
        assert event.created_at == created
        assert event.created_at.tzinfo == UTC
        assert event.event_data == {"a": 1}
        assert len(event.id) == 36
    engine.dispose()


def test_naive_datetimes_are_rejected(migrated_database_url):
    engine = create_db_engine(migrated_database_url)
    with Session(engine) as session:
        session.add(AuditEvent(event_type="example", created_at=datetime(2026, 1, 1)))
        with pytest.raises(Exception, match="Naive datetime"):
            session.commit()
    engine.dispose()
