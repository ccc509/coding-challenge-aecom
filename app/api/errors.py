from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.db.errors import DatabaseBusy
from app.domain.errors import Conflict, InvalidBuilding, NotFound

BUSY_RETRY_AFTER_SECONDS = "1"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(NotFound)
    def not_found(_request: object, exc: NotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(Conflict)
    def conflict(_request: object, exc: Conflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(InvalidBuilding)
    def invalid(_request: object, exc: InvalidBuilding) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(DatabaseBusy)
    def busy(_request: object, exc: DatabaseBusy) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": str(exc)},
            headers={"Retry-After": BUSY_RETRY_AFTER_SECONDS},
        )
