from collections import defaultdict
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.tables import AdjacencyRow, BuildingRow, DoorRow, FloorRow, RoomRow
from app.domain.building import Building
from app.domain.floor import Floor
from app.domain.models import Door, Room


def insert_building(session: Session, building: Building) -> None:
    row = BuildingRow(
        name=building.name,
        version=building.version,
        archived_at=building.archived_at,
    )
    session.add(row)
    session.flush()
    session.refresh(row, attribute_names=["id", "created_at"])
    building.note_id(row.id)
    building.note_created_at(row.created_at)
    insert_children(session, building)


def replace_children(session: Session, building: Building) -> None:
    session.execute(delete(AdjacencyRow).where(AdjacencyRow.building_id == building.id))
    session.execute(delete(DoorRow).where(DoorRow.building_id == building.id))
    session.execute(delete(RoomRow).where(RoomRow.building_id == building.id))
    session.execute(delete(FloorRow).where(FloorRow.building_id == building.id))
    insert_children(session, building)


def insert_children(session: Session, building: Building) -> None:
    for floor in building.floors:
        session.add(
            FloorRow(
                building_id=building.id,
                level=floor.level,
                floor_name=floor.name,
            )
        )
        for room in floor.rooms.values():
            session.add(
                RoomRow(
                    building_id=building.id,
                    id=room.id,
                    floor_name=floor.name,
                    name=room.name,
                    category=room.category,
                )
            )
        session.flush()
        for door in floor.doors.values():
            insert_door(session, building.id, floor.name, door)
        session.flush()
        for adjacency in floor.adjacencies():
            session.add(
                AdjacencyRow(
                    building_id=building.id,
                    room_id=adjacency.room_id,
                    neighbour_id=adjacency.neighbour_id,
                    door_id=adjacency.door_id,
                )
            )


def insert_door(session: Session, building_id: UUID, floor_name: str, door: Door) -> None:
    external_room_id = next(iter(door.connects_rooms)) if door.is_external else None
    session.add(
        DoorRow(
            building_id=building_id,
            id=door.id,
            floor_name=floor_name,
            external_room_id=external_room_id,
        )
    )
    session.flush()


def load_building(session: Session, row: BuildingRow) -> Building:
    floors = session.scalars(select(FloorRow).where(FloorRow.building_id == row.id)).all()
    rooms = session.scalars(select(RoomRow).where(RoomRow.building_id == row.id)).all()
    doors = session.scalars(select(DoorRow).where(DoorRow.building_id == row.id)).all()
    links = session.scalars(select(AdjacencyRow).where(AdjacencyRow.building_id == row.id)).all()

    rooms_by_floor: dict[str, list[Room]] = defaultdict(list)
    room_floor: dict[int, str] = {}
    for room_row in rooms:
        rooms_by_floor[room_row.floor_name].append(
            Room(id=room_row.id, name=room_row.name, category=room_row.category)
        )
        room_floor[room_row.id] = room_row.floor_name

    neighbors_by_floor: dict[str, list[tuple[int, int]]] = defaultdict(list)
    door_members: dict[int, set[int]] = defaultdict(set)
    for link in links:
        neighbors_by_floor[room_floor[link.room_id]].append((link.room_id, link.neighbour_id))
        if link.door_id is not None:
            door_members[link.door_id].update((link.room_id, link.neighbour_id))

    doors_by_floor: dict[str, list[Door]] = defaultdict(list)
    for door_row in doors:
        if door_row.external_room_id is not None:
            connects = frozenset({door_row.external_room_id})
        else:
            connects = frozenset(door_members.get(door_row.id, ()))
        doors_by_floor[door_row.floor_name].append(Door(id=door_row.id, connects_rooms=connects))

    return Building(
        id=row.id,
        name=row.name,
        version=row.version,
        created_at=row.created_at,
        archived_at=row.archived_at,
        floors=[
            Floor(
                name=floor_row.floor_name,
                level=floor_row.level,
                rooms=rooms_by_floor[floor_row.floor_name],
                neighbors=neighbors_by_floor[floor_row.floor_name],
                doors=doors_by_floor[floor_row.floor_name],
            )
            for floor_row in floors
        ],
    )
