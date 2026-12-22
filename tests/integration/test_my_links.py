import pytest
from httpx import AsyncClient

from app.config import settings
from app.redis_client import redis
from tests.conftest import login


async def _create(client: AsyncClient, headers: dict[str, str] | None = None) -> str:
    resp = await client.post("/api/links", json={"url": "https://x.com"}, headers=headers)
    assert resp.status_code == 201
    return str(resp.json()["code"])


async def test_list_my_links_paginated(client: AsyncClient, auth: dict[str, str]) -> None:
    codes = [await _create(client, auth) for _ in range(3)]
    await _create(client)  # anonymous, not mine
    await _create(client, await login(client, "b@example.com"))  # someone else's
    resp = await client.get("/api/links", params={"page": 1, "size": 2}, headers=auth)
    body = resp.json()
    assert body["total"] == 3 and body["page"] == 1 and body["size"] == 2
    assert [x["code"] for x in body["items"]] == codes[::-1][:2]  # newest first
    page2 = (await client.get("/api/links", params={"page": 2, "size": 2}, headers=auth)).json()
    assert [x["code"] for x in page2["items"]] == [codes[0]]


async def test_list_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/links")).status_code == 401


async def test_delete_invalidates_cache(client: AsyncClient, auth: dict[str, str]) -> None:
    code = await _create(client, auth)
    assert (await client.get(f"/{code}")).status_code == 302  # now cached
    assert await redis.exists(f"link:{code}")
    assert (await client.delete(f"/api/links/{code}", headers=auth)).status_code == 204
    assert not await redis.exists(f"link:{code}")
    assert (await client.get(f"/{code}")).status_code == 404


async def test_delete_not_owner_404(client: AsyncClient, auth: dict[str, str]) -> None:
    code = await _create(client, auth)
    other = await login(client, "b@example.com")
    assert (await client.delete(f"/api/links/{code}", headers=other)).status_code == 404
    assert (await client.delete(f"/api/links/{code}")).status_code == 401
    assert (await client.get(f"/{code}")).status_code == 302


async def test_rate_limit_is_per_user(
    client: AsyncClient, auth: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_requests", 1)
    await _create(client, auth)
    resp = await client.post("/api/links", json={"url": "https://x.com"}, headers=auth)
    assert resp.status_code == 429
    await _create(client)  # anonymous (IP) bucket is separate


async def test_qr_png(client: AsyncClient) -> None:
    code = await _create(client)
    resp = await client.get(f"/api/links/{code}/qr")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content.startswith(b"\x89PNG")
    assert (await client.get("/api/links/nope123/qr")).status_code == 404
