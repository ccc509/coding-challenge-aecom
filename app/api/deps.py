from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.tokens import InvalidToken, decode_access_token
from app.config import get_settings
from app.repositories.sqlalchemy_building_repository import SqlAlchemyBuildingRepository
from app.services.building_service import BuildingService

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="bearer")


def get_building_service() -> BuildingService:
    return BuildingService(SqlAlchemyBuildingRepository())


def require_access_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        return decode_access_token(credentials.credentials, secret=get_settings().jwt_secret)
    except InvalidToken:
        raise _unauthorized() from None


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


BuildingServiceDep = Annotated[BuildingService, Depends(get_building_service)]
