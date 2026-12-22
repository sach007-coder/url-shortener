from app.services.codegen import ALPHABET, generate_code


def test_code_is_seven_base62_chars() -> None:
    code = generate_code()
    assert len(code) == 7
    assert set(code) <= set(ALPHABET)


def test_codes_are_random() -> None:
    assert len({generate_code() for _ in range(1000)}) == 1000
