from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import register_exception_handlers
from app.db.errors import DatabaseBusy
from app.domain.errors import Conflict, InvalidBuilding, NotFound


def _client() -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/not-found")
    def not_found():
        raise NotFound("missing")

    @app.get("/conflict")
    def conflict():
        raise Conflict("busy")

    @app.get("/invalid")
    def invalid():
        raise InvalidBuilding("bad tree")

    @app.get("/busy")
    def busy():
        raise DatabaseBusy("locked")

    return TestClient(app)


def test_not_found_maps_to_404():
    response = _client().get("/not-found")
    assert response.status_code == 404
    assert response.json() == {"detail": "missing"}


def test_conflict_maps_to_409():
    response = _client().get("/conflict")
    assert response.status_code == 409
    assert response.json() == {"detail": "busy"}


def test_invalid_maps_to_422():
    response = _client().get("/invalid")
    assert response.status_code == 422
    assert response.json() == {"detail": "bad tree"}


def test_database_busy_maps_to_503():
    response = _client().get("/busy")
    assert response.status_code == 503
    assert response.json() == {"detail": "locked"}
