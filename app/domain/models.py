"""Value objects of the building domain.

Every value object validates itself on construction, so an invalid `Room` or `Door`
cannot exist. Relationships between them (neighbors, doors between rooms) are owned by
`Floor`, and the whole tree is owned by the `Building` aggregate.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain.errors import InvalidBuilding


@dataclass(frozen=True)
class Room:
    id: int
    name: str
    category: str

    def __post_init__(self) -> None:
        if self.id <= 0:
            raise InvalidBuilding("room id must be positive")
        name = self.name.strip()
        category = self.category.strip()
        if not name or not category:
            raise InvalidBuilding("room name and category are required")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "category", category)


@dataclass(frozen=True)
class Door:
    """A door joins two rooms (internal) or leads out of one room (external)."""

    id: int
    connects_rooms: frozenset[int]

    def __post_init__(self) -> None:
        if self.id <= 0:
            raise InvalidBuilding("door id must be positive")
        if any(room_id <= 0 for room_id in self.connects_rooms):
            raise InvalidBuilding("door room id must be positive")
        if len(self.connects_rooms) not in (1, 2):
            raise InvalidBuilding(f"door {self.id} must connect one or two rooms")

    @property
    def is_external(self) -> bool:
        return len(self.connects_rooms) == 1


@dataclass(frozen=True)
class Neighbor:
    """One side of a neighbor pair as seen from a room."""

    room_id: int
    door_id: int | None


@dataclass(frozen=True)
class Adjacency:
    """A neighbor pair in canonical form: `room_id < neighbour_id`."""

    room_id: int
    neighbour_id: int
    door_id: int | None


@dataclass(frozen=True)
class BuildingSummary:
    id: UUID
    name: str
    version: int
    floor_count: int
    created_at: datetime
