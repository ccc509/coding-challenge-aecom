from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.domain.models import Building, BuildingDraft, BuildingSummary, Door


class AddDoorResult:
    def __init__(self, door: Door, version: int, created: bool) -> None:
        self.door = door
        self.version = version
        self.created = created


class BuildingRepository(Protocol):
    def list_active(
        self, limit: int, cursor: tuple[datetime, UUID] | None
    ) -> tuple[list[BuildingSummary], tuple[datetime, UUID] | None]: ...

    def get(self, building_id: UUID) -> Building | None: ...

    def create(self, draft: BuildingDraft) -> Building: ...

    def replace(self, building_id: UUID, version: int, draft: BuildingDraft) -> Building: ...

    def archive(self, building_id: UUID, version: int) -> Building: ...

    def add_door(
        self, building_id: UUID, version: int, door_id: int, room_ids: tuple[int, int]
    ) -> AddDoorResult: ...
