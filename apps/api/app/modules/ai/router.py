from fastapi import APIRouter

from app.core.errors import problem_responses
from app.modules.ai import service
from app.modules.ai.service import AIStatus
from app.modules.identity.deps import AppSettings, CurrentAuth

router = APIRouter(prefix="/api/v1/ai", tags=["ai"], responses=problem_responses(401))


@router.get("/status", operation_id="get_ai_status")
def get_status(_auth: CurrentAuth, settings: AppSettings) -> AIStatus:
    """Which AI provider is configured. ``none`` = all features deterministic."""
    return service.status(settings)
