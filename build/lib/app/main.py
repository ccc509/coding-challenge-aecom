import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.routes.buildings import router as buildings_router
from app.api.routes.doors import router as doors_router
from app.api.routes.health import router as health_router
from app.db.migrate import upgrade_database, wait_for_database
from app.seed.run import seed_if_empty

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    wait_for_database()
    upgrade_database()
    seed_if_empty()
    yield


app = FastAPI(title="Building Management API", lifespan=lifespan)
register_exception_handlers(app)
app.include_router(health_router)
app.include_router(buildings_router, prefix="/api")
app.include_router(doors_router, prefix="/api")
