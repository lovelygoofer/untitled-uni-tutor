"""Read-only AI configuration status. Keys are never returned, not even in part."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.ai.orchestrator import AIOrchestrator, get_ai_orchestrator

router = APIRouter(tags=["ai"])


@router.get("/ai/status")
def ai_status(
    orchestrator: Annotated[AIOrchestrator, Depends(get_ai_orchestrator)],
) -> dict[str, Any]:
    """The global provider and model, each task's resolved profile, and pricing."""
    return orchestrator.status()
