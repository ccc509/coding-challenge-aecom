from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.domain.building import Archived, Building, DoorAdded, Renamed, Replaced
from app.domain.errors import Conflict, InvalidBuilding, NotFound
from app.domain.floor import Floor
from app.domain.models import Adjacency, Door, Neighbor, Room

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _floor(name="L1", level=0, rooms=(1, 2, 3), **kwargs) -> Floor:
    return Floor(
        name=name,
        level=level,
        rooms=[Room(room_id, f"R{room_id}", "OFFICE") for room_id in rooms],
        **kwargs,
    )


def _building(*floors: Floor, version: int = 1) -> Building:
    return Building(
        id=uuid4(),
        name="HQ",
        floors=floors or [_floor()],
        version=version,
        created_at=NOW,
    )


class TestConstruction:
    def test_create_starts_at_version_one_with_no_pending_changes(self):
        building = Building.create(id=uuid4(), name=" HQ ", floors=[_floor()])
        assert (building.name, building.version, building.is_archived) == ("HQ", 1, False)
        assert building.pull_changes() == []

    def test_floors_are_ordered_by_level_then_name(self):
        building = _building(
            _floor("B", 1, rooms=(1,)), _floor("A", 1, rooms=(2,)), _floor("Z", 0, rooms=(3,))
        )
        assert [floor.name for floor in building.floors] == ["Z", "A", "B"]

    def test_rejects_blank_name(self):
        with pytest.raises(InvalidBuilding, match="name is required"):
            Building.create(id=uuid4(), name=" ", floors=[])

    def test_rejects_duplicate_floor_room_and_door_ids(self):
        with pytest.raises(InvalidBuilding, match="floor L1 is duplicated"):
            _building(_floor("L1", 0, rooms=(1,)), _floor("L1", 1, rooms=(2,)))
        with pytest.raises(InvalidBuilding, match="room 1 is duplicated"):
            _building(_floor("A", rooms=(1,)), _floor("B", rooms=(1,)))
        with pytest.raises(InvalidBuilding, match="door 5 is duplicated"):
            _building(
                _floor("A", rooms=(1,), doors=[Door(5, frozenset({1}))]),
                _floor("B", rooms=(2,), doors=[Door(5, frozenset({2}))]),
            )


class TestAddDoor:
    def test_adds_door_bumps_version_and_records_the_change(self):
        building = _building()
        outcome = building.add_door(expected_version=1, door_id=10, room_ids=(2, 1))
        assert outcome.created is True
        assert outcome.door == Door(10, frozenset({1, 2}))
        assert building.version == 2
        assert building.floors[0].neighbors_of(1) == [Neighbor(2, 10)]
        assert building.pull_changes() == [
            DoorAdded("L1", outcome.door, Adjacency(1, 2, 10)),
        ]
        assert building.pull_changes() == []

    def test_fills_the_door_of_existing_neighbors(self):
        building = _building(_floor(neighbors=[(1, 2)]))
        building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))
        assert building.floors[0].adjacencies() == [Adjacency(1, 2, 10)]

    def test_exact_retry_is_a_no_op_at_any_version(self):
        building = _building()
        building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))
        building.pull_changes()
        retry = building.add_door(expected_version=1, door_id=10, room_ids=(2, 1))
        assert retry.created is False
        assert retry.door.id == 10
        assert building.version == 2
        assert building.pull_changes() == []

    def test_retry_is_a_no_op_even_when_archived(self):
        building = _building()
        building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))
        building.archive(expected_version=2, now=NOW)
        assert building.add_door(expected_version=2, door_id=10, room_ids=(1, 2)).created is False

    def test_stale_version(self):
        with pytest.raises(Conflict, match="stale version"):
            _building().add_door(expected_version=7, door_id=10, room_ids=(1, 2))

    def test_archived_building_is_read_only(self):
        building = _building()
        building.archive(expected_version=1, now=NOW)
        with pytest.raises(Conflict, match="archived"):
            building.add_door(expected_version=2, door_id=10, room_ids=(1, 2))

    def test_same_door_id_for_other_rooms_conflicts(self):
        building = _building()
        building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))
        with pytest.raises(Conflict, match="door 10 already exists"):
            building.add_door(expected_version=2, door_id=10, room_ids=(1, 3))

    def test_second_door_on_a_pair_conflicts(self):
        building = _building()
        building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))
        with pytest.raises(Conflict, match="already have a door"):
            building.add_door(expected_version=2, door_id=11, room_ids=(1, 2))
        assert building.version == 2

    def test_same_room_twice(self):
        with pytest.raises(InvalidBuilding, match="two different rooms"):
            _building().add_door(expected_version=1, door_id=10, room_ids=(1, 1))

    def test_unknown_room_reports_the_lowest_missing_id(self):
        with pytest.raises(NotFound, match="room 8 not found"):
            _building().add_door(expected_version=1, door_id=10, room_ids=(9, 8))

    def test_rooms_must_share_a_floor(self):
        building = _building(_floor("A", rooms=(1,)), _floor("B", level=1, rooms=(2,)))
        with pytest.raises(InvalidBuilding, match="same floor"):
            building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))

    def test_door_id_taken_on_another_floor_conflicts(self):
        building = _building(
            _floor("A", rooms=(1, 2)),
            _floor("B", level=1, rooms=(3, 4), doors=[Door(10, frozenset({3}))]),
        )
        with pytest.raises(Conflict, match="door 10 already exists"):
            building.add_door(expected_version=1, door_id=10, room_ids=(1, 2))

    def test_failed_add_changes_nothing(self):
        building = _building()
        with pytest.raises(NotFound):
            building.add_door(expected_version=1, door_id=10, room_ids=(1, 9))
        assert building.version == 1
        assert building.pull_changes() == []


class TestReplace:
    def test_swaps_name_and_floors_and_bumps_version(self):
        building = _building()
        before = building.floors
        building.replace(expected_version=1, name=" New ", floors=[_floor("X", rooms=(7,))])
        assert building.name == "New"
        assert [floor.name for floor in building.floors] == ["X"]
        assert building.version == 2
        assert building.pull_changes() == [Replaced(previous=before)]

    def test_replaced_floors_serve_later_add_door_calls(self):
        building = _building()
        building.replace(expected_version=1, name="HQ", floors=[_floor("X", rooms=(7, 8))])
        with pytest.raises(NotFound):
            building.add_door(expected_version=2, door_id=10, room_ids=(1, 2))
        building.add_door(expected_version=2, door_id=10, room_ids=(7, 8))

    def test_invalid_replacement_leaves_the_building_untouched(self):
        building = _building()
        with pytest.raises(InvalidBuilding):
            building.replace(
                expected_version=1,
                name="Broken",
                floors=[_floor("A", rooms=(1,)), _floor("B", level=1, rooms=(1,))],
            )
        assert building.name == "HQ"
        assert building.floors[0].name == "L1"
        assert building.version == 1
        assert building.pull_changes() == []

    def test_stale_and_archived(self):
        building = _building()
        with pytest.raises(Conflict, match="stale version"):
            building.replace(expected_version=2, name="HQ", floors=[])
        building.archive(expected_version=1, now=NOW)
        with pytest.raises(Conflict, match="archived"):
            building.replace(expected_version=2, name="HQ", floors=[])


class TestArchive:
    def test_marks_archived_and_bumps_version(self):
        building = _building()
        building.archive(expected_version=1, now=NOW)
        assert building.archived_at == NOW
        assert building.version == 2
        assert building.pull_changes() == [Archived()]

    def test_archiving_twice_conflicts(self):
        building = _building()
        building.archive(expected_version=1, now=NOW)
        with pytest.raises(Conflict, match="archived"):
            building.archive(expected_version=2, now=NOW)

    def test_stale_version(self):
        with pytest.raises(Conflict, match="stale version"):
            _building().archive(expected_version=3, now=NOW)


class TestRename:
    def test_changes_only_the_name_and_bumps_version(self):
        building = _building()
        floors = building.floors
        building.rename(expected_version=1, name=" Tower ")
        assert (building.name, building.version) == ("Tower", 2)
        assert building.floors == floors
        assert building.pull_changes() == [Renamed()]

    def test_blank_name_changes_nothing(self):
        building = _building()
        with pytest.raises(InvalidBuilding, match="name is required"):
            building.rename(expected_version=1, name="  ")
        assert (building.name, building.version) == ("HQ", 1)
        assert building.pull_changes() == []

    def test_stale_and_archived(self):
        building = _building()
        with pytest.raises(Conflict, match="stale version"):
            building.rename(expected_version=4, name="X")
        building.archive(expected_version=1, now=NOW)
        with pytest.raises(Conflict, match="archived"):
            building.rename(expected_version=2, name="X")
