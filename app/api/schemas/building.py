from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.domain.building import Building
from app.domain.drafts import (
    AdjacentRoomDraft,
    BuildingDraft,
    DoorDraft,
    FloorDraft,
    RoomDraft,
)
from app.domain.floor import Floor
from app.domain.limits import (
    MAX_CATEGORY_LENGTH,
    MAX_DOORS_PER_FLOOR,
    MAX_FLOORS,
    MAX_ID,
    MAX_LEVEL,
    MAX_NAME_LENGTH,
    MAX_NEIGHBORS_PER_ROOM,
    MAX_ROOMS_PER_FLOOR,
    MAX_VERSION,
    MIN_LEVEL,
)
from app.domain.models import BuildingSummary, Door

# Bounds mirror `app.domain.limits`, so an oversized value is a 422 here and never a
# database error later. Text is trimmed before its length is checked.
EntityId = Annotated[int, Field(gt=0, le=MAX_ID)]
Level = Annotated[int, Field(ge=MIN_LEVEL, le=MAX_LEVEL)]
Version = Annotated[int, Field(ge=1, le=MAX_VERSION)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH)
]
Category = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_CATEGORY_LENGTH)
]


class AdjacentRoomIn(BaseModel):
    room_id: EntityId
    door_id: EntityId | None = None


class RoomIn(BaseModel):
    id: EntityId
    name: Name
    category: Category
    adjacent_rooms: list[AdjacentRoomIn] = Field(max_length=MAX_NEIGHBORS_PER_ROOM)


class DoorIn(BaseModel):
    id: EntityId
    is_external: bool
    connects_rooms: list[EntityId] = Field(min_length=1, max_length=2)


class FloorIn(BaseModel):
    floor_name: Name
    level: Level
    rooms: list[RoomIn] = Field(max_length=MAX_ROOMS_PER_FLOOR)
    doors: list[DoorIn] = Field(max_length=MAX_DOORS_PER_FLOOR)


class BuildingCreate(BaseModel):
    name: Name
    floors: list[FloorIn] = Field(max_length=MAX_FLOORS)

    def to_draft(self) -> BuildingDraft:
        return BuildingDraft(
            name=self.name,
            floors=tuple(
                FloorDraft(
                    floor_name=floor.floor_name,
                    level=floor.level,
                    rooms=tuple(
                        RoomDraft(
                            id=room.id,
                            name=room.name,
                            category=room.category,
                            adjacent_rooms=tuple(
                                AdjacentRoomDraft(room_id=link.room_id, door_id=link.door_id)
                                for link in room.adjacent_rooms
                            ),
                        )
                        for room in floor.rooms
                    ),
                    doors=tuple(
                        DoorDraft(
                            id=door.id,
                            is_external=door.is_external,
                            connects_rooms=tuple(door.connects_rooms),
                        )
                        for door in floor.doors
                    ),
                )
                for floor in self.floors
            ),
        )


class BuildingReplace(BuildingCreate):
    version: Version


class VersionBody(BaseModel):
    version: Version


class BuildingPatch(VersionBody):
    name: Name


class DoorCreate(BaseModel):
    id: EntityId
    room_ids: tuple[EntityId, EntityId]
    version: Version

    @field_validator("room_ids")
    @classmethod
    def distinct_rooms(cls, value: tuple[int, int]) -> tuple[int, int]:
        if value[0] == value[1]:
            raise ValueError("room ids must be different")
        return value


class AdjacentRoomOut(BaseModel):
    room_id: int
    door_id: int | None


class RoomOut(BaseModel):
    id: int
    name: str
    category: str
    adjacent_rooms: list[AdjacentRoomOut]


class DoorOut(BaseModel):
    id: int
    is_external: bool
    connects_rooms: list[int]


class DoorWriteOut(DoorOut):
    version: int


class FloorOut(BaseModel):
    floor_name: str
    level: int
    rooms: list[RoomOut]
    doors: list[DoorOut]


class BuildingOut(BaseModel):
    id: UUID
    name: str
    version: int
    archived_at: datetime | None
    created_at: datetime
    floors: list[FloorOut]


class BuildingSummaryOut(BaseModel):
    id: UUID
    name: str
    version: int
    floor_count: int
    created_at: datetime


class BuildingListOut(BaseModel):
    buildings: list[BuildingSummaryOut]
    next_cursor: str | None


def building_out(building: Building) -> BuildingOut:
    return BuildingOut(
        id=building.id,
        name=building.name,
        version=building.version,
        archived_at=building.archived_at,
        created_at=building.created_at,
        floors=[_floor_out(floor) for floor in building.floors],
    )


def _floor_out(floor: Floor) -> FloorOut:
    return FloorOut(
        floor_name=floor.name,
        level=floor.level,
        rooms=[
            RoomOut(
                id=room.id,
                name=room.name,
                category=room.category,
                adjacent_rooms=[
                    AdjacentRoomOut(room_id=neighbor.room_id, door_id=neighbor.door_id)
                    for neighbor in floor.neighbors_of(room.id)
                ],
            )
            for room in sorted(floor.rooms.values(), key=lambda room: room.id)
        ],
        doors=[
            DoorOut(
                id=door.id,
                is_external=door.is_external,
                connects_rooms=sorted(door.connects_rooms),
            )
            for door in sorted(floor.doors.values(), key=lambda door: door.id)
        ],
    )


def summary_out(summary: BuildingSummary) -> BuildingSummaryOut:
    return BuildingSummaryOut(
        id=summary.id,
        name=summary.name,
        version=summary.version,
        floor_count=summary.floor_count,
        created_at=summary.created_at,
    )


def door_out(door: Door, version: int) -> DoorWriteOut:
    return DoorWriteOut(
        id=door.id,
        is_external=door.is_external,
        connects_rooms=sorted(door.connects_rooms),
        version=version,
    )
