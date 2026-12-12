from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.domain.errors import Conflict, InvalidBuilding, NotFound
from app.domain.graph import building_from_draft, plan_add_door
from app.domain.models import (
    AdjacentRoomDraft,
    DirectedLink,
    DoorDraft,
    FloorDraft,
    RoomDraft,
)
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
    return building_from_draft(
        draft,
        building_id=uuid4(),
        version=1,
        archived_at=None,
        created_at=datetime.now(timezone.utc),
    )


class TestBuildingFromDraftValid:
    def test_accepts_mutual_internal_door(self):
        building = building_from()
        floor = building.floors[0]
        assert floor.rooms[ROOM_A].adjacent_rooms[ROOM_B] == DOOR_INTERNAL
        assert floor.rooms[ROOM_B].adjacent_rooms[ROOM_A] == DOOR_INTERNAL
        assert floor.doors[DOOR_INTERNAL].connects_rooms == frozenset({ROOM_A, ROOM_B})

    def test_accepts_neighbor_pair_without_door(self):
        building = building_from(two_room_draft(extra_neighbor_without_door=True))
        floor = building.floors[0]
        assert floor.rooms[ROOM_A].adjacent_rooms[ROOM_C] is None
        assert floor.rooms[ROOM_C].adjacent_rooms[ROOM_A] is None

    def test_accepts_external_door(self):
        building = building_from(two_room_draft(include_external=True))
        door = building.floors[0].doors[DOOR_EXTERNAL]
        assert door.is_external is True
        assert door.connects_rooms == frozenset({ROOM_A})
        assert DOOR_EXTERNAL not in building.floors[0].rooms[ROOM_A].adjacent_rooms.values()


class TestBuildingFromDraftRejects:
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
            doors=(
                DoorDraft(id=0, is_external=False, connects_rooms=(ROOM_A, ROOM_B)),
            )
        )
        with pytest.raises(InvalidBuilding, match="door id must be positive"):
            _from_draft(draft)

    def test_door_repeats_room(self):
        draft = two_room_draft(
            doors=(
                DoorDraft(id=DOOR_INTERNAL, is_external=False, connects_rooms=(ROOM_A, ROOM_A)),
            )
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
        draft = two_room_draft(floors=(floor, FloorDraft(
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
        )))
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
            doors=(
                DoorDraft(id=DOOR_INTERNAL, is_external=True, connects_rooms=(ROOM_A,)),
            )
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
            doors=(
                DoorDraft(id=DOOR_EXTERNAL, is_external=True, connects_rooms=(ROOM_A,)),
            ),
        )
        with pytest.raises(InvalidBuilding, match="does not connect rooms"):
            _from_draft(draft)


class TestPlanAddDoor:
    def test_both_links_absent_creates_links(self):
        plan = plan_add_door(
            door_id=DOOR_INTERNAL,
            room_a=ROOM_A,
            room_b=ROOM_B,
            rooms_found={ROOM_A, ROOM_B},
            same_floor=True,
            link_a_to_b=DirectedLink(present=False, door_id=None),
            link_b_to_a=DirectedLink(present=False, door_id=None),
        )
        assert plan.create_links is True
        assert plan.door_id == DOOR_INTERNAL

    def test_both_links_present_null_door_fills_existing(self):
        plan = plan_add_door(
            door_id=DOOR_INTERNAL,
            room_a=ROOM_A,
            room_b=ROOM_B,
            rooms_found={ROOM_A, ROOM_B},
            same_floor=True,
            link_a_to_b=DirectedLink(present=True, door_id=None),
            link_b_to_a=DirectedLink(present=True, door_id=None),
        )
        assert plan.create_links is False

    def test_both_links_already_have_door_raises_conflict(self):
        with pytest.raises(Conflict, match="already have a door"):
            plan_add_door(
                door_id=99,
                room_a=ROOM_A,
                room_b=ROOM_B,
                rooms_found={ROOM_A, ROOM_B},
                same_floor=True,
                link_a_to_b=DirectedLink(present=True, door_id=DOOR_INTERNAL),
                link_b_to_a=DirectedLink(present=True, door_id=DOOR_INTERNAL),
            )

    def test_one_side_present_raises_invalid(self):
        with pytest.raises(InvalidBuilding, match="inconsistent"):
            plan_add_door(
                door_id=DOOR_INTERNAL,
                room_a=ROOM_A,
                room_b=ROOM_B,
                rooms_found={ROOM_A, ROOM_B},
                same_floor=True,
                link_a_to_b=DirectedLink(present=True, door_id=None),
                link_b_to_a=DirectedLink(present=False, door_id=None),
            )

    def test_sides_disagree_raises_invalid(self):
        with pytest.raises(InvalidBuilding, match="inconsistent"):
            plan_add_door(
                door_id=DOOR_INTERNAL,
                room_a=ROOM_A,
                room_b=ROOM_B,
                rooms_found={ROOM_A, ROOM_B},
                same_floor=True,
                link_a_to_b=DirectedLink(present=True, door_id=None),
                link_b_to_a=DirectedLink(present=True, door_id=DOOR_INTERNAL),
            )

    def test_same_room_twice(self):
        with pytest.raises(InvalidBuilding, match="two different rooms"):
            plan_add_door(
                door_id=DOOR_INTERNAL,
                room_a=ROOM_A,
                room_b=ROOM_A,
                rooms_found={ROOM_A},
                same_floor=True,
                link_a_to_b=DirectedLink(present=False, door_id=None),
                link_b_to_a=DirectedLink(present=False, door_id=None),
            )

    def test_missing_room(self):
        with pytest.raises(NotFound, match="room 2 not found"):
            plan_add_door(
                door_id=DOOR_INTERNAL,
                room_a=ROOM_A,
                room_b=ROOM_B,
                rooms_found={ROOM_A},
                same_floor=True,
                link_a_to_b=DirectedLink(present=False, door_id=None),
                link_b_to_a=DirectedLink(present=False, door_id=None),
            )

    def test_different_floors(self):
        with pytest.raises(InvalidBuilding, match="same floor"):
            plan_add_door(
                door_id=DOOR_INTERNAL,
                room_a=ROOM_A,
                room_b=ROOM_B,
                rooms_found={ROOM_A, ROOM_B},
                same_floor=False,
                link_a_to_b=DirectedLink(present=False, door_id=None),
                link_b_to_a=DirectedLink(present=False, door_id=None),
            )
