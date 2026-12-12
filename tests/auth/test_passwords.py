import pytest

from app.auth.passwords import bootstrap_password, hash_password, verify_password


def test_hash_verifies_the_same_password():
    password_hash = hash_password("correct horse")
    assert verify_password("correct horse", password_hash)
    assert not verify_password("wrong", password_hash)


def test_invalid_hash_does_not_verify():
    assert not verify_password("correct horse", "not-a-hash")


def test_blank_bootstrap_password_is_generated():
    password, generated = bootstrap_password("  ")
    assert generated
    assert password
    assert " " not in password


def test_configured_bootstrap_password_is_kept():
    password, generated = bootstrap_password("s3cret-value")
    assert password == "s3cret-value"
    assert not generated


def test_long_bootstrap_password_is_rejected():
    with pytest.raises(RuntimeError):
        bootstrap_password("x" * 129)
