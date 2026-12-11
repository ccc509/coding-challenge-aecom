from datetime import datetime
from uuid import UUID

from app.domain.errors import NotFound
from app.domain.models import Building, BuildingDraft, BuildingSummary
from app.repositories.building_repository import AddDoorResult, BuildingRepository


class BuildingService:
    def __init__(self, repository: BuildingRepository) -> None:
        self._repository = repository

    def list_buildings(
        self, limit: int, cursor: tuple[datetime, UUID] | None
    ) -> tuple[list[BuildingSummary], tuple[datetime, UUID] | None]:
        return self._repository.list_active(limit, cursor)

    def get_building(self, building_id: UUID) -> Building:
        building = self._repository.get(building_id)
        if building is None:
            raise NotFound("building not found")
        return building

    def create_building(self, draft: BuildingDraft) -> Building:
        return self._repository.create(draft)

    def replace_building(self, building_id: UUID, version: int, draft: BuildingDraft) -> Building:
        return self._repository.replace(building_id, version, draft)

    def archive_building(self, building_id: UUID, version: int) -> Building:
        return self._repository.archive(building_id, version)

    def add_door(
        self, building_id: UUID, version: int, door_id: int, room_ids: tuple[int, int]
    ) -> AddDoorResult:
        return self._repository.add_door(building_id, version, door_id, room_ids)
