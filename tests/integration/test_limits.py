import copy

import pytest
from sqlalchemy import text

from app.domain.limits import MAX_ID, MAX_NAME_LENGTH
from tests.integration.payloads import two_room_payload

pytestmark = pytest.mark.integration


def _with(mutate) -> dict:
    payload = two_room_payload()
    mutate(payload)
    return payload


def _floor(payload: dict) -> dict:
    return payload["floors"][0]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: _floor(p)["rooms"][0].update(id=MAX_ID + 1),
        lambda p: _floor(p)["rooms"][0]["adjacent_rooms"][0].update(room_id=MAX_ID + 1),
        lambda p: _floor(p)["rooms"][0]["adjacent_rooms"][0].update(door_id=MAX_ID + 1),
        lambda p: _floor(p)["doors"][0].update(id=MAX_ID + 1),
        lambda p: _floor(p)["doors"][0].update(connects_rooms=[1, MAX_ID + 1]),
        lambda p: _floor(p).update(level=2**31),
        lambda p: _floor(p).update(level=-(2**31) - 1),
        lambda p: p.update(name="x" * (MAX_NAME_LENGTH + 1)),
        lambda p: _floor(p).update(floor_name="x" * (MAX_NAME_LENGTH + 1)),
        lambda p: _floor(p)["rooms"][0].update(name="x" * (MAX_NAME_LENGTH + 1)),
        lambda p: _floor(p)["rooms"][0].update(category="x" * 101),
        lambda p: _floor(p)["rooms"][0].update(id=-5),
    ],
)
def test_out_of_range_values_are_422_not_500(client, mutate):
    response = client.post("/api/buildings", json=_with(mutate))
    assert response.status_code == 422, response.text


def test_the_largest_allowed_values_are_stored(client):
    def push_to_the_limits(payload):
        floor = _floor(payload)
        floor["level"] = 2**31 - 1
        floor["rooms"][0]["id"] = MAX_ID
        floor["rooms"][1]["adjacent_rooms"][0]["room_id"] = MAX_ID
        floor["rooms"][0]["name"] = "x" * MAX_NAME_LENGTH
        floor["doors"][0]["id"] = MAX_ID
        floor["doors"][0]["connects_rooms"] = [MAX_ID, 2]
        for room in floor["rooms"]:
            for link in room["adjacent_rooms"]:
                link["door_id"] = MAX_ID

    response = client.post("/api/buildings", json=_with(push_to_the_limits))
    assert response.status_code == 201, response.text
    fetched = client.get(f"/api/buildings/{response.json()['id']}").json()
    assert fetched["floors"][0]["level"] == 2**31 - 1
    assert MAX_ID in [room["id"] for room in fetched["floors"][0]["rooms"]]


def test_oversized_version_and_names_are_422_on_every_write(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    url = f"/api/buildings/{created['id']}"
    too_big = 2**63
    assert client.put(url, json=two_room_payload() | {"version": too_big}).status_code == 422
    assert client.patch(url, json={"name": "X", "version": too_big}).status_code == 422
    assert client.patch(url, json={"name": "x" * 201, "version": 1}).status_code == 422
    assert client.request("DELETE", url, json={"version": too_big}).status_code == 422
    door = {"id": 99, "room_ids": [1, 2], "version": 1}
    assert client.post(f"{url}/doors", json=door | {"id": MAX_ID + 1}).status_code == 422
    assert client.post(f"{url}/doors", json=door | {"room_ids": [1, MAX_ID + 1]}).status_code == 422
    assert client.post(f"{url}/doors", json=door | {"version": too_big}).status_code == 422


def test_fixture_shape_has_the_same_limits(client):
    body = {
        "name": "HQ",
        "floors": [
            {
                "floor_name": "L1",
                "level": 0,
                "rooms": {
                    str(MAX_ID + 1): {
                        "id": MAX_ID + 1,
                        "name": "A",
                        "category": "OFFICE",
                        "adjacent_rooms": [],
                    }
                },
                "doors": {},
            }
        ],
    }
    assert client.post("/api/buildings", json=body).status_code == 422
    body = copy.deepcopy(body)
    body["floors"][0]["rooms"] = {}
    body["name"] = "x" * 201
    assert client.post("/api/buildings", json=body).status_code == 422


def test_a_body_over_the_size_limit_is_413(client):
    from app.config import get_settings

    huge = "x" * (get_settings().max_body_bytes + 1)
    response = client.post("/api/buildings", content=huge, headers={"content-type": "text/plain"})
    assert response.status_code == 413


def test_server_side_session_settings(client):
    from app.db.session import engine, session_scope

    def show(session, name):
        return session.execute(text(f"SHOW {name}")).scalar()

    with engine.connect() as connection:
        assert connection.execute(text("SHOW lock_timeout")).scalar() == "500ms"
        assert connection.execute(text("SHOW statement_timeout")).scalar() == "10s"

    with session_scope(read_only=True) as session:
        assert show(session, "transaction_isolation") == "repeatable read"
        assert show(session, "transaction_read_only") == "on"
        with pytest.raises(Exception, match="read-only"):
            session.execute(text("CREATE TEMP TABLE nope (a int)"))
        session.rollback()

    # The same pooled connection is handed back at read committed, writable.
    with session_scope() as session:
        assert show(session, "transaction_isolation") == "read committed"
        assert show(session, "transaction_read_only") == "off"
        session.execute(text("CREATE TEMP TABLE fine (a int)"))
