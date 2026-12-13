from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.domain.errors import Conflict, InvalidBuilding, NotFound
from app.services.building_service import BuildingService
from tests.factories import (
    DOOR_INTERNAL,
    FLOOR_NAME,
    ROOM_A,
    ROOM_B,
    ROOM_C,
    two_room_draft,
)
from tests.fakes import InMemoryUnitOfWorkFactory

NOW = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
FIXED_ID = UUID("00000000-0000-0000-0000-000000000001")
NEW_DOOR = 99


@pytest.fixture
def uow() -> InMemoryUnitOfWorkFactory:
    return InMemoryUnitOfWorkFactory(clock=lambda: NOW, new_id=lambda: FIXED_ID)


@pytest.fixture
def service(uow) -> BuildingService:
    return BuildingService(uow, clock=lambda: NOW)


def _door_free_draft():
    return two_room_draft(
        neighbor_door_id=None, include_internal_door=False, extra_neighbor_without_door=True
    )


class TestCreateAndGet:
    def test_create_assigns_id_version_and_timestamp(self, service, uow):
        building = service.create_building(two_room_draft())
        assert (building.id, building.version, building.created_at) == (FIXED_ID, 1, NOW)
        assert uow.repository.stored[FIXED_ID].name == "Test Building"

    def test_create_rejects_an_invalid_tree_before_storing(self, service, uow):
        with pytest.raises(InvalidBuilding):
            service.create_building(two_room_draft(name="  "))
        assert uow.repository.stored == {}

    def test_get_returns_the_stored_building(self, service):
        created = service.create_building(two_room_draft())
        assert service.get_building(created.id).id == created.id

    def test_get_missing_building(self, service):
        with pytest.raises(NotFound, match="building not found"):
            service.get_building(uuid4())

    def test_reads_are_not_write_units(self, service, uow):
        service.create_building(two_room_draft())
        service.get_building(FIXED_ID)
        service.list_buildings(10, None)
        assert uow.repository.locked == []


class TestAddDoor:
    def test_adds_a_door_under_the_write_lock_and_saves_once(self, service, uow):
        created = service.create_building(_door_free_draft())
        result = service.add_door(created.id, 1, NEW_DOOR, (ROOM_A, ROOM_B))
        assert result.created is True
        assert result.version == 2
        assert result.door.connects_rooms == frozenset({ROOM_A, ROOM_B})
        assert uow.repository.locked == [created.id]
        assert uow.repository.saves == [created.id]
        stored = uow.repository.stored[created.id]
        assert stored.version == 2
        assert NEW_DOOR in stored.floors[0].doors

    def test_exact_retry_returns_the_door_without_saving(self, service, uow):
        created = service.create_building(_door_free_draft())
        service.add_door(created.id, 1, NEW_DOOR, (ROOM_A, ROOM_B))
        retry = service.add_door(created.id, 2, NEW_DOOR, (ROOM_B, ROOM_A))
        assert (retry.created, retry.version) == (False, 2)
        assert len(uow.repository.saves) == 1

    def test_stale_version_conflicts_and_saves_nothing(self, service, uow):
        created = service.create_building(_door_free_draft())
        service.add_door(created.id, 1, NEW_DOOR, (ROOM_A, ROOM_B))
        with pytest.raises(Conflict, match="stale version"):
            service.add_door(created.id, 1, NEW_DOOR + 1, (ROOM_A, ROOM_C))
        assert uow.repository.stored[created.id].version == 2

    def test_unknown_building_and_unknown_room(self, service):
        with pytest.raises(NotFound, match="building not found"):
            service.add_door(uuid4(), 1, NEW_DOOR, (ROOM_A, ROOM_B))
        created = service.create_building(_door_free_draft())
        with pytest.raises(NotFound, match="room 999 not found"):
            service.add_door(created.id, 1, NEW_DOOR, (ROOM_A, 999))

    def test_existing_door_between_the_pair_conflicts(self, service):
        created = service.create_building(two_room_draft())
        with pytest.raises(Conflict, match="already have a door"):
            service.add_door(created.id, 1, NEW_DOOR, (ROOM_A, ROOM_B))
        assert DOOR_INTERNAL != NEW_DOOR


class TestReplaceAndArchive:
    def test_replace_swaps_the_tree_and_bumps_version(self, service, uow):
        created = service.create_building(two_room_draft())
        replaced = service.replace_building(
            created.id, 1, two_room_draft(name="Renamed", floor_name="L9")
        )
        assert (replaced.name, replaced.version) == ("Renamed", 2)
        assert [floor.name for floor in uow.repository.stored[created.id].floors] == ["L9"]
        assert uow.repository.locked == [created.id]

    def test_replace_rejects_an_invalid_tree_without_locking(self, service, uow):
        created = service.create_building(two_room_draft())
        with pytest.raises(InvalidBuilding):
            service.replace_building(created.id, 1, two_room_draft(floor_name=" "))
        assert uow.repository.locked == []

    def test_replace_with_stale_version(self, service):
        created = service.create_building(two_room_draft())
        with pytest.raises(Conflict, match="stale version"):
            service.replace_building(created.id, 5, two_room_draft())

    def test_rename_changes_the_name_only(self, service, uow):
        created = service.create_building(two_room_draft())
        renamed = service.rename_building(created.id, 1, " Tower ")
        assert (renamed.name, renamed.version) == ("Tower", 2)
        stored = uow.repository.stored[created.id]
        assert [floor.name for floor in stored.floors] == [FLOOR_NAME]
        assert uow.repository.locked == [created.id]

    def test_rename_with_stale_version_or_missing_building(self, service):
        created = service.create_building(two_room_draft())
        with pytest.raises(Conflict, match="stale version"):
            service.rename_building(created.id, 9, "X")
        with pytest.raises(NotFound):
            service.rename_building(uuid4(), 1, "X")

    def test_archive_stamps_the_clock_time_and_hides_from_the_list(self, service):
        created = service.create_building(two_room_draft())
        archived = service.archive_building(created.id, 1)
        assert (archived.archived_at, archived.version) == (NOW, 2)
        assert service.list_buildings(10, None).items == []
        assert service.get_building(created.id).is_archived is True

    def test_archived_building_rejects_writes(self, service):
        created = service.create_building(two_room_draft())
        service.archive_building(created.id, 1)
        with pytest.raises(Conflict, match="archived"):
            service.replace_building(created.id, 2, two_room_draft())
        with pytest.raises(Conflict, match="archived"):
            service.archive_building(created.id, 2)

    def test_archive_missing_building(self, service):
        with pytest.raises(NotFound):
            service.archive_building(uuid4(), 1)
