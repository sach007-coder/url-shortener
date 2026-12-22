from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from httpx import AsyncClient
from sqlalchemy import update

from app.db import SessionLocal
from app.models import Link


async def _create(client: AsyncClient, **body: object) -> dict[str, object]:
    resp = await client.post("/api/links", json={"url": "https://example.com/page", **body})
    assert resp.status_code == 201, resp.text
    data: dict[str, object] = resp.json()
    return data


async def test_create_returns_short_url(client: AsyncClient) -> None:
    data = await _create(client)
    assert len(str(data["code"])) == 7
    assert str(data["short_url"]).endswith(f"/{data['code']}")
    assert data["long_url"] == "https://example.com/page"


async def test_create_rejects_invalid_url(client: AsyncClient) -> None:
    resp = await client.post("/api/links", json={"url": "javascript:alert(1)"})
    assert resp.status_code == 422


async def test_custom_alias_and_conflict(client: AsyncClient) -> None:
    assert (await _create(client, custom_alias="my-link"))["code"] == "my-link"
    resp = await client.post("/api/links", json={"url": "https://x.com", "custom_alias": "my-link"})
    assert resp.status_code == 409


async def test_reserved_alias_rejected(client: AsyncClient) -> None:
    resp = await client.post("/api/links", json={"url": "https://x.com", "custom_alias": "docs"})
    assert resp.status_code == 409


async def test_code_collision_retries(client: AsyncClient) -> None:
    await _create(client, custom_alias="AAAAAAA")
    with patch("app.services.link_service.generate_code", side_effect=["AAAAAAA", "BBBBBBB"]):
        assert (await _create(client))["code"] == "BBBBBBB"


async def test_redirect_302(client: AsyncClient) -> None:
    code = (await _create(client))["code"]
    resp = await client.get(f"/{code}")
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://example.com/page"


async def test_redirect_unknown_404(client: AsyncClient) -> None:
    assert (await client.get("/nope123")).status_code == 404


async def test_redirect_expired_410(client: AsyncClient) -> None:
    exp = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    code = (await _create(client, expires_at=exp))["code"]
    async with SessionLocal() as s:
        await s.execute(update(Link).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        await s.commit()
    assert (await client.get(f"/{code}")).status_code == 410


async def test_health(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "ok", "redis": "ok"}
