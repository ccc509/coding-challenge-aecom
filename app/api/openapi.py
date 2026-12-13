"""What the API documents about itself: error bodies, per-route responses, and examples.

The error handlers in `app/api/errors.py` and `app/api/middleware.py` produce these
bodies. `tests/api/test_openapi.py` checks that every route lists the statuses it can
return, so the document and the code cannot drift apart silently.
"""

from typing import Any

from pydantic import BaseModel, Field


class ErrorOut(BaseModel):
    detail: str = Field(description="What went wrong, in one sentence")


class ValidationIssue(BaseModel):
    type: str
    loc: list[str | int] = Field(description="Where in the body the problem is")
    msg: str
    input: Any = None


class UnprocessableOut(BaseModel):
    detail: str | list[ValidationIssue] = Field(
        description=(
            "A list of field errors when the body has the wrong shape or an out-of-range "
            "value. A sentence when the tree is well formed but breaks a building rule."
        )
    )


RETRY_AFTER = {
    "Retry-After": {
        "description": "Seconds to wait before retrying",
        "schema": {"type": "integer", "example": 1},
    }
}


def _error(status: int, description: str, **extra: Any) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": ErrorOut, "description": description, **extra}}


UNAUTHORIZED = _error(
    401,
    "The bearer token is missing, malformed, altered, or expired. "
    "Get a new one from `POST /api/token`.",
    headers={"WWW-Authenticate": {"schema": {"type": "string", "example": "Bearer"}}},
)
NOT_FOUND = _error(404, "No building with that id, or no such room in the building.")
CONFLICT = _error(
    409,
    "The `version` is stale, the building is archived, or the door id or room pair is already "
    "used. Read the building again before retrying.",
)
UNPROCESSABLE: dict[int | str, dict[str, Any]] = {
    422: {
        "model": UnprocessableOut,
        "description": "The body is invalid or breaks a building rule. See `detail`.",
    }
}
TOO_LARGE = _error(413, "The request body is larger than the server accepts (10 MB by default).")
BUSY = _error(
    503,
    "The service is busy: it is already handling its maximum number of requests, or the "
    "building lock, a statement, or the connection pool timed out. Nothing was changed. "
    "Retry after the `Retry-After` interval.",
    headers=RETRY_AFTER,
)


def responses(*groups: dict[int | str, dict[str, Any]]) -> dict[int | str, dict[str, Any]]:
    merged: dict[int | str, dict[str, Any]] = {}
    for group in groups:
        merged.update(group)
    return merged


# Reads take no building lock, but a full connection pool or a slow statement is still `503`.
READ = responses(UNAUTHORIZED, NOT_FOUND, UNPROCESSABLE, BUSY)
LIST = responses(UNAUTHORIZED, UNPROCESSABLE, BUSY)
WRITE_NEW = responses(UNAUTHORIZED, UNPROCESSABLE, TOO_LARGE, BUSY)
WRITE_EXISTING = responses(UNAUTHORIZED, NOT_FOUND, CONFLICT, UNPROCESSABLE, TOO_LARGE, BUSY)

TAGS = [
    {"name": "auth", "description": "Exchange the admin username and password for a bearer token."},
    {
        "name": "buildings",
        "description": (
            "Create, read, replace, rename, and archive buildings. Every write sends the "
            "`version` last read, and a stale one is `409`."
        ),
    },
    {"name": "doors", "description": "Add a door between two rooms on the same floor."},
    {"name": "health", "description": "Is the service up and the database answering."},
]

DESCRIPTION = """
Manage a building: floors, rooms, the doors between them, and which rooms are neighbors.

**Start here**

1. `POST /api/token` with the admin username and password. The response has an `access_token`.
2. Click **Authorize** and paste the token, or send `Authorization: Bearer <token>`.
3. `POST /api/buildings` with the body of `building_data(1).json`, unchanged.

**Versions.** A building has a `version`, starting at 1. Every write bumps it and every
write must send the version you read. If someone else wrote first you get `409`: read
again and retry. Retrying an add-door that already succeeded returns `200` with the same
door, so it is safe after a timeout.

**Busy service.** `503` with `Retry-After` means the service is at its request limit or
the database is busy. Nothing was changed. Wait and retry.
"""

# Example bodies for the docs page. `tests/api/test_openapi.py` validates each of them.
FIXTURE_SHAPE_EXAMPLE: dict[str, Any] = {
    "name": "AECOM AI Headquarters",
    "floors": [
        {
            "floor_name": "V2-A-05",
            "level": 0,
            "rooms": {
                "17": {
                    "id": 17,
                    "name": "11595",
                    "category": "HALLWAY",
                    "adjacent_rooms": [6, 7],
                    "doors": ["90138", "85912"],
                },
                "6": {
                    "id": 6,
                    "name": "11594",
                    "category": "LIVING_ROOM",
                    "adjacent_rooms": [17],
                    "doors": ["90138", "127033"],
                },
                "7": {
                    "id": 7,
                    "name": "11593",
                    "category": "BEDROOM",
                    "adjacent_rooms": [17],
                    "doors": ["85912"],
                },
            },
            "doors": {
                "90138": {"id": 90138, "is_external": False, "connects_rooms": [17, 6]},
                "85912": {"id": 85912, "is_external": False, "connects_rooms": [17, 7]},
                "127033": {"id": 127033, "is_external": True, "connects_rooms": [6]},
            },
        }
    ],
}

API_SHAPE_EXAMPLE: dict[str, Any] = {
    "name": "Small office",
    "floors": [
        {
            "floor_name": "Ground",
            "level": 0,
            "rooms": [
                {
                    "id": 1,
                    "name": "Lobby",
                    "category": "HALLWAY",
                    "adjacent_rooms": [
                        {"room_id": 2, "door_id": 10},
                        {"room_id": 3, "door_id": None},
                    ],
                },
                {
                    "id": 2,
                    "name": "Office",
                    "category": "OFFICE",
                    "adjacent_rooms": [{"room_id": 1, "door_id": 10}],
                },
                {
                    "id": 3,
                    "name": "Kitchen",
                    "category": "KITCHEN",
                    "adjacent_rooms": [{"room_id": 1, "door_id": None}],
                },
            ],
            "doors": [{"id": 10, "is_external": False, "connects_rooms": [1, 2]}],
        }
    ],
}

CREATE_EXAMPLES: dict[str, dict[str, Any]] = {
    "fixture": {
        "summary": "The fixture file's shape",
        "description": "Rooms and doors are objects keyed by id, as in `building_data(1).json`.",
        "value": FIXTURE_SHAPE_EXAMPLE,
    },
    "api": {
        "summary": "The API shape",
        "description": (
            "Rooms and doors are lists. Each room lists its neighbors and the door, if any."
        ),
        "value": API_SHAPE_EXAMPLE,
    },
}

REPLACE_EXAMPLES: dict[str, dict[str, Any]] = {
    key: {**example, "value": {**example["value"], "version": 1}}
    for key, example in CREATE_EXAMPLES.items()
}

DOOR_EXAMPLE: dict[str, Any] = {"id": 99, "room_ids": [1, 3], "version": 1}
