import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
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

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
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

    building_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("buildings.id", ondelete="CASCADE"),
        primary_key=True,
    )
    floor_name: Mapped[str] = mapped_column(String, primary_key=True)
    level: Mapped[int] = mapped_column(Integer, nullable=False)


class RoomRow(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        ForeignKeyConstraint(
            ["building_id", "floor_name"],
            ["floors.building_id", "floors.floor_name"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
    )

    building_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_name: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)


class DoorRow(Base):
    __tablename__ = "doors"
    __table_args__ = (
        ForeignKeyConstraint(
            ["building_id", "floor_name"],
            ["floors.building_id", "floors.floor_name"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["building_id", "external_room_id"],
            ["rooms.building_id", "rooms.id"],
        ),
    )

    building_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_name: Mapped[str] = mapped_column(String, nullable=False)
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
            ["building_id", "neighbour_id"],
            ["rooms.building_id", "rooms.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["building_id", "door_id"],
            ["doors.building_id", "doors.id"],
        ),
        CheckConstraint("room_id < neighbour_id", name="ck_adjacencies_room_order"),
    )

    building_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    room_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    neighbour_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    door_id: Mapped[int | None] = mapped_column(Integer)


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    username: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
