from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.health import HealthResponse
from app.services.health import build_health_report

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def get_health(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> HealthResponse:
    """Report whether the API is running and the database is reachable.

    Always responds with HTTP 200 while the API is up; check ``status`` and
    ``database.status`` in the body for the actual state.
    """
    return build_health_report(db, settings)
