import jwt

from app.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_roundtrip() -> None:
    h = hash_password("correct-horse")
    assert h != "correct-horse"
    assert verify_password("correct-horse", h)
    assert not verify_password("wrong", h)
    assert not verify_password("correct-horse", None)


def test_token_roundtrip() -> None:
    assert decode_access_token(create_access_token(42)) == 42


def test_rejects_expired_and_forged_tokens() -> None:
    expired = jwt.encode({"sub": "1", "exp": 0}, settings.jwt_secret, algorithm="HS256")
    forged = jwt.encode({"sub": "1"}, "x" * 32 + "wrong-secret", algorithm="HS256")
    none_alg = jwt.encode({"sub": "1"}, None, algorithm="none")
    assert decode_access_token(expired) is None
    assert decode_access_token(forged) is None
    assert decode_access_token(none_alg) is None
