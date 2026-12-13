from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Response

from app.api import openapi
from app.api.deps import BuildingServiceDep, require_access_token
from app.api.schemas.building import DoorCreate, DoorWriteOut, door_out

router = APIRouter(
    prefix="/buildings/{building_id}/doors",
    tags=["doors"],
    dependencies=[Depends(require_access_token)],
)


@router.post(
    "",
    response_model=DoorWriteOut,
    status_code=201,
    summary="Add a door between two rooms",
    description=(
        "Both rooms must be on the same floor. The door is internal. If the rooms were not "
        "neighbors they become neighbors. `201` when the door is new. `200` when the same "
        "door (same id, same two rooms) already exists, so a retry after a lost response "
        "is safe. The response carries the building's new `version`."
    ),
    responses={
        200: {"description": "The door already existed. Nothing changed.", "model": DoorWriteOut},
        **openapi.WRITE_EXISTING,
    },
)
def add_door(
    building_id: UUID,
    body: Annotated[DoorCreate, Body(examples=[openapi.DOOR_EXAMPLE])],
    response: Response,
    service: BuildingServiceDep,
) -> DoorWriteOut:
    result = service.add_door(building_id, body.version, body.id, body.room_ids)
    response.status_code = 201 if result.created else 200
    return door_out(result.door, result.version)
