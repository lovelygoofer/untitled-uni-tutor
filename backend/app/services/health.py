"""Health checks for the API and its database."""

import logging

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import APP_NAME, APP_VERSION, BACKEND_DIR, Settings
from app.db.types import utc_now
from app.schemas.health import AppInfo, DatabaseHealth, HealthResponse

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = BACKEND_DIR / "alembic"


def get_head_revision() -> str | None:
    """Latest migration revision defined in ``backend/alembic/versions``."""
    return ScriptDirectory(str(MIGRATIONS_DIR)).get_current_head()


def check_database(session: Session) -> DatabaseHealth:
    head_revision = get_head_revision()
    try:
        session.execute(text("SELECT 1"))
        current_revision = MigrationContext.configure(session.connection()).get_current_revision()
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed: %s", exc)
        reason = getattr(exc, "orig", None) or exc
        return DatabaseHealth(status="unavailable", error=str(reason), head_revision=head_revision)

    return DatabaseHealth(
        status="ok",
        current_revision=current_revision,
        head_revision=head_revision,
        migrations_up_to_date=current_revision == head_revision,
    )


def build_health_report(session: Session, settings: Settings) -> HealthResponse:
    database = check_database(session)
    healthy = database.status == "ok" and bool(database.migrations_up_to_date)
    return HealthResponse(
        status="ok" if healthy else "degraded",
        app=AppInfo(name=APP_NAME, version=APP_VERSION, environment=settings.env),
        database=database,
        checked_at=utc_now(),
    )
