from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

from app.db.mappers import insert_building
from app.db.tables import BuildingRow
from app.domain.building import Building

DB_ID = UUID("00000000-0000-0000-0000-0000000000aa")
DB_TIME = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)


class _Session:
    def __init__(self) -> None:
        self.row: BuildingRow | None = None

    def add(self, row: BuildingRow) -> None:
        state = inspect(row).dict
        assert "id" not in state
        assert "created_at" not in state
        self.row = row

    def flush(self) -> None:
        return None

    def refresh(self, row: BuildingRow, attribute_names: list[str]) -> None:
        assert attribute_names == ["id", "created_at"]
        row.id = DB_ID
        row.created_at = DB_TIME


def test_created_at_column_defaults_to_now():
    column = BuildingRow.__table__.c.created_at
    assert column.nullable is False
    assert column.server_default is not None
    compiled = column.server_default.arg.compile(dialect=postgresql.dialect())
    assert str(compiled) == "now()"


def test_id_column_defaults_to_gen_random_uuid():
    column = BuildingRow.__table__.c.id
    assert column.primary_key is True
    assert column.server_default is not None
    compiled = column.server_default.arg.compile(dialect=postgresql.dialect())
    assert str(compiled) == "gen_random_uuid()"


def test_insert_leaves_id_and_created_at_to_the_database():
    building = Building.create(id=uuid4(), name="HQ", floors=[])
    building.note_created_at(datetime(2020, 1, 1, tzinfo=timezone.utc))

    insert_building(_Session(), building)  # type: ignore[arg-type]

    assert building.id == DB_ID
    assert building.created_at == DB_TIME
