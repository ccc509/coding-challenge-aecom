import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import openapi
from app.api.errors import register_exception_handlers
from app.api.middleware import BodySizeLimitMiddleware, InFlightLimitMiddleware
from app.api.routes.buildings import router as buildings_router
from app.api.routes.doors import router as doors_router
from app.api.routes.health import router as health_router
from app.api.routes.token import router as token_router
from app.auth.tokens import require_access_token_ttl, require_jwt_secret
from app.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    require_jwt_secret(settings.jwt_secret)
    require_access_token_ttl(settings.access_token_ttl_seconds)
    yield


app = FastAPI(
    title="Building Management API",
    version="0.1.0",
    summary="Buildings, floors, rooms, and the doors between them",
    description=openapi.DESCRIPTION,
    openapi_tags=openapi.TAGS,
    lifespan=lifespan,
)
register_exception_handlers(app)
app.add_middleware(BodySizeLimitMiddleware, max_bytes=get_settings().max_body_bytes)
# Added last, so it runs first: an overloaded service refuses before reading any body.
app.add_middleware(InFlightLimitMiddleware, max_in_flight=get_settings().max_in_flight_requests)
app.include_router(health_router)
app.include_router(token_router, prefix="/api")
app.include_router(buildings_router, prefix="/api")
app.include_router(doors_router, prefix="/api")
