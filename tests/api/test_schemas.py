from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.schemas.building import (
    BuildingCreate,
    DoorCreate,
    building_out,
    door_out,
)
from app.domain.building import Building
from app.domain.floor import Floor
from app.domain.models import Door, Room
from tests.factories import DOOR_INTERNAL, ROOM_A, ROOM_B


def _minimal_create(**overrides) -> dict:
    payload = {
        "name": "  HQ  ",
        "floors": [
            {
                "floor_name": "  L1  ",
                "level": 0,
                "rooms": [
                    {
                        "id": ROOM_A,
                        "name": "  A  ",
                        "category": "  OFFICE  ",
                        "adjacent_rooms": [{"room_id": ROOM_B, "door_id": DOOR_INTERNAL}],
                    },
                    {
                        "id": ROOM_B,
                        "name": "B",
                        "category": "HALLWAY",
                        "adjacent_rooms": [{"room_id": ROOM_A, "door_id": DOOR_INTERNAL}],
                    },
                ],
                "doors": [
                    {
                        "id": DOOR_INTERNAL,
                        "is_external": False,
                        "connects_rooms": [ROOM_B, ROOM_A],
                    }
                ],
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_building_create_trims_and_to_draft():
    create = BuildingCreate.model_validate(_minimal_create())
    draft = create.to_draft()
    assert draft.name == "HQ"
    assert draft.floors[0].floor_name == "L1"
    assert draft.floors[0].rooms[0].name == "A"
    assert draft.floors[0].rooms[0].category == "OFFICE"


def test_building_create_rejects_blank_name():
    with pytest.raises(ValidationError):
        BuildingCreate.model_validate(_minimal_create(name="   "))


def test_door_create_rejects_non_positive_id():
    with pytest.raises(ValidationError):
        DoorCreate(id=0, room_ids=(ROOM_A, ROOM_B), version=1)


def test_door_create_rejects_version_below_one():
    with pytest.raises(ValidationError):
        DoorCreate(id=1, room_ids=(ROOM_A, ROOM_B), version=0)


def test_door_create_rejects_equal_room_ids():
    with pytest.raises(ValidationError):
        DoorCreate(id=1, room_ids=(ROOM_A, ROOM_A), version=1)


def test_building_out_sorts_nested_collections():
    building = Building(
        id=uuid4(),
        name="HQ",
        version=1,
        archived_at=None,
        created_at=datetime.now(timezone.utc),
        floors=[
            Floor(
                name="B",
                level=1,
                rooms=[Room(2, "Two", "A"), Room(1, "One", "B"), Room(5, "Five", "A")],
                neighbors=[(2, 5), (2, 1)],
                doors=[
                    Door(10, frozenset({1, 2})),
                    Door(30, frozenset({5})),
                    Door(20, frozenset({2})),
                ],
            ),
            Floor(name="A", level=0, rooms=[]),
        ],
    )
    out = building_out(building)
    assert [floor.floor_name for floor in out.floors] == ["A", "B"]
    assert [room.id for room in out.floors[1].rooms] == [1, 2, 5]
    two = out.floors[1].rooms[1]
    assert [(link.room_id, link.door_id) for link in two.adjacent_rooms] == [(1, 10), (5, None)]
    assert [door.id for door in out.floors[1].doors] == [10, 20, 30]
    assert out.floors[1].doors[0].connects_rooms == [1, 2]
    assert [door.is_external for door in out.floors[1].doors] == [False, True, True]


def test_door_out_sorts_connects_rooms():
    door = Door(id=5, connects_rooms=frozenset({9, 3}))
    out = door_out(door, version=4)
    assert out.connects_rooms == [3, 9]
    assert out.version == 4
