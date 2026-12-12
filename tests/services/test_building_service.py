from datetime import datetime
from uuid import uuid4

import pytest

from app.domain.errors import NotFound
from app.domain.models import BuildingDraft, Door
from app.repositories.building_repository import AddDoorResult
from app.services.building_service import BuildingService
from tests.factories import DOOR_INTERNAL, ROOM_A, ROOM_B, building_from


class FakeRepository:
    def __init__(self, building=None) -> None:
        self.building = building
        self.add_door_calls: list[tuple] = []

    def list_active(self, limit: int, cursor: tuple[datetime, object] | None):
        return [], None

    def get(self, building_id):
        if self.building is None or self.building.id != building_id:
            return None
        return self.building

    def create(self, draft: BuildingDraft):
        raise NotImplementedError

    def replace(self, building_id, version: int, draft: BuildingDraft):
        raise NotImplementedError

    def archive(self, building_id, version: int):
        raise NotImplementedError

    def add_door(self, building_id, version: int, door_id: int, room_ids: tuple[int, int]):
        self.add_door_calls.append((building_id, version, door_id, room_ids))
        door = Door(id=door_id, is_external=False, connects_rooms=frozenset(room_ids))
        return AddDoorResult(door=door, version=version + 1, created=True)


def test_get_building_raises_when_missing():
    service = BuildingService(FakeRepository())
    with pytest.raises(NotFound, match="building not found"):
        service.get_building(uuid4())


def test_get_building_returns_building():
    building = building_from()
    service = BuildingService(FakeRepository(building))
    assert service.get_building(building.id) is building


def test_add_door_forwards_arguments():
    building = building_from()
    repo = FakeRepository(building)
    service = BuildingService(repo)
    building_id = building.id
    result = service.add_door(building_id, 3, DOOR_INTERNAL, (ROOM_A, ROOM_B))
    assert repo.add_door_calls == [(building_id, 3, DOOR_INTERNAL, (ROOM_A, ROOM_B))]
    assert result.created is True
    assert result.version == 4
