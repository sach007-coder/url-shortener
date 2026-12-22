import pytest
from httpx import AsyncClient

from app.config import settings


async def test_create_rate_limited(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_requests", 2)
    for _ in range(2):
        assert (await client.post("/api/links", json={"url": "https://x.com"})).status_code == 201
    resp = await client.post("/api/links", json={"url": "https://x.com"})
    assert resp.status_code == 429
    assert 0 < int(resp.headers["retry-after"]) <= settings.rate_limit_window_seconds


async def test_rate_limit_does_not_touch_redirect(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_requests", 1)
    code = (await client.post("/api/links", json={"url": "https://x.com"})).json()["code"]
    for _ in range(3):
        assert (await client.get(f"/{code}")).status_code == 302
