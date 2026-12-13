"""The fixture shape of a building, as in `building_data(1).json`.

Rooms and doors are objects keyed by id, a room lists its neighbors as plain room ids, and
the door on a neighbor pair is found by looking for the internal door between those rooms.
The seed reads the file through these models, so the file and a client request take the
same path into the domain.
"""

from collections import defaultdict

from pydantic import BaseModel, Field, field_validator, model_validator

from app.api.schemas.building import required_text
from app.domain.drafts import (
    AdjacentRoomDraft,
    BuildingDraft,
    DoorDraft,
    FloorDraft,
    RoomDraft,
)


class FixtureRoomIn(BaseModel):
    id: int = Field(gt=0)
    name: str
    category: str
    adjacent_rooms: list[int]
    doors: list[int] | None = None

    @field_validator("name", "category")
    @classmethod
    def text_required(cls, value: str) -> str:
        return required_text(value)


class FixtureDoorIn(BaseModel):
    id: int = Field(gt=0)
    is_external: bool
    connects_rooms: list[int] = Field(min_length=1, max_length=2)


class FixtureFloorIn(BaseModel):
    floor_name: str
    level: int
    rooms: dict[int, FixtureRoomIn]
    doors: dict[int, FixtureDoorIn]

    @field_validator("floor_name")
    @classmethod
    def floor_name_required(cls, value: str) -> str:
        return required_text(value)

    @model_validator(mode="after")
    def check_keys_and_door_lists(self) -> "FixtureFloorIn":
        for key, room in self.rooms.items():
            if key != room.id:
                raise ValueError(f"room key {key} does not match its id {room.id}")
        for key, door in self.doors.items():
            if key != door.id:
                raise ValueError(f"door key {key} does not match its id {door.id}")

        doors_of_room: dict[int, set[int]] = defaultdict(set)
        door_of_pair: dict[frozenset[int], int] = {}
        for door in self.doors.values():
            for room_id in door.connects_rooms:
                doors_of_room[room_id].add(door.id)
            pair = frozenset(door.connects_rooms)
            if not door.is_external and len(pair) == 2:
                if pair in door_of_pair:
                    low, high = sorted(pair)
                    raise ValueError(f"rooms {low} and {high} have more than one door")
                door_of_pair[pair] = door.id

        for room in self.rooms.values():
            if room.doors is not None and set(room.doors) != doors_of_room[room.id]:
                raise ValueError(
                    f"room {room.id} lists doors {sorted(set(room.doors))}, but the floor's "
                    f"doors connect it to {sorted(doors_of_room[room.id])}"
                )
        return self

    def to_draft(self) -> FloorDraft:
        door_of_pair = {
            frozenset(door.connects_rooms): door.id
            for door in self.doors.values()
            if not door.is_external
        }
        return FloorDraft(
            floor_name=self.floor_name,
            level=self.level,
            rooms=tuple(
                RoomDraft(
                    id=room.id,
                    name=room.name,
                    category=room.category,
                    adjacent_rooms=tuple(
                        AdjacentRoomDraft(
                            room_id=neighbor_id,
                            door_id=door_of_pair.get(frozenset((room.id, neighbor_id))),
                        )
                        for neighbor_id in room.adjacent_rooms
                    ),
                )
                for room in self.rooms.values()
            ),
            doors=tuple(
                DoorDraft(
                    id=door.id,
                    is_external=door.is_external,
                    connects_rooms=tuple(door.connects_rooms),
                )
                for door in self.doors.values()
            ),
        )


class FixtureBuildingIn(BaseModel):
    name: str
    floors: list[FixtureFloorIn]

    @field_validator("name")
    @classmethod
    def name_required(cls, value: str) -> str:
        return required_text(value)

    def to_draft(self) -> BuildingDraft:
        return BuildingDraft(
            name=self.name, floors=tuple(floor.to_draft() for floor in self.floors)
        )


class FixtureBuildingReplace(FixtureBuildingIn):
    version: int = Field(ge=1)
