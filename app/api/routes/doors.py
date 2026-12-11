from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_building_service
from app.api.schemas.building import DoorCreate, DoorWriteOut, door_out
from app.services.building_service import BuildingService

router = APIRouter(prefix="/buildings/{building_id}/doors", tags=["doors"])


@router.post("", response_model=DoorWriteOut)
def add_door(
    building_id: UUID,
    body: DoorCreate,
    response: Response,
    service: BuildingService = Depends(get_building_service),
) -> DoorWriteOut:
    result = service.add_door(building_id, body.version, body.id, body.room_ids)
    response.status_code = 201 if result.created else 200
    return door_out(result.door, result.version)
