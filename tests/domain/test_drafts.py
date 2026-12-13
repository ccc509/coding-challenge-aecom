from uuid import uuid4

import pytest

from app.domain.building import Building
from app.domain.drafts import (
    AdjacentRoomDraft,
    DoorDraft,
    FloorDraft,
    RoomDraft,
    floors_from_draft,
)
from app.domain.errors import InvalidBuilding
from app.domain.models import Neighbor
from tests.factories import (
    DOOR_EXTERNAL,
    DOOR_INTERNAL,
    FLOOR_NAME,
    ROOM_A,
    ROOM_B,
    ROOM_C,
    building_from,
    two_room_draft,
)


def _from_draft(draft):
    return Building.create(
        id=uuid4(),
        name=draft.name,
        floors=floors_from_draft(draft),
    )


class TestDraftValid:
    def test_accepts_mutual_internal_door(self):
        building = building_from()
        floor = building.floors[0]
        assert floor.neighbors_of(ROOM_A) == [Neighbor(room_id=ROOM_B, door_id=DOOR_INTERNAL)]
        assert floor.neighbors_of(ROOM_B) == [Neighbor(room_id=ROOM_A, door_id=DOOR_INTERNAL)]
        assert floor.doors[DOOR_INTERNAL].connects_rooms == frozenset({ROOM_A, ROOM_B})

    def test_accepts_neighbor_pair_without_door(self):
        building = building_from(two_room_draft(extra_neighbor_without_door=True))
        floor = building.floors[0]
        assert Neighbor(room_id=ROOM_C, door_id=None) in floor.neighbors_of(ROOM_A)
        assert floor.neighbors_of(ROOM_C) == [Neighbor(room_id=ROOM_A, door_id=None)]

    def test_accepts_external_door(self):
        building = building_from(two_room_draft(include_external=True))
        door = building.floors[0].doors[DOOR_EXTERNAL]
        assert door.is_external is True
        assert door.connects_rooms == frozenset({ROOM_A})
        neighbor_doors = {n.door_id for n in building.floors[0].neighbors_of(ROOM_A)}
        assert DOOR_EXTERNAL not in neighbor_doors


class TestDraftRejects:
    def test_blank_name(self):
        with pytest.raises(InvalidBuilding, match="name is required"):
            _from_draft(two_room_draft(name="   "))

    def test_blank_floor_name(self):
        with pytest.raises(InvalidBuilding, match="floor name is required"):
            _from_draft(two_room_draft(floor_name="  "))

    def test_blank_room_name(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="  ",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_B, door_id=DOOR_INTERNAL),),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=DOOR_INTERNAL),),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="room name and category are required"):
            _from_draft(draft)

    def test_blank_category(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="  ",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_B, door_id=DOOR_INTERNAL),),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=DOOR_INTERNAL),),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="room name and category are required"):
            _from_draft(draft)

    def test_non_positive_room_id(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=0,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_B, door_id=DOOR_INTERNAL),),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=0, door_id=DOOR_INTERNAL),),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="room id must be positive"):
            _from_draft(draft)

    def test_non_positive_neighbor_id(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=0, door_id=DOOR_INTERNAL),),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=DOOR_INTERNAL),),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="neighbor room id must be positive"):
            _from_draft(draft)

    def test_non_positive_door_id_in_link(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_B, door_id=-1),),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=-1),),
                ),
            ),
            include_internal_door=False,
        )
        with pytest.raises(InvalidBuilding, match="door id must be positive"):
            _from_draft(draft)

    def test_non_positive_door_id_on_door(self):
        draft = two_room_draft(
            doors=(DoorDraft(id=0, is_external=False, connects_rooms=(ROOM_A, ROOM_B)),)
        )
        with pytest.raises(InvalidBuilding, match="door id must be positive"):
            _from_draft(draft)

    def test_door_repeats_room(self):
        draft = two_room_draft(
            doors=(DoorDraft(id=DOOR_INTERNAL, is_external=False, connects_rooms=(ROOM_A, ROOM_A)),)
        )
        with pytest.raises(InvalidBuilding, match="repeats a room"):
            _from_draft(draft)

    def test_duplicate_floor_name(self):
        floor = FloorDraft(
            floor_name=FLOOR_NAME,
            level=0,
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(),
                ),
            ),
            doors=(),
        )
        draft = two_room_draft(
            floors=(
                floor,
                FloorDraft(
                    floor_name=FLOOR_NAME,
                    level=1,
                    rooms=(
                        RoomDraft(
                            id=ROOM_B,
                            name="Room B",
                            category="HALLWAY",
                            adjacent_rooms=(),
                        ),
                    ),
                    doors=(),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="is duplicated"):
            _from_draft(draft)

    def test_duplicate_room_id(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(),
                ),
                RoomDraft(
                    id=ROOM_A,
                    name="Other",
                    category="HALLWAY",
                    adjacent_rooms=(),
                ),
            ),
            include_internal_door=False,
        )
        with pytest.raises(InvalidBuilding, match="is duplicated"):
            _from_draft(draft)

    def test_duplicate_door_id(self):
        draft = two_room_draft(
            include_external=True,
            doors=(
                DoorDraft(id=DOOR_INTERNAL, is_external=False, connects_rooms=(ROOM_A, ROOM_B)),
                DoorDraft(id=DOOR_INTERNAL, is_external=True, connects_rooms=(ROOM_A,)),
            ),
        )
        with pytest.raises(InvalidBuilding, match="is duplicated"):
            _from_draft(draft)

    def test_room_lists_neighbor_twice(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(
                        AdjacentRoomDraft(room_id=ROOM_B, door_id=DOOR_INTERNAL),
                        AdjacentRoomDraft(room_id=ROOM_B, door_id=DOOR_INTERNAL),
                    ),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=DOOR_INTERNAL),),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="more than once"):
            _from_draft(draft)

    def test_room_adjacent_to_itself(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=None),),
                ),
            ),
            include_internal_door=False,
        )
        with pytest.raises(InvalidBuilding, match="cannot be adjacent to itself"):
            _from_draft(draft)

    def test_neighbor_not_on_floor(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=99, door_id=None),),
                ),
            ),
            include_internal_door=False,
        )
        with pytest.raises(InvalidBuilding, match="not on this floor"):
            _from_draft(draft)

    def test_pair_disagrees_on_door(self):
        draft = two_room_draft(
            rooms=(
                RoomDraft(
                    id=ROOM_A,
                    name="Room A",
                    category="OFFICE",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_B, door_id=DOOR_INTERNAL),),
                ),
                RoomDraft(
                    id=ROOM_B,
                    name="Room B",
                    category="HALLWAY",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=ROOM_A, door_id=None),),
                ),
            )
        )
        with pytest.raises(InvalidBuilding, match="do not agree"):
            _from_draft(draft)

    def test_cited_door_missing(self):
        draft = two_room_draft(include_internal_door=False)
        with pytest.raises(InvalidBuilding, match="is not on this floor"):
            _from_draft(draft)

    def test_cited_door_is_external(self):
        draft = two_room_draft(
            doors=(DoorDraft(id=DOOR_INTERNAL, is_external=True, connects_rooms=(ROOM_A,)),)
        )
        with pytest.raises(InvalidBuilding, match="does not connect rooms"):
            _from_draft(draft)

    def test_cited_door_connects_different_pair(self):
        draft = two_room_draft(
            extra_neighbor_without_door=True,
            doors=(
                DoorDraft(id=DOOR_INTERNAL, is_external=False, connects_rooms=(ROOM_A, ROOM_C)),
            ),
        )
        with pytest.raises(InvalidBuilding, match="does not connect rooms"):
            _from_draft(draft)

    def test_internal_door_not_between_its_rooms(self):
        draft = two_room_draft(
            neighbor_door_id=None,
            include_internal_door=True,
        )
        with pytest.raises(InvalidBuilding, match="must be the door between its two rooms"):
            _from_draft(draft)

    def test_external_door_wrong_room_count(self):
        draft = two_room_draft(
            doors=(
                DoorDraft(id=DOOR_INTERNAL, is_external=False, connects_rooms=(ROOM_A, ROOM_B)),
                DoorDraft(id=DOOR_EXTERNAL, is_external=True, connects_rooms=(ROOM_A, ROOM_B)),
            )
        )
        with pytest.raises(InvalidBuilding, match="must connect one room"):
            _from_draft(draft)

    def test_external_door_used_as_neighbor_door(self):
        draft = two_room_draft(
            neighbor_door_id=DOOR_EXTERNAL,
            doors=(DoorDraft(id=DOOR_EXTERNAL, is_external=True, connects_rooms=(ROOM_A,)),),
        )
        with pytest.raises(InvalidBuilding, match="does not connect rooms"):
            _from_draft(draft)
