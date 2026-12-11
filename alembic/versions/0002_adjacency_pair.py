"""store one adjacency row per pair

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DELETE FROM adjacencies AS a
        USING adjacencies AS b
        WHERE a.building_id = b.building_id
          AND a.room_id = b.neighbor_id
          AND a.neighbor_id = b.room_id
          AND a.room_id > a.neighbor_id
        """
    )
    op.execute("DELETE FROM adjacencies WHERE room_id = neighbor_id")
    op.execute(
        """
        UPDATE adjacencies
        SET room_id = neighbor_id,
            neighbor_id = room_id
        WHERE room_id > neighbor_id
        """
    )
    op.alter_column("adjacencies", "neighbor_id", new_column_name="neighbour_id")
    op.execute(
        "ALTER TABLE adjacencies RENAME CONSTRAINT "
        "adjacencies_building_id_neighbor_id_fkey TO "
        "adjacencies_building_id_neighbour_id_fkey"
    )
    op.create_check_constraint(
        "ck_adjacencies_room_order",
        "adjacencies",
        "room_id < neighbour_id",
    )


def downgrade() -> None:
    op.drop_constraint("ck_adjacencies_room_order", "adjacencies", type_="check")
    op.execute(
        "ALTER TABLE adjacencies RENAME CONSTRAINT "
        "adjacencies_building_id_neighbour_id_fkey TO "
        "adjacencies_building_id_neighbor_id_fkey"
    )
    op.alter_column("adjacencies", "neighbour_id", new_column_name="neighbor_id")
