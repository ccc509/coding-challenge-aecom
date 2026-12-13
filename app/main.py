import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.middleware import BodySizeLimitMiddleware
from app.api.routes.buildings import router as buildings_router
from app.api.routes.doors import router as doors_router
from app.api.routes.health import router as health_router
from app.api.routes.token import router as token_router
from app.auth.tokens import require_access_token_ttl, require_jwt_secret
from app.config import get_settings
from app.db.migrate import upgrade_database, wait_for_database
from app.seed.run import seed_if_empty
from app.seed.users import seed_admin_user

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    require_jwt_secret(settings.jwt_secret)
    require_access_token_ttl(settings.access_token_ttl_seconds)
    wait_for_database()
    upgrade_database()
    seed_if_empty()
    seed_admin_user()
    yield


app = FastAPI(title="Building Management API", lifespan=lifespan)
register_exception_handlers(app)
app.add_middleware(BodySizeLimitMiddleware, max_bytes=get_settings().max_body_bytes)
app.include_router(health_router)
app.include_router(token_router, prefix="/api")
app.include_router(buildings_router, prefix="/api")
app.include_router(doors_router, prefix="/api")
