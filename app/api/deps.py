from typing import Annotated

from fastapi import Depends

from app.repositories.sqlalchemy_building_repository import SqlAlchemyBuildingRepository
from app.services.building_service import BuildingService


def get_building_service() -> BuildingService:
    return BuildingService(SqlAlchemyBuildingRepository())


BuildingServiceDep = Annotated[BuildingService, Depends(get_building_service)]
