from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.domain.building import Building
from app.domain.drafts import (
    AdjacentRoomDraft,
    BuildingDraft,
    DoorDraft,
    FloorDraft,
    RoomDraft,
)
from app.domain.floor import Floor
from app.domain.models import BuildingSummary, Door


def required_text(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


class AdjacentRoomIn(BaseModel):
    room_id: int = Field(gt=0)
    door_id: int | None = None

    @field_validator("door_id")
    @classmethod
    def door_id_positive(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("door id must be positive")
        return value


class RoomIn(BaseModel):
    id: int = Field(gt=0)
    name: str
    category: str
    adjacent_rooms: list[AdjacentRoomIn]

    @field_validator("name", "category")
    @classmethod
    def text_required(cls, value: str) -> str:
        return required_text(value)


class DoorIn(BaseModel):
    id: int = Field(gt=0)
    is_external: bool
    connects_rooms: list[int] = Field(min_length=1, max_length=2)


class FloorIn(BaseModel):
    floor_name: str
    level: int
    rooms: list[RoomIn]
    doors: list[DoorIn]

    @field_validator("floor_name")
    @classmethod
    def floor_name_required(cls, value: str) -> str:
        return required_text(value)


class BuildingCreate(BaseModel):
    name: str
    floors: list[FloorIn]

    @field_validator("name")
    @classmethod
    def name_required(cls, value: str) -> str:
        return required_text(value)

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
    version: int = Field(ge=1)


class VersionBody(BaseModel):
    version: int = Field(ge=1)


class BuildingPatch(VersionBody):
    name: str

    @field_validator("name")
    @classmethod
    def name_required(cls, value: str) -> str:
        return required_text(value)


class DoorCreate(BaseModel):
    id: int = Field(gt=0)
    room_ids: tuple[int, int]
    version: int = Field(ge=1)

    @field_validator("room_ids")
    @classmethod
    def distinct_positive_rooms(cls, value: tuple[int, int]) -> tuple[int, int]:
        if value[0] <= 0 or value[1] <= 0:
            raise ValueError("room ids must be positive")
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
