import pytest

from app.config import Settings


@pytest.mark.parametrize(
    "url",
    [
        "postgres://u:p@h:5432/db",
        "postgresql://u:p@h:5432/db",
        "postgresql+asyncpg://u:p@h:5432/db",
    ],
)
def test_database_url_uses_asyncpg(url: str) -> None:
    s = Settings(database_url=url, redis_url="redis://x", jwt_secret="s")
    assert s.database_url == "postgresql+asyncpg://u:p@h:5432/db"


def test_neon_ssl_params_translated_for_asyncpg() -> None:
    url = "postgresql://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require"
    s = Settings(database_url=url, redis_url="redis://x", jwt_secret="s")
    assert s.database_url == "postgresql+asyncpg://u:p@ep-x.neon.tech/db?ssl=require"


def test_base_url_falls_back_to_render_external_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BASE_URL", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://url-shortener.onrender.com")
    s = Settings(database_url="postgresql://u:p@h/db", redis_url="redis://x", jwt_secret="s")
    assert s.base_url == "https://url-shortener.onrender.com"
