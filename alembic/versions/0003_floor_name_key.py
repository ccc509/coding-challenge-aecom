"""key floors by building and floor name

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("rooms", sa.Column("floor_name", sa.String(), nullable=True))
    op.add_column("doors", sa.Column("floor_name", sa.String(), nullable=True))
    op.execute(
        """
        UPDATE rooms
        SET floor_name = floors.floor_name
        FROM floors
        WHERE rooms.floor_id = floors.id
        """
    )
    op.execute(
        """
        UPDATE doors
        SET floor_name = floors.floor_name
        FROM floors
        WHERE doors.floor_id = floors.id
        """
    )
    op.alter_column("rooms", "floor_name", nullable=False)
    op.alter_column("doors", "floor_name", nullable=False)
    op.drop_constraint("rooms_floor_id_fkey", "rooms", type_="foreignkey")
    op.drop_constraint("doors_floor_id_fkey", "doors", type_="foreignkey")
    op.drop_column("rooms", "floor_id")
    op.drop_column("doors", "floor_id")
    op.drop_index("ix_floors_building_id", table_name="floors")
    op.drop_constraint("floors_pkey", "floors", type_="primary")
    op.drop_column("floors", "id")
    op.create_primary_key("floors_pkey", "floors", ["building_id", "floor_name"])
    op.create_foreign_key(
        "rooms_building_id_floor_name_fkey",
        "rooms",
        "floors",
        ["building_id", "floor_name"],
        ["building_id", "floor_name"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "doors_building_id_floor_name_fkey",
        "doors",
        "floors",
        ["building_id", "floor_name"],
        ["building_id", "floor_name"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("doors_building_id_floor_name_fkey", "doors", type_="foreignkey")
    op.drop_constraint("rooms_building_id_floor_name_fkey", "rooms", type_="foreignkey")
    op.add_column("floors", sa.Column("id", sa.Uuid(), nullable=True))
    op.execute("UPDATE floors SET id = gen_random_uuid()")
    op.alter_column("floors", "id", nullable=False)
    op.drop_constraint("floors_pkey", "floors", type_="primary")
    op.create_primary_key("floors_pkey", "floors", ["id"])
    op.create_index("ix_floors_building_id", "floors", ["building_id"], unique=False)
    op.add_column("rooms", sa.Column("floor_id", sa.Uuid(), nullable=True))
    op.add_column("doors", sa.Column("floor_id", sa.Uuid(), nullable=True))
    op.execute(
        """
        UPDATE rooms
        SET floor_id = floors.id
        FROM floors
        WHERE rooms.building_id = floors.building_id
          AND rooms.floor_name = floors.floor_name
        """
    )
    op.execute(
        """
        UPDATE doors
        SET floor_id = floors.id
        FROM floors
        WHERE doors.building_id = floors.building_id
          AND doors.floor_name = floors.floor_name
        """
    )
    op.alter_column("rooms", "floor_id", nullable=False)
    op.alter_column("doors", "floor_id", nullable=False)
    op.drop_column("rooms", "floor_name")
    op.drop_column("doors", "floor_name")
    op.create_foreign_key(
        "rooms_floor_id_fkey",
        "rooms",
        "floors",
        ["floor_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "doors_floor_id_fkey",
        "doors",
        "floors",
        ["floor_id"],
        ["id"],
        ondelete="CASCADE",
    )
