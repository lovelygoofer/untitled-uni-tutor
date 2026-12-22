"""Read-only AI configuration status. Keys are never returned, not even in part."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.ai.service import AIService, get_ai_service

router = APIRouter(tags=["ai"])


@router.get("/ai/status")
def ai_status(service: Annotated[AIService, Depends(get_ai_service)]) -> dict[str, Any]:
    """Which provider and model are configured, and whether each key is set."""
    return service.status()
