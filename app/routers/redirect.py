from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.services import clicks, link_service

router = APIRouter(tags=["redirect"])


@router.get(
    "/{code}",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses={404: {"description": "Unknown code"}, 410: {"description": "Link expired"}},
)
async def redirect(
    code: str,
    request: Request,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> RedirectResponse:
    try:
        link = await link_service.resolve(session, code)
    except link_service.LinkNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found") from None
    except link_service.LinkExpiredError:
        raise HTTPException(status.HTTP_410_GONE, "Link has expired") from None
    # Runs after the response is sent, so analytics never adds latency to the redirect.
    background.add_task(
        clicks.publish, link.id, request.headers.get("referer"), request.headers.get("user-agent")
    )
    # 302 (not 301): browsers cache 301s, which would bypass us and lose analytics.
    return RedirectResponse(link.url, status_code=status.HTTP_302_FOUND)
