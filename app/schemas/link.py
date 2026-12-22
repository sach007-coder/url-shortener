from datetime import UTC, datetime

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    computed_field,
    field_validator,
)

from app.config import settings


class LinkCreate(BaseModel):
    url: HttpUrl
    custom_alias: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{3,32}$")
    expires_at: AwareDatetime | None = None

    @field_validator("expires_at")
    @classmethod
    def must_be_future(cls, v: datetime | None) -> datetime | None:
        if v is not None and v <= datetime.now(UTC):
            raise ValueError("expires_at must be in the future")
        return v


class LinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    long_url: str
    expires_at: datetime | None
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def short_url(self) -> str:
        return f"{settings.base_url}/{self.code}"


class LinkPage(BaseModel):
    items: list[LinkOut]
    total: int
    page: int
    size: int
