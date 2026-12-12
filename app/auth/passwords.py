import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(type=Type.ID)
_UNKNOWN_USER_HASH = _hasher.hash("not-a-real-password")
_MAX_PASSWORD_LENGTH = 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def unknown_user_hash() -> str:
    return _UNKNOWN_USER_HASH


def bootstrap_password(configured: str) -> tuple[str, bool]:
    if configured.strip():
        if len(configured) > _MAX_PASSWORD_LENGTH:
            raise RuntimeError("ADMIN_PASSWORD must be at most 128 characters")
        return configured, False
    return secrets.token_urlsafe(18), True
