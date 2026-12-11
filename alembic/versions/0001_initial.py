"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "buildings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_buildings_active_created",
        "buildings",
        ["created_at", "id"],
        unique=False,
        postgresql_where=sa.text("archived_at IS NULL"),
    )
    op.create_table(
        "floors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("floor_name", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_floors_building_id", "floors", ["building_id"], unique=False)
    op.create_table(
        "rooms",
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("floor_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["floor_id"], ["floors.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("building_id", "id"),
    )
    op.create_table(
        "doors",
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("floor_id", sa.Uuid(), nullable=False),
        sa.Column("is_external", sa.Boolean(), nullable=False),
        sa.Column("external_room_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "(is_external AND external_room_id IS NOT NULL) "
            "OR (NOT is_external AND external_room_id IS NULL)",
            name="ck_doors_external_room",
        ),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["floor_id"], ["floors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["building_id", "external_room_id"],
            ["rooms.building_id", "rooms.id"],
        ),
        sa.PrimaryKeyConstraint("building_id", "id"),
    )
    op.create_table(
        "adjacencies",
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("neighbor_id", sa.Integer(), nullable=False),
        sa.Column("door_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["building_id", "door_id"],
            ["doors.building_id", "doors.id"],
        ),
        sa.ForeignKeyConstraint(
            ["building_id", "neighbor_id"],
            ["rooms.building_id", "rooms.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["building_id", "room_id"],
            ["rooms.building_id", "rooms.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("building_id", "room_id", "neighbor_id"),
    )


def downgrade() -> None:
    op.drop_table("adjacencies")
    op.drop_table("doors")
    op.drop_table("rooms")
    op.drop_index("ix_floors_building_id", table_name="floors")
    op.drop_table("floors")
    op.drop_index("ix_buildings_active_created", table_name="buildings")
    op.drop_table("buildings")
