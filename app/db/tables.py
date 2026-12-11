import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class BuildingRow(Base):
    __tablename__ = "buildings"
    __table_args__ = (
        Index(
            "ix_buildings_active_created",
            "created_at",
            "id",
            postgresql_where=text("archived_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FloorRow(Base):
    __tablename__ = "floors"
    __table_args__ = (Index("ix_floors_building_id", "building_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    building_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    floor_name: Mapped[str] = mapped_column(String, nullable=False)


class RoomRow(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        ForeignKeyConstraint(["floor_id"], ["floors.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
    )

    building_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)


class DoorRow(Base):
    __tablename__ = "doors"
    __table_args__ = (
        ForeignKeyConstraint(["floor_id"], ["floors.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["building_id", "external_room_id"],
            ["rooms.building_id", "rooms.id"],
        ),
        CheckConstraint(
            "(is_external AND external_room_id IS NOT NULL) "
            "OR (NOT is_external AND external_room_id IS NULL)",
            name="ck_doors_external_room",
        ),
    )

    building_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    is_external: Mapped[bool] = mapped_column(Boolean, nullable=False)
    external_room_id: Mapped[int | None] = mapped_column(Integer)


class AdjacencyRow(Base):
    __tablename__ = "adjacencies"
    __table_args__ = (
        ForeignKeyConstraint(
            ["building_id", "room_id"],
            ["rooms.building_id", "rooms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["building_id", "neighbor_id"],
            ["rooms.building_id", "rooms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["building_id", "door_id"],
            ["doors.building_id", "doors.id"],
        ),
    )

    building_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    room_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    neighbor_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    door_id: Mapped[int | None] = mapped_column(Integer)
