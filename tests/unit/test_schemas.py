from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.schemas.link import LinkCreate


def test_rejects_invalid_url() -> None:
    with pytest.raises(ValidationError):
        LinkCreate(url="not a url")  # type: ignore[arg-type]


def test_rejects_past_expiry() -> None:
    with pytest.raises(ValidationError):
        LinkCreate(url="https://example.com", expires_at=datetime.now(UTC) - timedelta(minutes=1))  # type: ignore[arg-type]


@pytest.mark.parametrize("alias", ["ab", "has space", "x" * 33, "bad/slash"])
def test_rejects_bad_alias(alias: str) -> None:
    with pytest.raises(ValidationError):
        LinkCreate(url="https://example.com", custom_alias=alias)  # type: ignore[arg-type]
