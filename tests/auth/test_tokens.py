import base64
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.auth.tokens import (
    AUDIENCE,
    ISSUER,
    InvalidToken,
    create_access_token,
    decode_access_token,
    require_jwt_secret,
)

SECRET = "x" * 32


def test_round_trip():
    token = create_access_token("admin", secret=SECRET, ttl_seconds=60)
    assert decode_access_token(token, secret=SECRET) == "admin"


def test_expired_token_is_rejected():
    issued = datetime(2020, 1, 1, tzinfo=timezone.utc)
    token = create_access_token("admin", secret=SECRET, ttl_seconds=60, now=issued)
    with pytest.raises(InvalidToken):
        decode_access_token(token, secret=SECRET)


def test_wrong_secret_is_rejected():
    token = create_access_token("admin", secret=SECRET, ttl_seconds=60)
    with pytest.raises(InvalidToken):
        decode_access_token(token, secret="y" * 32)


def test_tampered_token_is_rejected():
    token = create_access_token("admin", secret=SECRET, ttl_seconds=60)
    flipped = token[:-1] + ("a" if token[-1] != "a" else "b")
    with pytest.raises(InvalidToken):
        decode_access_token(flipped, secret=SECRET)


def _segment(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def test_unsigned_token_is_rejected():
    issued = int(datetime.now(timezone.utc).timestamp())
    token = ".".join(
        (
            _segment({"alg": "none", "typ": "JWT"}),
            _segment(
                {
                    "sub": "admin",
                    "iss": ISSUER,
                    "aud": AUDIENCE,
                    "iat": issued,
                    "exp": issued + 60,
                    "typ": "access",
                }
            ),
            "",
        )
    )
    with pytest.raises(InvalidToken):
        decode_access_token(token, secret=SECRET)


def test_token_without_access_type_is_rejected():
    issued = datetime.now(timezone.utc)
    payload = {
        "sub": "admin",
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": issued,
        "exp": issued + timedelta(seconds=60),
    }
    token = jwt.encode(payload, SECRET, algorithm="HS256")
    with pytest.raises(InvalidToken):
        decode_access_token(token, secret=SECRET)


def test_short_secret_is_rejected():
    with pytest.raises(RuntimeError):
        require_jwt_secret("short")
