"""drop doors.is_external

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_doors_external_room", "doors", type_="check")
    op.drop_column("doors", "is_external")


def downgrade() -> None:
    op.add_column("doors", sa.Column("is_external", sa.Boolean(), nullable=True))
    op.execute("UPDATE doors SET is_external = external_room_id IS NOT NULL")
    op.alter_column("doors", "is_external", nullable=False)
    op.create_check_constraint(
        "ck_doors_external_room",
        "doors",
        "(is_external AND external_room_id IS NOT NULL) "
        "OR (NOT is_external AND external_room_id IS NULL)",
    )
