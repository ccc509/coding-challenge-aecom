from datetime import datetime
from uuid import UUID

from app.domain.errors import Conflict, InvalidBuilding, NotFound
from app.domain.models import (
    AddDoorPlan,
    Building,
    BuildingDraft,
    DirectedLink,
    Door,
    Floor,
    Room,
)


def building_from_draft(
    draft: BuildingDraft,
    *,
    building_id: UUID,
    version: int,
    archived_at: datetime | None,
    created_at: datetime,
) -> Building:
    name = draft.name.strip()
    if not name:
        raise InvalidBuilding("name is required")

    seen_rooms: set[int] = set()
    seen_doors: set[int] = set()
    seen_floors: set[str] = set()
    floors: list[Floor] = []

    for floor_draft in draft.floors:
        floor_name = floor_draft.floor_name.strip()
        if not floor_name:
            raise InvalidBuilding("floor name is required")
        if floor_name in seen_floors:
            raise InvalidBuilding(f"floor {floor_name} is duplicated")
        seen_floors.add(floor_name)

        rooms: dict[int, Room] = {}
        for room_draft in floor_draft.rooms:
            if room_draft.id <= 0:
                raise InvalidBuilding("room id must be positive")
            if room_draft.id in seen_rooms:
                raise InvalidBuilding(f"room {room_draft.id} is duplicated")
            room_name = room_draft.name.strip()
            category = room_draft.category.strip()
            if not room_name or not category:
                raise InvalidBuilding("room name and category are required")

            adjacent: dict[int, int | None] = {}
            for link in room_draft.adjacent_rooms:
                if link.room_id <= 0:
                    raise InvalidBuilding("neighbor room id must be positive")
                if link.door_id is not None and link.door_id <= 0:
                    raise InvalidBuilding("door id must be positive")
                if link.room_id in adjacent:
                    raise InvalidBuilding(
                        f"room {room_draft.id} lists neighbor {link.room_id} more than once"
                    )
                adjacent[link.room_id] = link.door_id

            rooms[room_draft.id] = Room(
                id=room_draft.id,
                name=room_name,
                category=category,
                adjacent_rooms=adjacent,
            )
            seen_rooms.add(room_draft.id)

        doors: dict[int, Door] = {}
        for door_draft in floor_draft.doors:
            if door_draft.id <= 0:
                raise InvalidBuilding("door id must be positive")
            if door_draft.id in seen_doors:
                raise InvalidBuilding(f"door {door_draft.id} is duplicated")
            if len(door_draft.connects_rooms) != len(set(door_draft.connects_rooms)):
                raise InvalidBuilding(f"door {door_draft.id} repeats a room")
            if any(room_id <= 0 for room_id in door_draft.connects_rooms):
                raise InvalidBuilding("door room id must be positive")
            doors[door_draft.id] = Door(
                id=door_draft.id,
                is_external=door_draft.is_external,
                connects_rooms=frozenset(door_draft.connects_rooms),
            )
            seen_doors.add(door_draft.id)

        floors.append(
            Floor(
                floor_name=floor_name,
                level=floor_draft.level,
                rooms=rooms,
                doors=doors,
            )
        )

    building = Building(
        id=building_id,
        name=name,
        version=version,
        archived_at=archived_at,
        created_at=created_at,
        floors=floors,
    )
    validate(building)
    return building


def validate(building: Building) -> None:
    for floor in building.floors:
        _validate_floor(floor)


def _validate_floor(floor: Floor) -> None:
    rooms = floor.rooms
    doors = floor.doors
    used_door_ids: set[int] = set()
    referenced: dict[int, frozenset[int]] = {}

    for room_id, room in rooms.items():
        for neighbor_id, door_id in room.adjacent_rooms.items():
            if neighbor_id == room_id:
                raise InvalidBuilding(f"room {room_id} cannot be adjacent to itself")
            if neighbor_id not in rooms:
                raise InvalidBuilding(
                    f"room {room_id} is adjacent to room {neighbor_id}, which is not on this floor"
                )
            other = rooms[neighbor_id].adjacent_rooms
            if room_id not in other or other[room_id] != door_id:
                raise InvalidBuilding(
                    f"rooms {room_id} and {neighbor_id} do not agree on their door"
                )
            if door_id is None:
                continue
            used_door_ids.add(door_id)
            if room_id < neighbor_id:
                pair = frozenset({room_id, neighbor_id})
                door = doors.get(door_id)
                if door is None:
                    raise InvalidBuilding(f"door {door_id} is not on this floor")
                if door.is_external or door.connects_rooms != pair:
                    raise InvalidBuilding(
                        f"door {door_id} does not connect rooms {room_id} and {neighbor_id}"
                    )
                referenced[door_id] = pair

    for door in doors.values():
        if door.is_external:
            if len(door.connects_rooms) != 1:
                raise InvalidBuilding(f"external door {door.id} must connect one room")
            room_id = next(iter(door.connects_rooms))
            if room_id not in rooms:
                raise InvalidBuilding(
                    f"external door {door.id} connects room {room_id}, which is not on this floor"
                )
            if door.id in used_door_ids:
                raise InvalidBuilding(f"external door {door.id} cannot be a neighbor door")
            continue

        if len(door.connects_rooms) != 2:
            raise InvalidBuilding(f"internal door {door.id} must connect two rooms")
        if referenced.get(door.id) != door.connects_rooms:
            raise InvalidBuilding(
                f"internal door {door.id} must be the door between its two rooms"
            )


def plan_add_door(
    *,
    door_id: int,
    room_a: int,
    room_b: int,
    rooms_found: set[int],
    same_floor: bool,
    link_a_to_b: DirectedLink,
    link_b_to_a: DirectedLink,
) -> AddDoorPlan:
    if room_a == room_b:
        raise InvalidBuilding("a door needs two different rooms")
    missing = {room_a, room_b} - rooms_found
    if missing:
        missing_id = min(missing)
        raise NotFound(f"room {missing_id} not found")
    if not same_floor:
        raise InvalidBuilding("rooms must be on the same floor")

    pair = (link_a_to_b, link_b_to_a)
    if all(link.present and link.door_id is None for link in pair):
        return AddDoorPlan(door_id=door_id, room_a=room_a, room_b=room_b, create_links=False)
    if all(not link.present for link in pair):
        return AddDoorPlan(door_id=door_id, room_a=room_a, room_b=room_b, create_links=True)
    if all(link.present and link.door_id is not None for link in pair):
        raise Conflict("these rooms already have a door")
    raise InvalidBuilding("the neighbor link between these rooms is inconsistent")
