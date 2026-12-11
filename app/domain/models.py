from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass
class Room:
    id: int
    name: str
    category: str
    adjacent_rooms: dict[int, int | None] = field(default_factory=dict)


@dataclass(frozen=True)
class Door:
    id: int
    is_external: bool
    connects_rooms: frozenset[int]


@dataclass
class Floor:
    floor_name: str
    level: int
    rooms: dict[int, Room] = field(default_factory=dict)
    doors: dict[int, Door] = field(default_factory=dict)


@dataclass
class Building:
    id: UUID
    name: str
    version: int
    archived_at: datetime | None
    created_at: datetime
    floors: list[Floor] = field(default_factory=list)


@dataclass(frozen=True)
class AdjacentRoomDraft:
    room_id: int
    door_id: int | None


@dataclass(frozen=True)
class RoomDraft:
    id: int
    name: str
    category: str
    adjacent_rooms: tuple[AdjacentRoomDraft, ...]


@dataclass(frozen=True)
class DoorDraft:
    id: int
    is_external: bool
    connects_rooms: tuple[int, ...]


@dataclass(frozen=True)
class FloorDraft:
    floor_name: str
    level: int
    rooms: tuple[RoomDraft, ...]
    doors: tuple[DoorDraft, ...]


@dataclass(frozen=True)
class BuildingDraft:
    name: str
    floors: tuple[FloorDraft, ...]


@dataclass(frozen=True)
class DirectedLink:
    """One direction of a neighbor pair, as stored."""

    present: bool
    door_id: int | None


@dataclass(frozen=True)
class AddDoorPlan:
    door_id: int
    room_a: int
    room_b: int
    create_links: bool


@dataclass(frozen=True)
class BuildingSummary:
    id: UUID
    name: str
    version: int
    floor_count: int
    created_at: datetime
