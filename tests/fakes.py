from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime
from types import TracebackType
from typing import Self
from uuid import UUID, uuid4

from app.domain.building import Building
from app.domain.models import BuildingSummary
from app.repositories.building_repository import Cursor, Page


class InMemoryBuildingRepository:
    """Stores deep copies, so an unsaved change on a loaded building is not visible."""

    def __init__(
        self,
        clock: Callable[[], datetime] | None = None,
        new_id: Callable[[], UUID] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._new_id = new_id or uuid4
        self.stored: dict[UUID, Building] = {}
        self.saves: list[UUID] = []
        self.locked: list[UUID] = []

    def list_active(self, limit: int, cursor: Cursor | None) -> Page[BuildingSummary]:
        active = sorted(
            (b for b in self.stored.values() if not b.is_archived),
            key=lambda b: (b.created_at, b.id),
        )
        items = [
            BuildingSummary(
                id=b.id,
                name=b.name,
                version=b.version,
                floor_count=len(b.floors),
                created_at=b.created_at,
            )
            for b in active[:limit]
        ]
        return Page(items=items, next_cursor=None)

    def get(self, building_id: UUID, *, for_update: bool = False) -> Building | None:
        building = self.stored.get(building_id)
        if building is None:
            return None
        if for_update:
            self.locked.append(building_id)
        return deepcopy(building)

    def add(self, building: Building) -> None:
        building.note_id(self._new_id())
        building.note_created_at(self._clock())
        self.stored[building.id] = deepcopy(building)

    def save(self, building: Building) -> None:
        building.pull_changes()
        self.stored[building.id] = deepcopy(building)
        self.saves.append(building.id)


class InMemoryUnitOfWork:
    """Commits on a clean exit; on error the repository's data is left as it was."""

    def __init__(self, repository: InMemoryBuildingRepository, *, read_only: bool = False):
        self.buildings = repository
        self.read_only = read_only

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None


class InMemoryUnitOfWorkFactory:
    def __init__(
        self,
        clock: Callable[[], datetime] | None = None,
        new_id: Callable[[], UUID] | None = None,
    ) -> None:
        self.repository = InMemoryBuildingRepository(clock=clock, new_id=new_id)

    def __call__(self, *, read_only: bool = False) -> InMemoryUnitOfWork:
        return InMemoryUnitOfWork(self.repository, read_only=read_only)
