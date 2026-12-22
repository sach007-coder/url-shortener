from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import current_user_id, optional_user_id
from app.db import get_session
from app.schemas.link import LinkCreate, LinkOut, LinkPage
from app.services import link_service, qr, rate_limit

router = APIRouter(prefix="/api/links", tags=["links"])
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Unknown code"}}


async def limit_creation(request: Request, user_id: int | None = Depends(optional_user_id)) -> None:
    host = request.client.host if request.client else "unknown"
    identity = f"user:{user_id}" if user_id is not None else f"ip:{host}"
    retry_after = await rate_limit.hit(identity)
    if retry_after is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )


@router.post(
    "",
    response_model=LinkOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_creation)],
    responses={409: {"description": "Alias taken"}, 429: {"description": "Rate limit exceeded"}},
)
async def create_link(
    data: LinkCreate,
    user_id: int | None = Depends(optional_user_id),
    session: AsyncSession = Depends(get_session),
) -> LinkOut:
    try:
        link = await link_service.create_link(session, data, user_id=user_id)
    except link_service.AliasTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Alias is already taken") from None
    return LinkOut.model_validate(link)


@router.get("", response_model=LinkPage)
async def list_links(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user_id: int = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
) -> LinkPage:
    links, total = await link_service.list_links(session, user_id, page, size)
    return LinkPage(
        items=[LinkOut.model_validate(x) for x in links], total=total, page=page, size=size
    )


@router.delete("/{code}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
async def delete_link(
    code: str,
    user_id: int = Depends(current_user_id),
    session: AsyncSession = Depends(get_session),
) -> None:
    try:
        await link_service.delete_link(session, code, user_id)
    except link_service.LinkNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found") from None


@router.get(
    "/{code}/qr",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, **NOT_FOUND},
)
async def link_qr(code: str, session: AsyncSession = Depends(get_session)) -> Response:
    if await link_service.get_by_code(session, code) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    return Response(
        qr.png(f"{settings.base_url}/{code}"),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )
