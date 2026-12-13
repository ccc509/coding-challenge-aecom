from pathlib import Path
from uuid import uuid4

from app.domain.building import Building
from app.domain.drafts import floors_from_draft
from app.domain.models import Neighbor
from app.seed.loader import load_draft

FIXTURE = Path(__file__).resolve().parents[2] / "building_data(1).json"


def test_fixture_loads_and_validates():
    draft = load_draft(FIXTURE)
    building = Building.create(
        id=uuid4(),
        name=draft.name,
        floors=floors_from_draft(draft),
    )

    assert building.name == "AECOM AI Headquarters"
    floor = building.floors[0]
    assert floor.name == "V2-A-05"

    assert floor.neighbors_of(17) == [
        Neighbor(6, 90138),
        Neighbor(7, 85912),
        Neighbor(13, 51076),
        Neighbor(19, 86128),
    ]
    assert floor.neighbors_of(6) == [
        Neighbor(13, None),
        Neighbor(17, 90138),
        Neighbor(19, None),
    ]

    external = floor.doors[127033]
    assert external.is_external is True
    assert external.connects_rooms == frozenset({6})
