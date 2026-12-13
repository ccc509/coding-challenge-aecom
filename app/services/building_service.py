from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.domain.building import Building
from app.domain.drafts import BuildingDraft, floors_from_draft
from app.domain.errors import NotFound
from app.domain.models import BuildingSummary, Door
from app.repositories.building_repository import (
    Cursor,
    Page,
    UnitOfWork,
    UnitOfWorkFactory,
)


@dataclass(frozen=True)
class AddDoorResult:
    door: Door
    version: int
    created: bool


def _utcnow() -> datetime:
    return datetime.now(UTC)


class BuildingService:
    """Use cases. Each one is a single transaction: load, ask the aggregate, save."""

    def __init__(
        self,
        unit_of_work: UnitOfWorkFactory,
        *,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    def list_buildings(self, limit: int, cursor: Cursor | None) -> Page[BuildingSummary]:
        with self._unit_of_work(read_only=True) as uow:
            return uow.buildings.list_active(limit, cursor)

    def get_building(self, building_id: UUID) -> Building:
        with self._unit_of_work(read_only=True) as uow:
            building = uow.buildings.get(building_id)
        if building is None:
            raise NotFound("building not found")
        return building

    def create_building(self, draft: BuildingDraft) -> Building:
        building = Building.create(
            name=draft.name,
            floors=floors_from_draft(draft),
        )
        with self._unit_of_work() as uow:
            uow.buildings.add(building)
        return building

    def replace_building(
        self, building_id: UUID, version: int, draft: BuildingDraft
    ) -> Building:
        floors = floors_from_draft(draft)
        with self._unit_of_work() as uow:
            building = self._load_for_update(uow, building_id)
            building.replace(expected_version=version, name=draft.name, floors=floors)
            uow.buildings.save(building)
        return building

    def rename_building(self, building_id: UUID, version: int, name: str) -> Building:
        with self._unit_of_work() as uow:
            building = self._load_for_update(uow, building_id)
            building.rename(expected_version=version, name=name)
            uow.buildings.save(building)
        return building

    def archive_building(self, building_id: UUID, version: int) -> Building:
        with self._unit_of_work() as uow:
            building = self._load_for_update(uow, building_id)
            building.archive(expected_version=version, now=self._clock())
            uow.buildings.save(building)
        return building

    def add_door(
        self, building_id: UUID, version: int, door_id: int, room_ids: tuple[int, int]
    ) -> AddDoorResult:
        with self._unit_of_work() as uow:
            building = self._load_for_update(uow, building_id)
            outcome = building.add_door(
                expected_version=version, door_id=door_id, room_ids=room_ids
            )
            if outcome.created:
                uow.buildings.save(building)
        return AddDoorResult(door=outcome.door, version=building.version, created=outcome.created)

    @staticmethod
    def _load_for_update(uow: UnitOfWork, building_id: UUID) -> Building:
        building = uow.buildings.get(building_id, for_update=True)
        if building is None:
            raise NotFound("building not found")
        return building
