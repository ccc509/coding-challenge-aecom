from uuid import UUID

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.orm import Session

from app.db.mappers import (
    apply_replacement,
    insert_building,
    insert_door,
    load_building,
)
from app.db.tables import AdjacencyRow, BuildingRow, FloorRow
from app.domain.building import Archived, Building, DoorAdded, Renamed, Replaced
from app.domain.models import Adjacency, BuildingSummary
from app.repositories.building_repository import Cursor, Page


class SqlAlchemyBuildingRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_active(self, limit: int, cursor: Cursor | None) -> Page[BuildingSummary]:
        statement = (
            select(
                BuildingRow.id,
                BuildingRow.name,
                BuildingRow.version,
                BuildingRow.created_at,
                func.count(FloorRow.floor_name).label("floor_count"),
            )
            .outerjoin(FloorRow, FloorRow.building_id == BuildingRow.id)
            .where(BuildingRow.archived_at.is_(None))
            .group_by(BuildingRow.id)
            .order_by(BuildingRow.created_at, BuildingRow.id)
            .limit(limit + 1)
        )
        if cursor is not None:
            created_at, building_id = cursor
            statement = statement.where(
                tuple_(BuildingRow.created_at, BuildingRow.id) > tuple_(created_at, building_id)
            )
        rows = self._session.execute(statement).all()

        page = rows[:limit]
        summaries = [
            BuildingSummary(
                id=row.id,
                name=row.name,
                version=row.version,
                floor_count=row.floor_count,
                created_at=row.created_at,
            )
            for row in page
        ]
        next_cursor = None
        if len(rows) > limit and page:
            last = page[-1]
            next_cursor = (last.created_at, last.id)
        return Page(items=summaries, next_cursor=next_cursor)

    def get(self, building_id: UUID, *, for_update: bool = False) -> Building | None:
        statement = select(BuildingRow).where(BuildingRow.id == building_id)
        if for_update:
            statement = statement.with_for_update()
        row = self._session.scalar(statement)
        if row is None:
            return None
        return load_building(self._session, row)

    def add(self, building: Building) -> None:
        insert_building(self._session, building)

    def save(self, building: Building) -> None:
        for change in building.pull_changes():
            match change:
                case Replaced(previous=previous):
                    apply_replacement(self._session, building.id, previous, building.floors)
                case DoorAdded(floor_name=floor_name, door=door, adjacency=adjacency):
                    insert_door(self._session, building.id, floor_name, door)
                    self._upsert_adjacency(building.id, adjacency)
                case Renamed() | Archived():
                    pass  # written with the row update below
        self._session.execute(
            update(BuildingRow)
            .where(BuildingRow.id == building.id)
            .values(
                name=building.name,
                version=building.version,
                archived_at=building.archived_at,
                updated_at=func.now(),
            )
        )

    def _upsert_adjacency(self, building_id: UUID, adjacency: Adjacency) -> None:
        key = (building_id, adjacency.room_id, adjacency.neighbour_id)
        existing = self._session.get(AdjacencyRow, key)
        if existing is None:
            self._session.add(
                AdjacencyRow(
                    building_id=building_id,
                    room_id=adjacency.room_id,
                    neighbour_id=adjacency.neighbour_id,
                    door_id=adjacency.door_id,
                )
            )
        else:
            existing.door_id = adjacency.door_id
