ROOM_A = 1
ROOM_B = 2
ROOM_C = 3
DOOR_INTERNAL = 10
DOOR_NEW = 99


def two_room_payload(
    *,
    name: str = "Test Building",
    floor_name: str = "L1",
    with_door: bool = True,
    with_open_neighbor: bool = False,
) -> dict:
    """Minimal valid building body for HTTP create/replace."""
    if with_open_neighbor:
        rooms = [
            {
                "id": ROOM_A,
                "name": "Room A",
                "category": "OFFICE",
                "adjacent_rooms": [
                    {"room_id": ROOM_B, "door_id": DOOR_INTERNAL},
                    {"room_id": ROOM_C, "door_id": None},
                ],
            },
            {
                "id": ROOM_B,
                "name": "Room B",
                "category": "HALLWAY",
                "adjacent_rooms": [{"room_id": ROOM_A, "door_id": DOOR_INTERNAL}],
            },
            {
                "id": ROOM_C,
                "name": "Room C",
                "category": "KITCHEN",
                "adjacent_rooms": [{"room_id": ROOM_A, "door_id": None}],
            },
        ]
        doors = [
            {
                "id": DOOR_INTERNAL,
                "is_external": False,
                "connects_rooms": [ROOM_A, ROOM_B],
            }
        ]
    elif with_door:
        rooms = [
            {
                "id": ROOM_A,
                "name": "Room A",
                "category": "OFFICE",
                "adjacent_rooms": [{"room_id": ROOM_B, "door_id": DOOR_INTERNAL}],
            },
            {
                "id": ROOM_B,
                "name": "Room B",
                "category": "HALLWAY",
                "adjacent_rooms": [{"room_id": ROOM_A, "door_id": DOOR_INTERNAL}],
            },
        ]
        doors = [
            {
                "id": DOOR_INTERNAL,
                "is_external": False,
                "connects_rooms": [ROOM_A, ROOM_B],
            }
        ]
    else:
        rooms = [
            {
                "id": ROOM_A,
                "name": "Room A",
                "category": "OFFICE",
                "adjacent_rooms": [],
            },
            {
                "id": ROOM_B,
                "name": "Room B",
                "category": "HALLWAY",
                "adjacent_rooms": [],
            },
        ]
        doors = []

    return {
        "name": name,
        "floors": [
            {
                "floor_name": floor_name,
                "level": 0,
                "rooms": rooms,
                "doors": doors,
            }
        ],
    }


def invalid_tree_payload() -> dict:
    """Passes Pydantic shape checks but fails domain validation."""
    return {
        "name": "Broken",
        "floors": [
            {
                "floor_name": "L1",
                "level": 0,
                "rooms": [
                    {
                        "id": ROOM_A,
                        "name": "Room A",
                        "category": "OFFICE",
                        "adjacent_rooms": [{"room_id": ROOM_B, "door_id": None}],
                    },
                    {
                        "id": ROOM_B,
                        "name": "Room B",
                        "category": "HALLWAY",
                        "adjacent_rooms": [],
                    },
                ],
                "doors": [],
            }
        ],
    }
