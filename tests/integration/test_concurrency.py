import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from app.db.errors import DatabaseBusy
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.domain.errors import Conflict
from app.services.building_service import BuildingService
from tests.factories import ROOM_A, ROOM_B, ROOM_C, two_room_draft
from tests.integration.payloads import two_room_payload

pytestmark = pytest.mark.integration

RACERS = 8


@pytest.fixture
def service(client) -> BuildingService:
    return BuildingService(SqlAlchemyUnitOfWork)


@pytest.fixture
def building(service):
    """Three rooms with no doors, at version 1."""
    draft = two_room_draft(
        neighbor_door_id=None, include_internal_door=False, extra_neighbor_without_door=True
    )
    return service.create_building(draft)


def race(calls):
    """Run every call at the same moment and return `("ok", result)` or `("error", exc)`."""
    barrier = threading.Barrier(len(calls))

    def run(call):
        barrier.wait()
        try:
            return "ok", call()
        except Exception as exc:  # noqa: BLE001 - the test inspects every failure
            return "error", exc

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def outcomes(results):
    ok = [value for kind, value in results if kind == "ok"]
    errors = [value for kind, value in results if kind == "error"]
    return ok, errors


def test_racing_renames_from_one_version_have_one_winner(service, building):
    results = race(
        [lambda i=i: service.rename_building(building.id, 1, f"Name {i}") for i in range(RACERS)]
    )
    ok, errors = outcomes(results)
    assert len(ok) == 1
    assert len(errors) == RACERS - 1
    assert all(isinstance(error, Conflict) and "stale version" in str(error) for error in errors)

    stored = service.get_building(building.id)
    assert stored.version == 2
    assert stored.name == ok[0].name


def test_racing_doors_on_one_pair_have_one_winner(service, building):
    results = race(
        [
            lambda i=i: service.add_door(building.id, 1, 100 + i, (ROOM_A, ROOM_B))
            for i in range(RACERS)
        ]
    )
    ok, errors = outcomes(results)
    assert len(ok) == 1 and ok[0].created
    assert all(isinstance(error, Conflict) for error in errors)

    stored = service.get_building(building.id)
    assert stored.version == 2
    assert sorted(stored.floors[0].doors) == [ok[0].door.id]


def test_racing_retries_of_the_same_door_all_succeed_and_create_it_once(service, building):
    results = race(
        [lambda: service.add_door(building.id, 1, 100, (ROOM_A, ROOM_B)) for _ in range(RACERS)]
    )
    ok, errors = outcomes(results)
    assert errors == []
    assert sorted(result.created for result in ok) == [False] * (RACERS - 1) + [True]
    assert service.get_building(building.id).version == 2


def test_racing_doors_on_different_pairs_still_serialize_on_version(service, building):
    pairs = [(ROOM_A, ROOM_B), (ROOM_A, ROOM_C), (ROOM_B, ROOM_C)]
    results = race(
        [
            lambda i=i, pair=pair: service.add_door(building.id, 1, 100 + i, pair)
            for i, pair in enumerate(pairs)
        ]
    )
    ok, errors = outcomes(results)
    assert len(ok) == 1
    assert len(errors) == 2
    assert service.get_building(building.id).version == 2


def test_every_kind_of_write_races_to_one_winner(service, building):
    draft = two_room_draft(name="Replaced")
    results = race(
        [
            lambda: service.rename_building(building.id, 1, "Renamed"),
            lambda: service.replace_building(building.id, 1, draft),
            lambda: service.archive_building(building.id, 1),
            lambda: service.add_door(building.id, 1, 100, (ROOM_A, ROOM_B)),
        ]
    )
    ok, errors = outcomes(results)
    assert len(ok) == 1
    assert all(isinstance(error, Conflict) for error in errors)
    assert service.get_building(building.id).version == 2


def test_writers_on_different_buildings_do_not_wait_for_each_other(service, building):
    other = service.create_building(two_room_draft(name="Other"))
    results = race(
        [
            lambda: service.rename_building(building.id, 1, "First"),
            lambda: service.rename_building(other.id, 1, "Second"),
        ]
    )
    ok, errors = outcomes(results)
    assert errors == []
    assert {building.name for building in ok} == {"First", "Second"}


def _hold_row_lock(building_id):
    from app.db.session import engine

    connection = engine.connect()
    connection.execute(
        text("SELECT id FROM buildings WHERE id = :id FOR UPDATE"), {"id": str(building_id)}
    )
    return connection


def test_a_held_building_lock_times_out_as_busy(service, building):
    holder = _hold_row_lock(building.id)
    try:
        with pytest.raises(DatabaseBusy):
            service.rename_building(building.id, 1, "Blocked")
    finally:
        holder.rollback()
        holder.close()
    assert service.rename_building(building.id, 1, "Freed").version == 2


def test_http_returns_503_with_retry_after_while_locked_and_reads_still_work(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    url = f"/api/buildings/{created['id']}"
    holder = _hold_row_lock(created["id"])
    try:
        blocked = client.patch(url, json={"name": "Blocked", "version": 1})
        assert blocked.status_code == 503
        assert blocked.headers["retry-after"] == "1"
        assert client.get(url).status_code == 200
        assert client.get("/api/buildings").status_code == 200
        assert client.get("/health").status_code == 200
    finally:
        holder.rollback()
        holder.close()
    assert client.patch(url, json={"name": "Freed", "version": 1}).status_code == 200


def test_an_error_midway_leaves_nothing_behind(service, building):
    """A failed write rolls back: no version bump, no partial rows."""
    with pytest.raises(Conflict):
        service.add_door(building.id, 99, 100, (ROOM_A, ROOM_B))
    stored = service.get_building(building.id)
    assert stored.version == 1
    assert stored.floors[0].doors == {}
