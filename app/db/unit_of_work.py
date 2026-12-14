from types import TracebackType
from typing import Self

from app.db.session import session_scope
from app.db.sqlalchemy_building_repository import SqlAlchemyBuildingRepository
from app.repositories.building_repository import BuildingRepository


class SqlAlchemyUnitOfWork:
    """One database transaction with a repository bound to its session.

    A read-only unit is a read-only transaction at repeatable read, so a full-tree read
    sees one snapshot. A write unit stays at read committed and takes row locks through
    the repository.
    """

    buildings: BuildingRepository

    def __init__(self, *, read_only: bool = False) -> None:
        self._scope = session_scope(read_only=read_only)

    def __enter__(self) -> Self:
        session = self._scope.__enter__()
        self.buildings = SqlAlchemyBuildingRepository(session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        return self._scope.__exit__(exc_type, exc, traceback)
