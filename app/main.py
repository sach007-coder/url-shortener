import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.db import engine
from app.redis_client import redis
from app.routers import auth, links, redirect, stats
from worker import consumer


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    worker = asyncio.create_task(consumer.run()) if settings.run_worker_in_api else None
    yield
    if worker:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
    await redis.aclose()
    await engine.dispose()


app = FastAPI(title="URL Shortener", version="0.1.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(links.router)
app.include_router(stats.router)


@app.get("/health", tags=["health"])
async def health() -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception:
        checks["db"] = "down"
    try:
        await redis.ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "down"
    healthy = all(v == "ok" for v in checks.values())
    return JSONResponse(
        {"status": "ok" if healthy else "degraded", **checks}, status_code=200 if healthy else 503
    )


# Last: the catch-all /{code} must not shadow /docs, /health or /api/*.
app.include_router(redirect.router)
