from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.domain.building import Building
from app.domain.drafts import (
    AdjacentRoomDraft,
    BuildingDraft,
    DoorDraft,
    FloorDraft,
    RoomDraft,
    floors_from_draft,
)

ROOM_A = 1
ROOM_B = 2
ROOM_C = 3
DOOR_INTERNAL = 10
DOOR_EXTERNAL = 20
FLOOR_NAME = "L1"


def two_room_draft(
    *,
    name: str = "Test Building",
    floor_name: str = FLOOR_NAME,
    level: int = 0,
    room_a: int = ROOM_A,
    room_b: int = ROOM_B,
    door_id: int = DOOR_INTERNAL,
    neighbor_door_id: int | None = DOOR_INTERNAL,
    include_internal_door: bool = True,
    include_external: bool = False,
    external_door_id: int = DOOR_EXTERNAL,
    extra_neighbor_without_door: bool = False,
    rooms: tuple[RoomDraft, ...] | None = None,
    doors: tuple[DoorDraft, ...] | None = None,
    floors: tuple[FloorDraft, ...] | None = None,
) -> BuildingDraft:
    """A valid two-room floor with one mutual internal door by default."""
    if floors is not None:
        return BuildingDraft(name=name, floors=floors)

    if rooms is None:
        adjacent_a = [AdjacentRoomDraft(room_id=room_b, door_id=neighbor_door_id)]
        adjacent_b = [AdjacentRoomDraft(room_id=room_a, door_id=neighbor_door_id)]
        room_list = [
            RoomDraft(
                id=room_a,
                name="Room A",
                category="OFFICE",
                adjacent_rooms=tuple(adjacent_a),
            ),
            RoomDraft(
                id=room_b,
                name="Room B",
                category="HALLWAY",
                adjacent_rooms=tuple(adjacent_b),
            ),
        ]
        if extra_neighbor_without_door:
            room_list.append(
                RoomDraft(
                    id=ROOM_C,
                    name="Room C",
                    category="KITCHEN",
                    adjacent_rooms=(AdjacentRoomDraft(room_id=room_a, door_id=None),),
                )
            )
            room_list[0] = RoomDraft(
                id=room_a,
                name="Room A",
                category="OFFICE",
                adjacent_rooms=(
                    AdjacentRoomDraft(room_id=room_b, door_id=neighbor_door_id),
                    AdjacentRoomDraft(room_id=ROOM_C, door_id=None),
                ),
            )
        rooms = tuple(room_list)

    if doors is None:
        door_list: list[DoorDraft] = []
        if include_internal_door:
            door_list.append(
                DoorDraft(
                    id=door_id,
                    is_external=False,
                    connects_rooms=(room_a, room_b),
                )
            )
        if include_external:
            door_list.append(
                DoorDraft(
                    id=external_door_id,
                    is_external=True,
                    connects_rooms=(room_a,),
                )
            )
        doors = tuple(door_list)

    return BuildingDraft(
        name=name,
        floors=(
            FloorDraft(
                floor_name=floor_name,
                level=level,
                rooms=rooms,
                doors=doors,
            ),
        ),
    )


def building_from(
    draft: BuildingDraft | None = None,
    *,
    building_id: UUID | None = None,
    version: int = 1,
) -> Building:
    draft = draft or two_room_draft()
    return Building(
        id=building_id or uuid4(),
        name=draft.name,
        floors=floors_from_draft(draft),
        version=version,
        created_at=datetime.now(timezone.utc),
    )
