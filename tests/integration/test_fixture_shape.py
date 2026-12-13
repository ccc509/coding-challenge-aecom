import json
from pathlib import Path

import pytest

from tests.integration.payloads import two_room_payload

pytestmark = pytest.mark.integration

FIXTURE = Path(__file__).resolve().parents[2] / "building_data(1).json"


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text())


def _room(building: dict, room_id: int) -> dict:
    return next(r for r in building["floors"][0]["rooms"] if r["id"] == room_id)


def test_the_fixture_file_can_be_posted_as_is(client):
    response = client.post("/api/buildings", json=_fixture())
    assert response.status_code == 201, response.text
    building = response.json()
    assert building["name"] == "AECOM AI Headquarters"
    floor = building["floors"][0]
    assert [room["id"] for room in floor["rooms"]] == [6, 7, 13, 17, 19]
    assert [door["id"] for door in floor["doors"]] == [51076, 85912, 86128, 90138, 127033]
    hallway = [(n["room_id"], n["door_id"]) for n in _room(building, 17)["adjacent_rooms"]]
    assert hallway == [(6, 90138), (7, 85912), (13, 51076), (19, 86128)]
    living_room = [(n["room_id"], n["door_id"]) for n in _room(building, 6)["adjacent_rooms"]]
    assert living_room == [(13, None), (17, 90138), (19, None)]
    external = next(d for d in floor["doors"] if d["id"] == 127033)
    assert external == {"id": 127033, "is_external": True, "connects_rooms": [6]}


def test_the_fixture_shape_and_the_api_shape_store_the_same_building(client):
    from_fixture = client.post("/api/buildings", json=_fixture()).json()
    # Post what the API returned, which is the API shape.
    from_api_shape = client.post(
        "/api/buildings",
        json={"name": from_fixture["name"], "floors": from_fixture["floors"]},
    ).json()
    assert from_api_shape["floors"] == from_fixture["floors"]


def test_the_fixture_shape_can_replace_a_building(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    body = _fixture() | {"name": "Replaced", "version": created["version"]}
    response = client.put(f"/api/buildings/{created['id']}", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2
    assert response.json()["floors"][0]["floor_name"] == "V2-A-05"
    assert len(response.json()["floors"][0]["rooms"]) == 5


def test_room_door_list_is_optional(client):
    body = _fixture()
    for room in body["floors"][0]["rooms"].values():
        del room["doors"]
    response = client.post("/api/buildings", json=body)
    assert response.status_code == 201, response.text
    assert _room(response.json(), 17)["adjacent_rooms"][0]["door_id"] == 90138


def _broken(mutate) -> dict:
    body = _fixture()
    mutate(body["floors"][0])
    return body


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda f: f["rooms"]["6"].update(id=60), "does not match its id"),
        (lambda f: f["doors"]["51076"].update(id=1), "does not match its id"),
        (lambda f: f["rooms"]["6"]["doors"].remove("127033"), "lists doors"),
        (lambda f: f["rooms"]["17"]["adjacent_rooms"].remove(19), "do not agree"),
        (lambda f: f["rooms"]["6"]["adjacent_rooms"].append(99), "not on this floor"),
        (lambda f: f["doors"]["51076"].update(connects_rooms=[13, 19]), "lists doors"),
    ],
)
def test_bad_fixture_shape_is_rejected_with_422(client, mutate, message):
    response = client.post("/api/buildings", json=_broken(mutate))
    assert response.status_code == 422
    assert message in response.text


def test_a_second_door_on_one_pair_is_rejected(client):
    def add_duplicate(floor):
        floor["doors"]["1"] = {"id": 1, "is_external": False, "connects_rooms": [6, 17]}
        for room_id in ("6", "17"):
            floor["rooms"][room_id]["doors"].append("1")

    response = client.post("/api/buildings", json=_broken(add_duplicate))
    assert response.status_code == 422
    assert "more than one door" in response.text


def test_errors_are_reported_against_the_shape_that_was_sent(client):
    response = client.post("/api/buildings", json=_broken(lambda f: f["rooms"]["6"].pop("name")))
    assert response.status_code == 422
    locations = [error["loc"] for error in response.json()["detail"]]
    assert all(loc[1] == "fixture" for loc in locations), locations
