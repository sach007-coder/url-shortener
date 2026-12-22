import os

# Point the app at an isolated test database / Redis DB *before* app modules are imported.
_base_db = os.environ.get("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/x")
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", _base_db.rsplit("/", 1)[0] + "/urlshortener_test"
)
os.environ["REDIS_URL"] = os.environ.get(
    "TEST_REDIS_URL",
    os.environ.get("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/15",
)
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-for-hs256-signing")

from collections.abc import AsyncIterator  # noqa: E402

import asyncpg  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.models  # noqa: E402, F401
from app.config import settings  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.redis_client import redis  # noqa: E402


async def _create_test_db() -> None:
    url = engine.url
    conn = await asyncpg.connect(
        user=url.username, password=url.password, host=url.host, port=url.port, database="postgres"
    )
    try:
        if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database):
            await conn.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await conn.close()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _schema() -> AsyncIterator[None]:
    await _create_test_db()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()
    await redis.aclose()


@pytest_asyncio.fixture(autouse=True)
async def _clean() -> None:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE clicks, links, users RESTART IDENTITY CASCADE"))
    await redis.flushdb()
    settings.cache_enabled = True


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def login(client: AsyncClient, email: str = "a@example.com") -> dict[str, str]:
    creds = {"email": email, "password": "correct-horse"}
    await client.post("/api/auth/register", json=creds)
    token = (await client.post("/api/auth/login", json=creds)).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def auth(client: AsyncClient) -> dict[str, str]:
    return await login(client)
