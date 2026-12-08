from fastapi import APIRouter

from app.core.errors import problem_responses
from app.modules.identity.deps import CurrentAuth
from app.modules.overview.schemas import Overview, PeriodName
from app.modules.overview.service import build_overview

router = APIRouter(
    prefix="/api/v1/overview", tags=["overview"], responses=problem_responses(401)
)


@router.get("", operation_id="get_overview", responses=problem_responses(422))
def get_overview(auth: CurrentAuth, period: PeriodName = "7d") -> Overview:
    """Overview metrics for a rolling period ending now (default 7 days)
    compared with the preceding period, the current pipeline, pending actions
    and sync health. All metrics are derived from non-reverted application
    events; see the field descriptions for the exact definitions."""
    return build_overview(auth.db, auth.user.id, period)
