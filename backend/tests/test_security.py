import pytest

from app.security import hash_password, verify_password


def test_hash_verifies_correct_password() -> None:
    password_hash = hash_password("example password")

    assert password_hash.startswith("$argon2id$")
    assert verify_password("example password", password_hash)


def test_hash_rejects_incorrect_password() -> None:
    password_hash = hash_password("example password")

    assert not verify_password("incorrect password", password_hash)


def test_hash_uses_a_unique_salt() -> None:
    first_hash = hash_password("example password")
    second_hash = hash_password("example password")

    assert first_hash != second_hash


@pytest.mark.parametrize(
    "password_hash",
    [
        "not-a-password-hash",
        "$argon2id$v=19$m=65536,t=3,p=4$invalid$invalid",
    ],
)
def test_malformed_hash_is_rejected_safely(password_hash: str) -> None:
    assert not verify_password("example password", password_hash)
