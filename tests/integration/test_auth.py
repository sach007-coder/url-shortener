from httpx import AsyncClient

CREDS = {"email": "Me@Example.com", "password": "correct-horse"}


async def test_register_login_flow(client: AsyncClient) -> None:
    resp = await client.post("/api/auth/register", json=CREDS)
    assert resp.status_code == 201
    assert resp.json()["email"] == "me@example.com"
    assert "password" not in resp.text
    resp = await client.post("/api/auth/login", json={**CREDS, "email": "me@example.com"})
    assert resp.status_code == 200
    assert resp.json()["token_type"] == "bearer"


async def test_duplicate_email_409(client: AsyncClient) -> None:
    await client.post("/api/auth/register", json=CREDS)
    assert (await client.post("/api/auth/register", json=CREDS)).status_code == 409


async def test_bad_login_401(client: AsyncClient) -> None:
    await client.post("/api/auth/register", json=CREDS)
    wrong = await client.post("/api/auth/login", json={**CREDS, "password": "wrong-horse"})
    unknown = await client.post("/api/auth/login", json={**CREDS, "email": "no@example.com"})
    assert wrong.status_code == unknown.status_code == 401


async def test_register_validation_422(client: AsyncClient) -> None:
    for body in (
        {"email": "not-an-email", "password": "correct-horse"},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "x" * 73},
    ):
        assert (await client.post("/api/auth/register", json=body)).status_code == 422


async def test_bad_token_401(client: AsyncClient) -> None:
    headers = {"Authorization": "Bearer not-a-jwt"}
    assert (await client.get("/api/links", headers=headers)).status_code == 401
    resp = await client.post("/api/links", json={"url": "https://x.com"}, headers=headers)
    assert resp.status_code == 401
