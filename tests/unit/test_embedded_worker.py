import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.config import settings
from app.main import app


@pytest.mark.parametrize("enabled", [True, False])
async def test_lifespan_runs_worker_only_when_enabled(
    enabled: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "run_worker_in_api", enabled)
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def fake_run() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    # Patch out the connection teardown so the shared test engine/redis stay open.
    with (
        patch("app.main.consumer.run", fake_run),
        patch("app.main.redis", AsyncMock()),
        patch("app.main.engine", AsyncMock()),
    ):
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0)
            assert started.is_set() is enabled
    assert cancelled.is_set() is enabled
