import pytest

from tests.integration.payloads import DOOR_NEW, ROOM_A, ROOM_B, two_room_payload

pytestmark = pytest.mark.integration


def _create_without_door(client) -> dict:
    return client.post("/api/buildings", json=two_room_payload(with_door=False)).json()


def test_add_door_returns_201_and_bumps_version(client):
    building = _create_without_door(client)
    response = client.post(
        f"/api/buildings/{building['id']}/doors",
        json={"id": DOOR_NEW, "room_ids": [ROOM_A, ROOM_B], "version": building["version"]},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == DOOR_NEW
    assert sorted(body["connects_rooms"]) == [ROOM_A, ROOM_B]
    assert body["version"] == building["version"] + 1


def test_add_door_exact_retry_returns_200_without_bumping_version(client):
    building = _create_without_door(client)
    payload = {"id": DOOR_NEW, "room_ids": [ROOM_A, ROOM_B], "version": building["version"]}
    first = client.post(f"/api/buildings/{building['id']}/doors", json=payload)
    assert first.status_code == 201
    version_after = first.json()["version"]

    retry = client.post(
        f"/api/buildings/{building['id']}/doors",
        json={"id": DOOR_NEW, "room_ids": [ROOM_A, ROOM_B], "version": version_after},
    )
    assert retry.status_code == 200
    assert retry.json()["id"] == DOOR_NEW
    assert retry.json()["version"] == version_after


def test_add_door_unknown_room_returns_404(client):
    building = _create_without_door(client)
    response = client.post(
        f"/api/buildings/{building['id']}/doors",
        json={"id": DOOR_NEW, "room_ids": [ROOM_A, 999], "version": building["version"]},
    )
    assert response.status_code == 404


def test_add_door_stale_version_returns_409(client):
    building = _create_without_door(client)
    first = client.post(
        f"/api/buildings/{building['id']}/doors",
        json={"id": DOOR_NEW, "room_ids": [ROOM_A, ROOM_B], "version": building["version"]},
    )
    assert first.status_code == 201

    # Building already has the door; a different door id with the old version is stale.
    response = client.post(
        f"/api/buildings/{building['id']}/doors",
        json={"id": DOOR_NEW + 1, "room_ids": [ROOM_A, ROOM_B], "version": building["version"]},
    )
    assert response.status_code == 409
