from datetime import datetime, timedelta, timezone

import jwt
from jwt.exceptions import PyJWTError

ISSUER = "building-management-api"
AUDIENCE = "building-management-api"
_MIN_SECRET_LENGTH = 32


class InvalidToken(Exception):
    pass


def require_jwt_secret(secret: str) -> str:
    if len(secret) < _MIN_SECRET_LENGTH:
        raise RuntimeError("JWT_SECRET must be set to at least 32 characters")
    return secret


def require_access_token_ttl(ttl_seconds: int) -> int:
    if ttl_seconds < 1:
        raise RuntimeError("ACCESS_TOKEN_TTL_SECONDS must be at least 1")
    return ttl_seconds


def create_access_token(
    subject: str,
    *,
    secret: str,
    ttl_seconds: int,
    now: datetime | None = None,
) -> str:
    require_jwt_secret(secret)
    require_access_token_ttl(ttl_seconds)
    issued = now or datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued,
        "exp": issued + timedelta(seconds=ttl_seconds),
        "typ": "access",
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str, *, secret: str) -> str:
    require_jwt_secret(secret)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except PyJWTError as exc:
        raise InvalidToken from exc
    if payload.get("typ") != "access":
        raise InvalidToken
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        raise InvalidToken
    return subject
