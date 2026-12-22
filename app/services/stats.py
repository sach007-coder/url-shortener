from datetime import UTC, datetime, timedelta

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Click
from app.schemas.stats import CountItem, DailyCount, LinkStats

TOP_REFERRERS = 10


async def link_stats(session: AsyncSession, link_id: int, days: int) -> LinkStats:
    since = datetime.now(UTC) - timedelta(days=days)
    of_link = Click.link_id == link_id

    total = await session.scalar(select(func.count()).where(of_link)) or 0

    day = cast(func.timezone("UTC", Click.clicked_at), Date)
    daily = await session.execute(
        select(day, func.count())
        .where(of_link, Click.clicked_at >= since)
        .group_by(day)
        .order_by(day)
    )
    referrer = func.coalesce(Click.referrer, "direct")
    refs = await session.execute(
        select(referrer, func.count())
        .where(of_link)
        .group_by(referrer)
        .order_by(func.count().desc())
        .limit(TOP_REFERRERS)
    )
    devices = await session.execute(
        select(Click.device, func.count())
        .where(of_link)
        .group_by(Click.device)
        .order_by(func.count().desc())
    )
    return LinkStats(
        total_clicks=total,
        clicks_per_day=[DailyCount(day=d, clicks=c) for d, c in daily.all()],
        top_referrers=[CountItem(name=r, clicks=c) for r, c in refs.all()],
        devices=[CountItem(name=d or "unknown", clicks=c) for d, c in devices.all()],
    )
