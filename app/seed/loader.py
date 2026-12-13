import json
from pathlib import Path

from app.domain.drafts import (
    AdjacentRoomDraft,
    BuildingDraft,
    DoorDraft,
    FloorDraft,
    RoomDraft,
)


def load_draft(path: Path) -> BuildingDraft:
    payload = json.loads(path.read_text())
    floors: list[FloorDraft] = []
    for floor in payload["floors"]:
        doors = tuple(
            DoorDraft(
                id=int(door["id"]),
                is_external=bool(door["is_external"]),
                connects_rooms=tuple(int(room_id) for room_id in door["connects_rooms"]),
            )
            for door in floor["doors"].values()
        )
        internal = {
            frozenset(door.connects_rooms): door.id for door in doors if not door.is_external
        }
        rooms = []
        for room in floor["rooms"].values():
            room_id = int(room["id"])
            links = tuple(
                AdjacentRoomDraft(
                    room_id=int(neighbor_id),
                    door_id=internal.get(frozenset({room_id, int(neighbor_id)})),
                )
                for neighbor_id in room["adjacent_rooms"]
            )
            rooms.append(
                RoomDraft(
                    id=room_id,
                    name=str(room["name"]),
                    category=str(room["category"]),
                    adjacent_rooms=links,
                )
            )
        floors.append(
            FloorDraft(
                floor_name=str(floor["floor_name"]),
                level=int(floor["level"]),
                rooms=tuple(rooms),
                doors=doors,
            )
        )
    return BuildingDraft(name=str(payload["name"]), floors=tuple(floors))
