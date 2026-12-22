from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import current_user_id
from app.db import get_session
from app.schemas.stats import LinkStats
from app.services import link_service, stats

router = APIRouter(prefix="/api/links", tags=["stats"])


@router.get(
    "/{code}/stats", response_model=LinkStats, responses={404: {"description": "Unknown code"}}
)
async def link_stats(
    code: str,
    days: int = Query(30, ge=1, le=365, description="Window for clicks_per_day"),
    user_id: int = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
) -> LinkStats:
    try:
        link = await link_service.get_owned(session, code, user_id)
    except link_service.LinkNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found") from None
    return await stats.link_stats(session, link.id, days)
