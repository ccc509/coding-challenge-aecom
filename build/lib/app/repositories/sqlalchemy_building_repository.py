from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, tuple_, update
from sqlalchemy.orm import Session

from app.db.mappers import insert_building, load_building, replace_children
from app.db.session import session_scope
from app.db.tables import AdjacencyRow, BuildingRow, DoorRow, FloorRow, RoomRow
from app.domain.errors import Conflict, NotFound
from app.domain.graph import building_from_draft, plan_add_door
from app.domain.models import (
    AddDoorPlan,
    Building,
    BuildingDraft,
    BuildingSummary,
    DirectedLink,
    Door,
)
from app.repositories.building_repository import AddDoorResult


class SqlAlchemyBuildingRepository:
    def list_active(
        self, limit: int, cursor: tuple[datetime, UUID] | None
    ) -> tuple[list[BuildingSummary], tuple[datetime, UUID] | None]:
        with session_scope() as session:
            statement = (
                select(
                    BuildingRow.id,
                    BuildingRow.name,
                    BuildingRow.version,
                    BuildingRow.created_at,
                    func.count(FloorRow.id).label("floor_count"),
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
            rows = session.execute(statement).all()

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
        return summaries, next_cursor

    def get(self, building_id: UUID) -> Building | None:
        with session_scope("REPEATABLE READ") as session:
            row = session.get(BuildingRow, building_id)
            if row is None:
                return None
            return load_building(session, row)

    def create(self, draft: BuildingDraft) -> Building:
        building = building_from_draft(
            draft,
            building_id=uuid4(),
            version=1,
            archived_at=None,
            created_at=datetime.now(timezone.utc),
        )
        with session_scope() as session:
            return insert_building(session, building)

    def replace(self, building_id: UUID, version: int, draft: BuildingDraft) -> Building:
        building = building_from_draft(
            draft,
            building_id=building_id,
            version=version + 1,
            archived_at=None,
            created_at=datetime.now(timezone.utc),
        )
        with session_scope() as session:
            row = _lock_building(session, building_id)
            _require_current(row, version)
            building.created_at = row.created_at
            building.archived_at = row.archived_at
            replace_children(session, building)
            updated = session.execute(
                update(BuildingRow)
                .where(BuildingRow.id == building_id, BuildingRow.version == version)
                .values(
                    name=building.name,
                    version=BuildingRow.version + 1,
                    updated_at=func.now(),
                )
                .returning(BuildingRow.version)
            ).scalar_one_or_none()
            if updated is None:
                raise Conflict("stale version")
            building.version = updated
            return building

    def archive(self, building_id: UUID, version: int) -> Building:
        with session_scope() as session:
            row = _lock_building(session, building_id)
            _require_current(row, version)
            updated = session.execute(
                update(BuildingRow)
                .where(
                    BuildingRow.id == building_id,
                    BuildingRow.version == version,
                    BuildingRow.archived_at.is_(None),
                )
                .values(
                    archived_at=func.now(),
                    version=BuildingRow.version + 1,
                    updated_at=func.now(),
                )
                .returning(BuildingRow.version, BuildingRow.archived_at)
            ).one_or_none()
            if updated is None:
                raise Conflict("building is archived")
            row.version = updated.version
            row.archived_at = updated.archived_at
            return load_building(session, row)

    def add_door(
        self, building_id: UUID, version: int, door_id: int, room_ids: tuple[int, int]
    ) -> AddDoorResult:
        room_a, room_b = room_ids
        with session_scope() as session:
            row = _lock_building(session, building_id)
            existing = _existing_door(session, building_id, door_id)
            if existing is not None and _is_same_door(session, building_id, door_id, room_a, room_b):
                return AddDoorResult(door=existing, version=row.version, created=False)

            _require_current(row, version)
            if existing is not None:
                raise Conflict(f"door {door_id} already exists")

            rooms = session.scalars(
                select(RoomRow).where(
                    RoomRow.building_id == building_id,
                    RoomRow.id.in_((room_a, room_b)),
                )
            ).all()
            links = session.scalars(
                select(AdjacencyRow).where(
                    AdjacencyRow.building_id == building_id,
                    or_(
                        and_(AdjacencyRow.room_id == room_a, AdjacencyRow.neighbor_id == room_b),
                        and_(AdjacencyRow.room_id == room_b, AdjacencyRow.neighbor_id == room_a),
                    ),
                )
            ).all()
            plan = plan_add_door(
                door_id=door_id,
                room_a=room_a,
                room_b=room_b,
                rooms_found={room.id for room in rooms},
                same_floor=len({room.floor_id for room in rooms}) == 1,
                link_a_to_b=_directed_link(links, room_a, room_b),
                link_b_to_a=_directed_link(links, room_b, room_a),
            )
            floor_id = rooms[0].floor_id
            _apply_door(session, building_id, floor_id, plan)
            new_version = _bump_version(session, building_id, version)
            return AddDoorResult(
                door=Door(
                    id=plan.door_id,
                    is_external=False,
                    connects_rooms=frozenset({plan.room_a, plan.room_b}),
                ),
                version=new_version,
                created=True,
            )


def _lock_building(session: Session, building_id: UUID) -> BuildingRow:
    row = session.scalar(
        select(BuildingRow).where(BuildingRow.id == building_id).with_for_update()
    )
    if row is None:
        raise NotFound("building not found")
    return row


def _require_current(row: BuildingRow, version: int) -> None:
    if row.version != version:
        raise Conflict("stale version")
    if row.archived_at is not None:
        raise Conflict("building is archived")


def _existing_door(session: Session, building_id: UUID, door_id: int) -> Door | None:
    row = session.get(DoorRow, (building_id, door_id))
    if row is None:
        return None
    if row.is_external:
        connects = frozenset({row.external_room_id}) if row.external_room_id is not None else frozenset()
    else:
        members = session.scalars(
            select(AdjacencyRow.room_id).where(
                AdjacencyRow.building_id == building_id,
                AdjacencyRow.door_id == door_id,
            )
        ).all()
        connects = frozenset(members)
    return Door(id=row.id, is_external=row.is_external, connects_rooms=connects)


def _is_same_door(
    session: Session, building_id: UUID, door_id: int, room_a: int, room_b: int
) -> bool:
    pairs = set(
        session.execute(
            select(AdjacencyRow.room_id, AdjacencyRow.neighbor_id).where(
                AdjacencyRow.building_id == building_id,
                AdjacencyRow.door_id == door_id,
            )
        ).all()
    )
    return pairs == {(room_a, room_b), (room_b, room_a)}


def _directed_link(links: list[AdjacencyRow], room_id: int, neighbor_id: int) -> DirectedLink:
    for link in links:
        if link.room_id == room_id and link.neighbor_id == neighbor_id:
            return DirectedLink(present=True, door_id=link.door_id)
    return DirectedLink(present=False, door_id=None)


def _apply_door(session: Session, building_id: UUID, floor_id: UUID, plan: AddDoorPlan) -> None:
    session.add(
        DoorRow(
            building_id=building_id,
            id=plan.door_id,
            floor_id=floor_id,
            is_external=False,
            external_room_id=None,
        )
    )
    session.flush()
    if plan.create_links:
        session.add(
            AdjacencyRow(
                building_id=building_id,
                room_id=plan.room_a,
                neighbor_id=plan.room_b,
                door_id=plan.door_id,
            )
        )
        session.add(
            AdjacencyRow(
                building_id=building_id,
                room_id=plan.room_b,
                neighbor_id=plan.room_a,
                door_id=plan.door_id,
            )
        )
        return

    for source, target in ((plan.room_a, plan.room_b), (plan.room_b, plan.room_a)):
        session.execute(
            update(AdjacencyRow)
            .where(
                AdjacencyRow.building_id == building_id,
                AdjacencyRow.room_id == source,
                AdjacencyRow.neighbor_id == target,
                AdjacencyRow.door_id.is_(None),
            )
            .values(door_id=plan.door_id)
        )


def _bump_version(session: Session, building_id: UUID, version: int) -> int:
    updated = session.execute(
        update(BuildingRow)
        .where(BuildingRow.id == building_id, BuildingRow.version == version)
        .values(version=BuildingRow.version + 1, updated_at=func.now())
        .returning(BuildingRow.version)
    ).scalar_one_or_none()
    if updated is None:
        raise Conflict("stale version")
    return updated
