from uuid import uuid4

import pytest

from tests.integration.payloads import invalid_tree_payload, two_room_payload

pytestmark = pytest.mark.integration


def test_create_returns_201_with_version_one(client):
    response = client.post("/api/buildings", json=two_room_payload(name="Alpha"))
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Alpha"
    assert body["version"] == 1
    assert body["archived_at"] is None
    fetched = client.get(f"/api/buildings/{body['id']}")
    assert fetched.json()["created_at"] == body["created_at"]
    assert len(body["floors"]) == 1
    assert len(body["floors"][0]["rooms"]) == 2


def test_get_returns_full_tree(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    response = client.get(f"/api/buildings/{created['id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["floors"][0]["rooms"][0]["adjacent_rooms"]


def test_list_returns_summaries_without_rooms(client):
    created = client.post("/api/buildings", json=two_room_payload(name="Listed")).json()
    response = client.get("/api/buildings")
    assert response.status_code == 200
    body = response.json()
    assert len(body["buildings"]) == 1
    summary = body["buildings"][0]
    assert summary["id"] == created["id"]
    assert summary["name"] == "Listed"
    assert summary["version"] == 1
    assert summary["floor_count"] == 1
    assert "rooms" not in summary
    assert "floors" not in summary


def test_get_unknown_building_returns_404(client):
    response = client.get(f"/api/buildings/{uuid4()}")
    assert response.status_code == 404


def test_create_invalid_tree_returns_422(client):
    response = client.post("/api/buildings", json=invalid_tree_payload())
    assert response.status_code == 422


def test_replace_bumps_version(client):
    created = client.post("/api/buildings", json=two_room_payload(name="Old")).json()
    payload = two_room_payload(name="New")
    payload["version"] = created["version"]
    response = client.put(f"/api/buildings/{created['id']}", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "New"
    assert body["version"] == created["version"] + 1


def test_replace_stale_version_returns_409(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    payload = two_room_payload(name="Stale")
    payload["version"] = created["version"]
    assert client.put(f"/api/buildings/{created['id']}", json=payload).status_code == 200

    payload["name"] = "Too late"
    response = client.put(f"/api/buildings/{created['id']}", json=payload)
    assert response.status_code == 409


def test_archive_hides_from_list_but_get_still_works(client):
    created = client.post("/api/buildings", json=two_room_payload(name="Archive me")).json()
    archived = client.request(
        "DELETE",
        f"/api/buildings/{created['id']}",
        json={"version": created["version"]},
    )
    assert archived.status_code == 200
    body = archived.json()
    assert body["archived_at"] is not None
    assert body["version"] == created["version"] + 1

    listed = client.get("/api/buildings").json()
    assert listed["buildings"] == []

    fetched = client.get(f"/api/buildings/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["archived_at"] is not None


def test_replace_archived_returns_409(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    archived = client.request(
        "DELETE",
        f"/api/buildings/{created['id']}",
        json={"version": created["version"]},
    ).json()
    payload = two_room_payload(name="Nope")
    payload["version"] = archived["version"]
    response = client.put(f"/api/buildings/{created['id']}", json=payload)
    assert response.status_code == 409


def test_archive_archived_returns_409(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    first = client.request(
        "DELETE",
        f"/api/buildings/{created['id']}",
        json={"version": created["version"]},
    )
    assert first.status_code == 200
    second = client.request(
        "DELETE",
        f"/api/buildings/{created['id']}",
        json={"version": first.json()["version"]},
    )
    assert second.status_code == 409


def test_list_paging_with_cursor(client):
    first = client.post("/api/buildings", json=two_room_payload(name="One")).json()
    second = client.post("/api/buildings", json=two_room_payload(name="Two")).json()

    page1 = client.get("/api/buildings", params={"limit": 1})
    assert page1.status_code == 200
    body1 = page1.json()
    assert len(body1["buildings"]) == 1
    assert body1["buildings"][0]["id"] == first["id"]
    assert body1["next_cursor"] is not None

    page2 = client.get(
        "/api/buildings",
        params={"limit": 1, "cursor": body1["next_cursor"]},
    )
    assert page2.status_code == 200
    body2 = page2.json()
    assert len(body2["buildings"]) == 1
    assert body2["buildings"][0]["id"] == second["id"]
    assert body2["next_cursor"] is None


def test_patch_renames_without_touching_the_tree(client):
    created = client.post("/api/buildings", json=two_room_payload(name="Old")).json()
    response = client.patch(
        f"/api/buildings/{created['id']}", json={"name": "  Tower ", "version": 1}
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["name"], body["version"]) == ("Tower", 2)
    assert body["floors"] == created["floors"]
    assert client.get(f"/api/buildings/{created['id']}").json()["name"] == "Tower"


def test_patch_stale_version_returns_409(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    response = client.patch(
        f"/api/buildings/{created['id']}", json={"name": "New", "version": 7}
    )
    assert response.status_code == 409


def test_patch_archived_returns_409(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    client.request("DELETE", f"/api/buildings/{created['id']}", json={"version": 1})
    response = client.patch(
        f"/api/buildings/{created['id']}", json={"name": "New", "version": 2}
    )
    assert response.status_code == 409


def test_patch_blank_name_returns_422_and_unknown_building_404(client):
    created = client.post("/api/buildings", json=two_room_payload()).json()
    blank = client.patch(f"/api/buildings/{created['id']}", json={"name": " ", "version": 1})
    assert blank.status_code == 422
    missing = client.patch(f"/api/buildings/{uuid4()}", json={"name": "X", "version": 1})
    assert missing.status_code == 404
