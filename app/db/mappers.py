from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, insert, select, tuple_, update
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


@dataclass(frozen=True)
class _Rows:
    """The rows a set of floors maps to, keyed by primary key (without the building id)."""

    floors: dict[str, int]
    rooms: dict[int, tuple[str, str, str]]
    doors: dict[int, tuple[str, int | None]]
    adjacencies: dict[tuple[int, int], int | None]


def _rows_of(floors: Iterable[Floor]) -> _Rows:
    rows = _Rows(floors={}, rooms={}, doors={}, adjacencies={})
    for floor in floors:
        rows.floors[floor.name] = floor.level
        for room in floor.rooms.values():
            rows.rooms[room.id] = (floor.name, room.name, room.category)
        for door in floor.doors.values():
            external = next(iter(door.connects_rooms)) if door.is_external else None
            rows.doors[door.id] = (floor.name, external)
        for adjacency in floor.adjacencies():
            rows.adjacencies[(adjacency.room_id, adjacency.neighbour_id)] = adjacency.door_id
    return rows


def apply_replacement(
    session: Session,
    building_id: UUID,
    before: Iterable[Floor],
    after: Iterable[Floor],
) -> None:
    """Make the stored tree equal `after`, writing only the rows that differ from `before`.

    Order keeps every foreign key satisfied: parents are inserted or updated before the rows
    that point at them, and rows that are no longer pointed at are deleted last.
    """
    old, new = _rows_of(before), _rows_of(after)
    key = {"building_id": building_id}

    _insert(
        session,
        FloorRow,
        [
            key | {"floor_name": name, "level": level}
            for name, level in new.floors.items()
            if name not in old.floors
        ],
    )
    _update(
        session,
        FloorRow,
        [
            key | {"floor_name": name, "level": level}
            for name, level in new.floors.items()
            if name in old.floors and old.floors[name] != level
        ],
    )

    def room_row(room_id: int) -> dict:
        floor_name, name, category = new.rooms[room_id]
        return key | {"id": room_id, "floor_name": floor_name, "name": name, "category": category}

    _insert(session, RoomRow, [room_row(i) for i in new.rooms if i not in old.rooms])
    _update(
        session,
        RoomRow,
        [room_row(i) for i in new.rooms if i in old.rooms and old.rooms[i] != new.rooms[i]],
    )

    def door_row(door_id: int) -> dict:
        floor_name, external_room_id = new.doors[door_id]
        return key | {"id": door_id, "floor_name": floor_name, "external_room_id": external_room_id}

    _insert(session, DoorRow, [door_row(i) for i in new.doors if i not in old.doors])
    _update(
        session,
        DoorRow,
        [door_row(i) for i in new.doors if i in old.doors and old.doors[i] != new.doors[i]],
    )

    removed_pairs = [pair for pair in old.adjacencies if pair not in new.adjacencies]
    if removed_pairs:
        session.execute(
            delete(AdjacencyRow).where(
                AdjacencyRow.building_id == building_id,
                tuple_(AdjacencyRow.room_id, AdjacencyRow.neighbour_id).in_(removed_pairs),
            )
        )

    def adjacency_row(pair: tuple[int, int]) -> dict:
        return key | {"room_id": pair[0], "neighbour_id": pair[1], "door_id": new.adjacencies[pair]}

    _insert(
        session,
        AdjacencyRow,
        [adjacency_row(p) for p in new.adjacencies if p not in old.adjacencies],
    )
    _update(
        session,
        AdjacencyRow,
        [
            adjacency_row(p)
            for p in new.adjacencies
            if p in old.adjacencies and old.adjacencies[p] != new.adjacencies[p]
        ],
    )

    _delete(session, DoorRow, DoorRow.id, building_id, [i for i in old.doors if i not in new.doors])
    _delete(session, RoomRow, RoomRow.id, building_id, [i for i in old.rooms if i not in new.rooms])
    _delete(
        session,
        FloorRow,
        FloorRow.floor_name,
        building_id,
        [n for n in old.floors if n not in new.floors],
    )


def _insert(session: Session, table: type, rows: list[dict]) -> None:
    if rows:
        session.execute(insert(table), rows)


def _update(session: Session, table: type, rows: list[dict]) -> None:
    if rows:
        session.execute(update(table), rows)


def _delete(
    session: Session,
    table: type[FloorRow] | type[RoomRow] | type[DoorRow],
    column,
    building_id: UUID,
    keys: list,
) -> None:
    if keys:
        session.execute(delete(table).where(table.building_id == building_id, column.in_(keys)))
