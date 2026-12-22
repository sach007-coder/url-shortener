from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Link
from app.schemas.link import LinkCreate
from app.services import cache
from app.services.codegen import generate_code

# Aliases that would shadow real routes.
RESERVED_CODES = {"api", "docs", "redoc", "health"}
MAX_CODE_ATTEMPTS = 5


class AliasTakenError(Exception):
    pass


class LinkNotFoundError(Exception):
    pass


class LinkExpiredError(Exception):
    pass


async def _insert(session: AsyncSession, link: Link) -> bool:
    """Insert and rely on the UNIQUE index for the collision check (no check-then-insert race)."""
    session.add(link)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return False
    return True


async def create_link(session: AsyncSession, data: LinkCreate, user_id: int | None) -> Link:
    fields = {"long_url": str(data.url), "user_id": user_id, "expires_at": data.expires_at}
    if data.custom_alias:
        if data.custom_alias.lower() in RESERVED_CODES:
            raise AliasTakenError
        link = Link(code=data.custom_alias, **fields)
        if not await _insert(session, link):
            raise AliasTakenError
        return link
    for _ in range(MAX_CODE_ATTEMPTS):
        link = Link(code=generate_code(), **fields)
        if await _insert(session, link):
            return link
    raise RuntimeError("could not generate a unique code")


async def resolve(session: AsyncSession, code: str) -> cache.CachedLink:
    """Cache-aside lookup used by the redirect path."""
    link = await cache.get_link(code)
    if link is None:
        row = (
            await session.execute(
                select(Link.id, Link.long_url, Link.expires_at).where(Link.code == code)
            )
        ).first()
        if row is None:
            raise LinkNotFoundError
        link = cache.CachedLink(id=row.id, url=row.long_url, expires_at=row.expires_at)
        await cache.set_link(code, link)
    if link.expires_at is not None and link.expires_at <= datetime.now(UTC):
        raise LinkExpiredError
    return link


async def get_by_code(session: AsyncSession, code: str) -> Link | None:
    return await session.scalar(select(Link).where(Link.code == code))


async def list_links(
    session: AsyncSession, user_id: int, page: int, size: int
) -> tuple[list[Link], int]:
    mine = Link.user_id == user_id
    total = await session.scalar(select(func.count()).select_from(Link).where(mine)) or 0
    rows = await session.scalars(
        select(Link)
        .where(mine)
        .order_by(Link.created_at.desc(), Link.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return list(rows), total


async def get_owned(session: AsyncSession, code: str, user_id: int) -> Link:
    """Someone else's link is reported as not found, so codes can't be probed for owners."""
    link = await get_by_code(session, code)
    if link is None or link.user_id != user_id:
        raise LinkNotFoundError
    return link


async def delete_link(session: AsyncSession, code: str, user_id: int) -> None:
    link = await get_owned(session, code, user_id)
    await session.delete(link)
    await session.commit()
    await cache.invalidate(code)
