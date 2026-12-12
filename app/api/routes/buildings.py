from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.cursor import decode_cursor, encode_cursor
from app.api.deps import BuildingServiceDep, require_access_token
from app.api.schemas.building import (
    BuildingCreate,
    BuildingListOut,
    BuildingOut,
    BuildingReplace,
    VersionBody,
    building_out,
    summary_out,
)

router = APIRouter(
    prefix="/buildings",
    tags=["buildings"],
    dependencies=[Depends(require_access_token)],
)


@router.get("", response_model=BuildingListOut)
def list_buildings(
    service: BuildingServiceDep,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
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
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.create_building(body.to_draft()))


@router.get("/{building_id}", response_model=BuildingOut)
def get_building(
    building_id: UUID,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.get_building(building_id))


@router.put("/{building_id}", response_model=BuildingOut)
def replace_building(
    building_id: UUID,
    body: BuildingReplace,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.replace_building(building_id, body.version, body.to_draft()))


@router.delete("/{building_id}", response_model=BuildingOut)
def archive_building(
    building_id: UUID,
    body: VersionBody,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.archive_building(building_id, body.version))
