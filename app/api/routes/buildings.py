from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.cursor import decode_cursor, encode_cursor
from app.api.deps import get_building_service
from app.api.schemas.building import (
    BuildingCreate,
    BuildingListOut,
    BuildingOut,
    BuildingReplace,
    VersionBody,
    building_out,
    summary_out,
)
from app.services.building_service import BuildingService

router = APIRouter(prefix="/buildings", tags=["buildings"])


@router.get("", response_model=BuildingListOut)
def list_buildings(
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    service: BuildingService = Depends(get_building_service),
) -> BuildingListOut:
    decoded = decode_cursor(cursor) if cursor else None
    summaries, next_cursor = service.list_buildings(limit, decoded)
    return BuildingListOut(
        buildings=[summary_out(item) for item in summaries],
        next_cursor=encode_cursor(*next_cursor) if next_cursor else None,
    )


@router.post("", response_model=BuildingOut, status_code=201)
def create_building(
    body: BuildingCreate,
    service: BuildingService = Depends(get_building_service),
) -> BuildingOut:
    return building_out(service.create_building(body.to_draft()))


@router.get("/{building_id}", response_model=BuildingOut)
def get_building(
    building_id: UUID,
    service: BuildingService = Depends(get_building_service),
) -> BuildingOut:
    return building_out(service.get_building(building_id))


@router.put("/{building_id}", response_model=BuildingOut)
def replace_building(
    building_id: UUID,
    body: BuildingReplace,
    service: BuildingService = Depends(get_building_service),
) -> BuildingOut:
    return building_out(service.replace_building(building_id, body.version, body.to_draft()))


@router.delete("/{building_id}", response_model=BuildingOut)
def archive_building(
    building_id: UUID,
    body: VersionBody,
    service: BuildingService = Depends(get_building_service),
) -> BuildingOut:
    return building_out(service.archive_building(building_id, body.version))
