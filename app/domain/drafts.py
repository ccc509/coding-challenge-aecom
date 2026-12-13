"""The wire format of a building, and its translation into domain objects.

A draft describes a floor the way clients send it: every room lists its neighbors and the
door id on each link, so a neighbor pair appears twice. `floors_from_draft` checks that
both copies agree, then builds the canonical `Floor`, which stores each pair once.
"""

from dataclasses import dataclass

from app.domain.errors import InvalidBuilding
from app.domain.floor import Floor
from app.domain.models import Door, Room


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


def floors_from_draft(draft: BuildingDraft) -> list[Floor]:
    return [floor_from_draft(floor) for floor in draft.floors]


def floor_from_draft(draft: FloorDraft) -> Floor:
    rooms = [Room(id=room.id, name=room.name, category=room.category) for room in draft.rooms]
    doors: dict[int, Door] = {}
    for door_draft in draft.doors:
        door = _door_from_draft(door_draft)
        if door.id in doors:
            raise InvalidBuilding(f"door {door.id} is duplicated")
        doors[door.id] = door
    pairs = _neighbor_pairs(draft.rooms)
    _check_doors_against_pairs(doors, pairs)
    return Floor(
        name=draft.floor_name,
        level=draft.level,
        rooms=rooms,
        neighbors=[_ordered(pair) for pair in pairs],
        doors=doors.values(),
    )


def _ordered(pair: frozenset[int]) -> tuple[int, int]:
    low, high = sorted(pair)
    return low, high


def _door_from_draft(draft: DoorDraft) -> Door:
    rooms = frozenset(draft.connects_rooms)
    if len(rooms) != len(draft.connects_rooms):
        raise InvalidBuilding(f"door {draft.id} repeats a room")
    if draft.is_external and len(rooms) != 1:
        raise InvalidBuilding(f"external door {draft.id} must connect one room")
    if not draft.is_external and len(rooms) != 2:
        raise InvalidBuilding(f"internal door {draft.id} must connect two rooms")
    return Door(id=draft.id, connects_rooms=rooms)


def _neighbor_pairs(rooms: tuple[RoomDraft, ...]) -> dict[frozenset[int], int | None]:
    """Merge the two copies of each neighbor link, requiring that they agree."""
    room_ids = {room.id for room in rooms}
    claims: dict[tuple[int, int], int | None] = {}
    for room in rooms:
        listed: set[int] = set()
        for link in room.adjacent_rooms:
            if link.room_id <= 0:
                raise InvalidBuilding("neighbor room id must be positive")
            if link.door_id is not None and link.door_id <= 0:
                raise InvalidBuilding("door id must be positive")
            if link.room_id in listed:
                raise InvalidBuilding(
                    f"room {room.id} lists neighbor {link.room_id} more than once"
                )
            listed.add(link.room_id)
            if link.room_id == room.id:
                raise InvalidBuilding(f"room {room.id} cannot be adjacent to itself")
            if link.room_id not in room_ids:
                raise InvalidBuilding(
                    f"room {room.id} is adjacent to room {link.room_id}, "
                    "which is not on this floor"
                )
            claims[(room.id, link.room_id)] = link.door_id

    pairs: dict[frozenset[int], int | None] = {}
    for (room_id, other_id), door_id in claims.items():
        if claims.get((other_id, room_id), _MISSING) != door_id:
            raise InvalidBuilding(
                f"rooms {room_id} and {other_id} do not agree on their door"
            )
        pairs[frozenset((room_id, other_id))] = door_id
    return pairs


def _check_doors_against_pairs(
    doors: dict[int, Door], pairs: dict[frozenset[int], int | None]
) -> None:
    for pair, door_id in pairs.items():
        if door_id is None:
            continue
        low, high = sorted(pair)
        door = doors.get(door_id)
        if door is None:
            raise InvalidBuilding(f"door {door_id} is not on this floor")
        if door.is_external or door.connects_rooms != pair:
            raise InvalidBuilding(f"door {door_id} does not connect rooms {low} and {high}")
    for door in doors.values():
        if not door.is_external and pairs.get(door.connects_rooms) != door.id:
            raise InvalidBuilding(
                f"internal door {door.id} must be the door between its two rooms"
            )


_MISSING = object()
