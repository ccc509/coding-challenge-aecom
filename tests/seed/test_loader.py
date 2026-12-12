from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.domain.graph import building_from_draft
from app.seed.loader import load_draft

FIXTURE = Path(__file__).resolve().parents[2] / "building_data(1).json"


def test_fixture_loads_and_validates():
    draft = load_draft(FIXTURE)
    building = building_from_draft(
        draft,
        building_id=uuid4(),
        version=1,
        archived_at=None,
        created_at=datetime.now(timezone.utc),
    )

    assert building.name == "AECOM AI Headquarters"
    floor = building.floors[0]
    assert floor.floor_name == "V2-A-05"

    room_17 = floor.rooms[17]
    assert room_17.adjacent_rooms == {
        6: 90138,
        7: 85912,
        13: 51076,
        19: 86128,
    }

    room_6 = floor.rooms[6]
    assert room_6.adjacent_rooms == {
        13: None,
        17: 90138,
        19: None,
    }

    external = floor.doors[127033]
    assert external.is_external is True
    assert external.connects_rooms == frozenset({6})
