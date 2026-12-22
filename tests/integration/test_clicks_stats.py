import asyncio
from datetime import UTC, datetime
from unittest.mock import patch

from httpx import AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select

from app.config import settings
from app.db import SessionLocal
from app.models import Click, Link
from app.redis_client import redis
from tests.conftest import login
from worker import consumer

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148"


async def _code(client: AsyncClient, headers: dict[str, str] | None = None) -> str:
    resp = await client.post("/api/links", json={"url": "https://example.com"}, headers=headers)
    return str(resp.json()["code"])


async def _click_count() -> int:
    async with SessionLocal() as s:
        return await s.scalar(select(func.count()).select_from(Click)) or 0


async def test_redirect_publishes_click_event(client: AsyncClient) -> None:
    code = await _code(client)
    await client.get(
        f"/{code}", headers={"referer": "https://news.ycombinator.com/", "user-agent": IPHONE}
    )
    [(_, event)] = await redis.xrange(settings.click_stream)
    assert event["referrer"] == "https://news.ycombinator.com/"
    assert event["ua"] == IPHONE


async def test_redirect_survives_stream_failure(client: AsyncClient) -> None:
    code = await _code(client)
    with patch("app.services.clicks.redis.xadd", side_effect=RedisError("down")):
        assert (await client.get(f"/{code}")).status_code == 302


async def test_worker_batches_into_postgres_and_acks(client: AsyncClient) -> None:
    await consumer.ensure_group()
    code = await _code(client)
    for _ in range(3):
        await client.get(f"/{code}", headers={"user-agent": IPHONE})
    assert await consumer.consume_once() == 3
    assert await _click_count() == 3
    pending = await redis.xpending(settings.click_stream, consumer.GROUP)
    assert pending["pending"] == 0


async def test_worker_drops_clicks_for_deleted_links_and_malformed(client: AsyncClient) -> None:
    await consumer.ensure_group()
    code = await _code(client)
    await client.get(f"/{code}")
    await redis.xadd(settings.click_stream, {"garbage": "1"})
    async with SessionLocal() as s:
        await s.execute(delete(Link))
        await s.commit()
    assert await consumer.consume_once() == 2  # both handled and acked, none written
    assert await _click_count() == 0


async def test_stats(client: AsyncClient, auth: dict[str, str]) -> None:
    await consumer.ensure_group()
    code = await _code(client, auth)
    await client.get(f"/{code}", headers={"referer": "https://t.co/x", "user-agent": IPHONE})
    await client.get(f"/{code}", headers={"referer": "https://t.co/x", "user-agent": IPHONE})
    await client.get(f"/{code}", headers={"user-agent": "Mozilla/5.0 (Macintosh)"})
    await consumer.consume_once()

    resp = await client.get(f"/api/links/{code}/stats", headers=auth)
    assert resp.status_code == 200
    assert resp.json() == {
        "total_clicks": 3,
        "clicks_per_day": [{"day": datetime.now(UTC).date().isoformat(), "clicks": 3}],
        "top_referrers": [{"name": "https://t.co/x", "clicks": 2}, {"name": "direct", "clicks": 1}],
        "devices": [{"name": "mobile", "clicks": 2}, {"name": "desktop", "clicks": 1}],
    }


async def test_stats_unknown_404(client: AsyncClient, auth: dict[str, str]) -> None:
    assert (await client.get("/api/links/nope123/stats", headers=auth)).status_code == 404


async def test_stats_requires_owner(client: AsyncClient, auth: dict[str, str]) -> None:
    code = await _code(client, auth)
    assert (await client.get(f"/api/links/{code}/stats")).status_code == 401
    other = await login(client, "b@example.com")
    assert (await client.get(f"/api/links/{code}/stats", headers=other)).status_code == 404
    anon_code = await _code(client)  # anonymous links have no owner, so no one sees their stats
    assert (await client.get(f"/api/links/{anon_code}/stats", headers=auth)).status_code == 404


async def test_worker_recovers_when_stream_is_lost(client: AsyncClient) -> None:
    """A Redis restart without persistence drops the stream and group; the worker recreates them."""
    code = await _code(client)
    task = asyncio.create_task(consumer.run())
    try:
        await asyncio.sleep(0.2)  # group created
        await redis.delete(settings.click_stream)  # simulate Redis losing the stream
        await asyncio.sleep(0.2)  # worker hits NOGROUP and goes into retry
        await client.get(f"/{code}")
        async with asyncio.timeout(5):
            while await _click_count() == 0:  # noqa: ASYNC110 (polling Postgres, no event)
                await asyncio.sleep(0.1)
    finally:
        task.cancel()
