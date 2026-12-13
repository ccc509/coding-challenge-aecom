from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.cursor import decode_cursor, encode_cursor
from app.api.deps import BuildingServiceDep, require_access_token
from app.api.schemas.bodies import CreateBody, ReplaceBody
from app.api.schemas.building import (
    BuildingListOut,
    BuildingOut,
    BuildingPatch,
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
    page = service.list_buildings(limit, decoded)
    return BuildingListOut(
        buildings=[summary_out(item) for item in page.items],
        next_cursor=encode_cursor(*page.next_cursor) if page.next_cursor else None,
    )


@router.post(
    "",
    response_model=BuildingOut,
    status_code=201,
    summary="Create a building",
    description=(
        "Send the API shape (rooms and doors as lists, each room listing its neighbors with "
        "the door on the link) or the fixture shape of `building_data(1).json` (rooms and "
        "doors as objects keyed by id). Both create the same building."
    ),
)
def create_building(
    body: CreateBody,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.create_building(body.to_draft()))


@router.get("/{building_id}", response_model=BuildingOut)
def get_building(
    building_id: UUID,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.get_building(building_id))


@router.put(
    "/{building_id}",
    response_model=BuildingOut,
    summary="Replace a building's name and whole tree",
    description=(
        "Same two body shapes as create, plus the `version` last read. Only the rows that "
        "differ from the stored tree are written. Use PATCH to change the name alone."
    ),
)
def replace_building(
    building_id: UUID,
    body: ReplaceBody,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.replace_building(building_id, body.version, body.to_draft()))


@router.patch(
    "/{building_id}",
    response_model=BuildingOut,
    summary="Rename a building",
    description="Changes the name and bumps `version`. Floors, rooms, and doors are not touched.",
)
def rename_building(
    building_id: UUID,
    body: BuildingPatch,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.rename_building(building_id, body.version, body.name))


@router.delete("/{building_id}", response_model=BuildingOut)
def archive_building(
    building_id: UUID,
    body: VersionBody,
    service: BuildingServiceDep,
) -> BuildingOut:
    return building_out(service.archive_building(building_id, body.version))
