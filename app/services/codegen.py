import secrets
import string

ALPHABET = string.ascii_letters + string.digits  # base62
CODE_LENGTH = 7  # 62^7 ≈ 3.5e12 codes


def generate_code(length: int = CODE_LENGTH) -> str:
    """Cryptographically random base62 code, so codes can't be enumerated."""
    return "".join(secrets.choice(ALPHABET) for _ in range(length))
