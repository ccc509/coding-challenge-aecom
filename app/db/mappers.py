from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.tables import AdjacencyRow, BuildingRow, DoorRow, FloorRow, RoomRow
from app.domain.models import Building, Door, Floor, Room


def insert_building(session: Session, building: Building) -> Building:
    row = BuildingRow(
        id=building.id,
        name=building.name,
        version=building.version,
        archived_at=building.archived_at,
    )
    session.add(row)
    session.flush()
    insert_children(session, building)
    session.refresh(row)
    building.created_at = row.created_at
    building.version = row.version
    building.archived_at = row.archived_at
    return building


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
                floor_name=floor.floor_name,
            )
        )
        for room in floor.rooms.values():
            session.add(
                RoomRow(
                    building_id=building.id,
                    id=room.id,
                    floor_name=floor.floor_name,
                    name=room.name,
                    category=room.category,
                )
            )
        session.flush()
        for door in floor.doors.values():
            external_room_id = next(iter(door.connects_rooms)) if door.is_external else None
            session.add(
                DoorRow(
                    building_id=building.id,
                    id=door.id,
                    floor_name=floor.floor_name,
                    external_room_id=external_room_id,
                )
            )
        session.flush()
        seen_pairs: set[tuple[int, int]] = set()
        for room in floor.rooms.values():
            for other_id, door_id in room.adjacent_rooms.items():
                low, high = sorted((room.id, other_id))
                if (low, high) in seen_pairs:
                    continue
                seen_pairs.add((low, high))
                session.add(
                    AdjacencyRow(
                        building_id=building.id,
                        room_id=low,
                        neighbour_id=high,
                        door_id=door_id,
                    )
                )


def load_building(session: Session, row: BuildingRow) -> Building:
    floors = session.scalars(select(FloorRow).where(FloorRow.building_id == row.id)).all()
    rooms = session.scalars(select(RoomRow).where(RoomRow.building_id == row.id)).all()
    doors = session.scalars(select(DoorRow).where(DoorRow.building_id == row.id)).all()
    links = session.scalars(select(AdjacencyRow).where(AdjacencyRow.building_id == row.id)).all()

    rooms_by_floor: dict[str, dict[int, Room]] = defaultdict(dict)
    room_floor: dict[int, str] = {}
    for room_row in rooms:
        rooms_by_floor[room_row.floor_name][room_row.id] = Room(
            id=room_row.id,
            name=room_row.name,
            category=room_row.category,
        )
        room_floor[room_row.id] = room_row.floor_name

    for link in links:
        floor_name = room_floor[link.room_id]
        rooms_by_floor[floor_name][link.room_id].adjacent_rooms[link.neighbour_id] = link.door_id
        rooms_by_floor[floor_name][link.neighbour_id].adjacent_rooms[link.room_id] = link.door_id

    door_members: dict[int, set[int]] = defaultdict(set)
    for link in links:
        if link.door_id is not None:
            door_members[link.door_id].add(link.room_id)
            door_members[link.door_id].add(link.neighbour_id)

    doors_by_floor: dict[str, dict[int, Door]] = defaultdict(dict)
    for door_row in doors:
        is_external = door_row.external_room_id is not None
        if is_external:
            connects = frozenset({door_row.external_room_id})
        else:
            connects = frozenset(door_members.get(door_row.id, set()))
        doors_by_floor[door_row.floor_name][door_row.id] = Door(
            id=door_row.id,
            is_external=is_external,
            connects_rooms=connects,
        )

    domain_floors = [
        Floor(
            floor_name=floor_row.floor_name,
            level=floor_row.level,
            rooms=rooms_by_floor.get(floor_row.floor_name, {}),
            doors=doors_by_floor.get(floor_row.floor_name, {}),
        )
        for floor_row in floors
    ]
    domain_floors.sort(key=lambda floor: (floor.level, floor.floor_name))
    return Building(
        id=row.id,
        name=row.name,
        version=row.version,
        archived_at=row.archived_at,
        created_at=row.created_at,
        floors=domain_floors,
    )
