import base64
import binascii
from datetime import datetime
from uuid import UUID

from app.domain.errors import InvalidBuilding


def encode_cursor(created_at: datetime, building_id: UUID) -> str:
    payload = f"{created_at.isoformat()}|{building_id}"
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(value: str) -> tuple[datetime, UUID]:
    try:
        padded = value + ("=" * (-len(value) % 4))
        decoded = base64.urlsafe_b64decode(padded.encode()).decode()
        created_raw, building_raw = decoded.split("|", 1)
        created_at = datetime.fromisoformat(created_raw)
        building_id = UUID(building_raw)
    except (ValueError, binascii.Error, UnicodeError) as exc:
        raise InvalidBuilding("invalid cursor") from exc
    if created_at.tzinfo is None:
        raise InvalidBuilding("invalid cursor")
    return created_at, building_id
