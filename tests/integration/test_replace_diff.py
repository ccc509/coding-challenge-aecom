import copy

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


def _floor(name, level, rooms, doors):
    """rooms: id -> (name, category, neighbor ids). doors: id -> (is_external, room ids)."""
    return {
        "floor_name": name,
        "level": level,
        "rooms": {
            str(i): {"id": i, "name": n, "category": c, "adjacent_rooms": adj}
            for i, (n, c, adj) in rooms.items()
        },
        "doors": {
            str(i): {"id": i, "is_external": ext, "connects_rooms": rs}
            for i, (ext, rs) in doors.items()
        },
    }


def _building(*floors):
    return {"name": "HQ", "floors": list(floors)}


def _l1(**changes):
    rooms = {
        1: ("Lobby", "HALLWAY", [2, 3]),
        2: ("Office", "OFFICE", [1, 3]),
        3: ("Kitchen", "KITCHEN", [1, 2]),
    }
    doors = {10: (False, [1, 2]), 11: (False, [1, 3]), 20: (True, [2])}
    rooms.update(changes.get("rooms", {}))
    doors.update(changes.get("doors", {}))
    for room_id in changes.get("drop_rooms", ()):
        del rooms[room_id]
    for door_id in changes.get("drop_doors", ()):
        del doors[door_id]
    return _floor("L1", changes.get("level", 0), rooms, doors)


def _l2(rooms=None, doors=None, level=1, name="L2"):
    rooms = (
        rooms
        if rooms is not None
        else {
            4: ("Annex", "OFFICE", [5]),
            5: ("Store", "STORAGE", [4]),
        }
    )
    doors = doors if doors is not None else {12: (False, [4, 5])}
    return _floor(name, level, rooms, doors)


BASE = _building(_l1(), _l2())

SCENARIOS = {
    "no change": BASE,
    "rename and recategorize rooms, move levels": _building(
        _l1(
            level=5,
            rooms={
                1: ("Foyer", "LOBBY", [2, 3]),
                2: ("Study", "OFFICE", [1, 3]),
            },
        ),
        _l2(level=-1),
    ),
    "drop a room, its door, and its neighbor links": _building(
        _l1(
            drop_rooms=[3],
            drop_doors=[11],
            rooms={1: ("Lobby", "HALLWAY", [2]), 2: ("Office", "OFFICE", [1])},
        ),
        _l2(),
    ),
    "add a room, a door, and a floor": _building(
        _l1(
            rooms={
                1: ("Lobby", "HALLWAY", [2, 3, 6]),
                6: ("Hall", "HALLWAY", [1]),
            },
            doors={13: (False, [1, 6])},
        ),
        _l2(),
        _l2(rooms={7: ("Roof", "ROOF", [])}, doors={}, level=2, name="L3"),
    ),
    "drop a floor": _building(_l1()),
    "move a room to another floor": _building(
        _l1(
            rooms={
                1: ("Lobby", "HALLWAY", [2, 3, 5]),
                5: ("Store", "STORAGE", [1]),
            },
            doors={13: (False, [1, 5])},
        ),
        _l2(rooms={4: ("Annex", "OFFICE", [])}, doors={}),
    ),
    "swap doors, change an external door's room": _building(
        _l1(
            drop_doors=[10, 20],
            doors={14: (False, [2, 3]), 21: (True, [3])},
        ),
        _l2(),
    ),
    "same pair, new door id": _building(_l1(drop_doors=[10], doors={15: (False, [1, 2])}), _l2()),
}


def _create(client, body):
    response = client.post("/api/buildings", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize("name", SCENARIOS)
def test_replace_stores_exactly_what_create_would_store(client, name):
    target = SCENARIOS[name]
    existing = _create(client, BASE)
    response = client.put(
        f"/api/buildings/{existing['id']}", json=target | {"version": existing["version"]}
    )
    assert response.status_code == 200, response.text

    fresh = _create(client, target)
    stored = client.get(f"/api/buildings/{existing['id']}").json()
    assert stored["floors"] == fresh["floors"]
    assert response.json()["floors"] == fresh["floors"]
    assert stored["version"] == 2


def test_replace_writes_only_the_rows_that_changed(client):
    from app.db.session import engine

    existing = _create(client, BASE)

    def xmins() -> dict[tuple[str, int], str]:
        with engine.connect() as connection:
            rooms = connection.execute(
                text("SELECT id, xmin::text FROM rooms WHERE building_id = :b"),
                {"b": existing["id"]},
            ).all()
            adjacencies = connection.execute(
                text(
                    "SELECT room_id * 1000 + neighbour_id, xmin::text FROM adjacencies "
                    "WHERE building_id = :b"
                ),
                {"b": existing["id"]},
            ).all()
        return {("room", i): x for i, x in rooms} | {("adjacency", i): x for i, x in adjacencies}

    before = xmins()
    target = copy.deepcopy(BASE)
    target["floors"][0]["rooms"]["2"]["name"] = "Studio"
    response = client.put(
        f"/api/buildings/{existing['id']}", json=target | {"version": existing["version"]}
    )
    assert response.status_code == 200, response.text
    after = xmins()

    assert after.keys() == before.keys()
    changed = {key for key in before if before[key] != after[key]}
    assert changed == {("room", 2)}
