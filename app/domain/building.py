from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.domain.errors import Conflict, InvalidBuilding, NotFound
from app.domain.floor import Floor
from app.domain.limits import MAX_NAME_LENGTH
from app.domain.models import Adjacency, Door


@dataclass(frozen=True)
class Replaced:
    """The name and the whole floor tree were replaced. `previous` is the tree before."""

    previous: tuple[Floor, ...]


@dataclass(frozen=True)
class Renamed:
    pass


@dataclass(frozen=True)
class Archived:
    pass


@dataclass(frozen=True)
class DoorAdded:
    floor_name: str
    door: Door
    adjacency: Adjacency


BuildingChange = Replaced | Renamed | Archived | DoorAdded


@dataclass(frozen=True)
class AddDoorOutcome:
    door: Door
    created: bool


class Building:
    """Aggregate root: a building, its floors, and the rules that keep them consistent.

    Every state change goes through a method that checks the caller's `expected_version`,
    applies the rule, bumps `version`, and records a `BuildingChange`. A repository saves
    the recorded changes, so it never has to decide what is allowed.
    """

    def __init__(
        self,
        *,
        id: UUID | None = None,
        name: str,
        floors: Iterable[Floor],
        version: int,
        created_at: datetime | None = None,
        archived_at: datetime | None = None,
    ) -> None:
        self._id = id
        self._name = _clean_name(name)
        self._floors, self._room_floor, self._door_floor = _index(floors)
        self._version = version
        self._created_at = created_at
        self._archived_at = archived_at
        self._changes: list[BuildingChange] = []

    @classmethod
    def create(
        cls, *, name: str, floors: Iterable[Floor], id: UUID | None = None
    ) -> "Building":
        return cls(id=id, name=name, floors=floors, version=1)

    @property
    def id(self) -> UUID:
        if self._id is None:
            raise RuntimeError("id is assigned when the building is stored")
        return self._id

    def note_id(self, building_id: UUID) -> None:
        """Record the id assigned when the building was stored."""
        self._id = building_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> int:
        return self._version

    @property
    def created_at(self) -> datetime:
        if self._created_at is None:
            raise RuntimeError("created_at is assigned when the building is stored")
        return self._created_at

    def note_created_at(self, created_at: datetime) -> None:
        """Record the timestamp assigned when the building was stored."""
        self._created_at = created_at

    @property
    def archived_at(self) -> datetime | None:
        return self._archived_at

    @property
    def is_archived(self) -> bool:
        return self._archived_at is not None

    @property
    def floors(self) -> tuple[Floor, ...]:
        return self._floors

    def replace(self, *, expected_version: int, name: str, floors: Iterable[Floor]) -> None:
        """Swap in a new name and floor tree. A failed check leaves the building as it was."""
        self._require_writable(expected_version)
        cleaned = _clean_name(name)
        indexed = _index(floors)
        previous = self._floors
        self._name = cleaned
        self._floors, self._room_floor, self._door_floor = indexed
        self._commit(Replaced(previous=previous))

    def rename(self, *, expected_version: int, name: str) -> None:
        self._require_writable(expected_version)
        self._name = _clean_name(name)
        self._commit(Renamed())

    def archive(self, *, expected_version: int, now: datetime) -> None:
        self._require_writable(expected_version)
        self._archived_at = now
        self._commit(Archived())

    def add_door(
        self, *, expected_version: int, door_id: int, room_ids: tuple[int, int]
    ) -> AddDoorOutcome:
        """Add an internal door between two rooms on the same floor.

        Repeating a door that already exists with the same rooms is a no-op, so a client
        that lost the first response can retry with any version.
        """
        room_a, room_b = room_ids
        if room_a == room_b:
            raise InvalidBuilding("a door needs two different rooms")
        pair = frozenset(room_ids)

        existing_floor = self._door_floor.get(door_id)
        if existing_floor is not None:
            existing = existing_floor.doors[door_id]
            if existing.connects_rooms == pair:
                return AddDoorOutcome(door=existing, created=False)

        self._require_writable(expected_version)
        if existing_floor is not None:
            raise Conflict(f"door {door_id} already exists")

        missing = pair - self._room_floor.keys()
        if missing:
            raise NotFound(f"room {min(missing)} not found")
        floor = self._room_floor[room_a]
        if self._room_floor[room_b] is not floor:
            raise InvalidBuilding("rooms must be on the same floor")

        door = Door(id=door_id, connects_rooms=pair)
        adjacency = floor.add_internal_door(door)
        self._door_floor[door_id] = floor
        self._commit(DoorAdded(floor_name=floor.name, door=door, adjacency=adjacency))
        return AddDoorOutcome(door=door, created=True)

    def pull_changes(self) -> list[BuildingChange]:
        """Hand the recorded changes to the repository and forget them."""
        changes, self._changes = self._changes, []
        return changes

    def _require_writable(self, expected_version: int) -> None:
        if self._version != expected_version:
            raise Conflict("stale version")
        if self.is_archived:
            raise Conflict("building is archived")

    def _commit(self, change: BuildingChange) -> None:
        self._version += 1
        self._changes.append(change)


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise InvalidBuilding("name is required")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidBuilding(f"name must be at most {MAX_NAME_LENGTH} characters")
    return cleaned


def _index(
    floors: Iterable[Floor],
) -> tuple[tuple[Floor, ...], dict[int, Floor], dict[int, Floor]]:
    """Check the rules that span floors and build the lookups used by `add_door`."""
    ordered = tuple(sorted(floors, key=lambda floor: (floor.level, floor.name)))
    floor_names: set[str] = set()
    room_floor: dict[int, Floor] = {}
    door_floor: dict[int, Floor] = {}
    for floor in ordered:
        if floor.name in floor_names:
            raise InvalidBuilding(f"floor {floor.name} is duplicated")
        floor_names.add(floor.name)
        for room_id in floor.rooms:
            if room_id in room_floor:
                raise InvalidBuilding(f"room {room_id} is duplicated")
            room_floor[room_id] = floor
        for door_id in floor.doors:
            if door_id in door_floor:
                raise InvalidBuilding(f"door {door_id} is duplicated")
            door_floor[door_id] = floor
    return ordered, room_floor, door_floor
