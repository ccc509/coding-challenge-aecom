from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.api.cursor import decode_cursor, encode_cursor
from app.domain.errors import InvalidBuilding


def test_encode_decode_round_trip():
    created_at = datetime(2024, 6, 1, 12, 30, 0, tzinfo=timezone.utc)
    building_id = uuid4()
    token = encode_cursor(created_at, building_id)
    assert decode_cursor(token) == (created_at, building_id)


def test_malformed_token_raises():
    with pytest.raises(InvalidBuilding, match="invalid cursor"):
        decode_cursor("not-a-cursor")


def test_naive_datetime_raises():
    created_at = datetime(2024, 6, 1, 12, 30, 0)
    building_id = uuid4()
    token = encode_cursor(created_at, building_id)
    with pytest.raises(InvalidBuilding, match="invalid cursor"):
        decode_cursor(token)
