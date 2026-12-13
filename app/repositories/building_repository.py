from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from app.domain.building import Building
from app.domain.models import BuildingSummary

Cursor = tuple[datetime, UUID]


@dataclass(frozen=True)
class Page[T]:
    items: list[T]
    next_cursor: Cursor | None


class BuildingRepository(Protocol):
    """Stores `Building` aggregates. It decides nothing: rules live on the aggregate."""

    def list_active(self, limit: int, cursor: Cursor | None) -> Page[BuildingSummary]: ...

    def get(self, building_id: UUID, *, for_update: bool = False) -> Building | None:
        """Load a building. `for_update` takes the write lock held until the unit ends."""
        ...

    def add(self, building: Building) -> None: ...

    def save(self, building: Building) -> None:
        """Persist the changes the aggregate recorded since it was loaded."""
        ...


class UnitOfWork(Protocol):
    """One transaction. It commits when the block exits cleanly and rolls back otherwise."""

    buildings: BuildingRepository

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self, *, read_only: bool = False) -> UnitOfWork: ...
