"""Consume click events from the Redis Stream and batch-insert them into Postgres."""

import asyncio
import logging
import os
from datetime import UTC, datetime
from typing import Any, cast

from redis.exceptions import ResponseError
from sqlalchemy import insert, select

from app.config import settings
from app.db import SessionLocal
from app.models import Click, Link
from app.redis_client import redis

log = logging.getLogger("worker")

GROUP = "click-writers"
# Stable name so a restarted worker picks up its own unacked entries. Running several workers
# needs distinct names (and XAUTOCLAIM for ones that die for good).
CONSUMER = os.environ.get("WORKER_NAME", "worker-1")
BATCH_SIZE = 500
BLOCK_MS = 1000

Entry = tuple[str, dict[str, str]]


def parse_device(ua: str) -> str:
    ua = ua.lower()
    if not ua:
        return "unknown"
    if any(s in ua for s in ("bot", "crawler", "spider", "curl", "wget", "python-requests")):
        return "bot"
    if "ipad" in ua or "tablet" in ua or ("android" in ua and "mobile" not in ua):
        return "tablet"
    if "mobi" in ua or "iphone" in ua:
        return "mobile"
    return "desktop"


async def write_batch(entries: list[Entry]) -> None:
    rows = []
    for _, f in entries:
        try:
            rows.append(
                {
                    "link_id": int(f["link_id"]),
                    "clicked_at": datetime.fromtimestamp(int(f["ts"]) / 1000, UTC),
                    "referrer": f.get("referrer") or None,
                    "device": parse_device(f.get("ua", "")),
                    # shortcut: no GeoIP lookup yet, add one if geo stats are needed
                    "country": None,
                }
            )
        except (KeyError, ValueError):
            log.warning("dropping malformed event %s", f)
    if not rows:
        return
    async with SessionLocal() as session:
        # Links deleted since the click would violate the FK and fail the whole batch: drop them.
        ids = {r["link_id"] for r in rows}
        live = set(await session.scalars(select(Link.id).where(Link.id.in_(ids))))
        rows = [r for r in rows if r["link_id"] in live]
        if rows:
            await session.execute(insert(Click), rows)
            await session.commit()


async def ensure_group() -> None:
    try:
        await redis.xgroup_create(settings.click_stream, GROUP, id="0", mkstream=True)
    except ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


async def consume_once(start_id: str = ">") -> int:
    """Read one batch, write it, ack it. Returns how many entries were handled.

    start_id "0" re-reads this consumer's pending (unacked) entries, e.g. after a crash.
    """
    resp = await redis.xreadgroup(
        GROUP, CONSUMER, {settings.click_stream: start_id}, count=BATCH_SIZE, block=BLOCK_MS
    )
    # RESP2 reply shape: [[stream, [(id, fields), ...]]]
    entries = cast(list[Entry], cast(list[Any], resp)[0][1]) if resp else []
    if not entries:
        return 0
    await write_batch(entries)  # ack only after commit, so a crash means redelivery, not loss
    await redis.xack(settings.click_stream, GROUP, *(eid for eid, _ in entries))
    return len(entries)


async def run() -> None:
    """Consume forever. Any error (Redis or Postgres down, e.g. a free DB waking up) is retried."""
    log.info("consuming %s as %s/%s", settings.click_stream, GROUP, CONSUMER)
    recovered = False
    while True:
        try:
            if not recovered:
                await ensure_group()
                while await consume_once("0"):  # entries left unacked by a previous run
                    pass
                recovered = True
            n = await consume_once()
            if n:
                log.info("wrote %d clicks", n)
        except Exception:
            log.exception("consume failed, retrying")
            # Redo setup: if Redis lost the stream (restart, flush), the group must be recreated.
            recovered = False
            await asyncio.sleep(1)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    await run()


if __name__ == "__main__":
    asyncio.run(main())
