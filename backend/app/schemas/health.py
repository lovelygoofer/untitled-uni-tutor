"""Response models for the health-check endpoint."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AppInfo(BaseModel):
    name: str
    version: str
    environment: str


class DatabaseHealth(BaseModel):
    status: Literal["ok", "unavailable"]
    # Human-readable reason when the database cannot be reached.
    error: str | None = None
    # Alembic revision the database is at (None if no migrations have run).
    current_revision: str | None = None
    # Latest revision available in the code.
    head_revision: str | None = None
    # True when the database schema matches the latest migration.
    migrations_up_to_date: bool | None = None


class HealthResponse(BaseModel):
    # "ok" when everything works; "degraded" when the API runs but the
    # database is unreachable or needs migrating.
    status: Literal["ok", "degraded"]
    app: AppInfo
    database: DatabaseHealth
    checked_at: datetime
