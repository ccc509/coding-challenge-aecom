"""Request bodies that accept either shape of a building.

`POST` and `PUT` take the API shape (rooms and doors as lists) or the fixture shape (rooms
and doors as objects keyed by id). The shape is picked from the data before validation, so a
bad request is reported against one shape only.
"""

from typing import Annotated, Any, Union

from pydantic import Discriminator, Tag

from app.api.schemas.building import BuildingCreate, BuildingReplace
from app.api.schemas.fixture import FixtureBuildingIn, FixtureBuildingReplace

CANONICAL = "api"
FIXTURE = "fixture"


def _shape(value: Any) -> str:
    if isinstance(value, FixtureBuildingIn):
        return FIXTURE
    floors = value.get("floors") if isinstance(value, dict) else None
    if isinstance(floors, list):
        for floor in floors:
            if isinstance(floor, dict) and isinstance(floor.get("rooms"), dict):
                return FIXTURE
    return CANONICAL


CreateBody = Annotated[
    Annotated[BuildingCreate, Tag(CANONICAL)]
    | Annotated[FixtureBuildingIn, Tag(FIXTURE)],
    Discriminator(_shape),
]

ReplaceBody = Annotated[
    Annotated[BuildingReplace, Tag(CANONICAL)]
    | Annotated[FixtureBuildingReplace, Tag(FIXTURE)],
    Discriminator(_shape),
]
