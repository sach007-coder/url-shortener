from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str
    jwt_secret: str
    # Render sets RENDER_EXTERNAL_URL to the service's public URL, so no manual config is needed.
    base_url: str = Field(
        "http://localhost:8000", validation_alias=AliasChoices("BASE_URL", "RENDER_EXTERNAL_URL")
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    cache_enabled: bool = True
    cache_ttl_seconds: int = 86_400
    rate_limit_requests: int = 20
    rate_limit_window_seconds: int = 60
    click_stream: str = "clicks"
    click_stream_maxlen: int = 1_000_000
    # Free hosts have no background-worker tier: run the click consumer inside the API process.
    run_worker_in_api: bool = False

    @field_validator("database_url")
    @classmethod
    def use_asyncpg(cls, v: str) -> str:
        # Hosts like Railway and Render hand out postgres:// URLs; SQLAlchemy async needs asyncpg.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                v = "postgresql+asyncpg://" + v.removeprefix(prefix)
        # asyncpg rejects libpq's sslmode/channel_binding (Neon adds both): use its `ssl` instead.
        parts = urlsplit(v)
        query = []
        for key, value in parse_qsl(parts.query):
            if key == "sslmode":
                query.append(("ssl", value))
            elif key != "channel_binding":
                query.append((key, value))
        return urlunsplit(parts._replace(query=urlencode(query)))


settings = Settings()  # required values come from the environment
