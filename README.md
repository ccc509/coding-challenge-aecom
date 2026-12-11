# Building Management API

A Python service that loads a building fixture and then exposes an API for creating, reading, replacing, and archiving buildings, and for adding a door between two rooms.

The fixture is [`building_data(1).json`](building_data(1).json): one building, one floor, five rooms, five doors. Postgres is the source of truth after the first load. Restarting the service does not read the file again.

## What is built

The service is implemented and runs in Docker.

- FastAPI routes for health, building list, fetch, create, full-tree replace, archive, and add-door.
- Domain checks for the neighbor graph, including neighbors with no door and external door `127033`.
- SQLAlchemy repository, Alembic migration, and a one-time seed. Startup migrates, then loads the fixture only when `buildings` is empty.
- Per-request database sessions, a building-row lock, and `version` on every write. A repeated add-door returns the existing door. A stale version returns `409`.
- Keyset paging on the building list. The list does not load rooms.
- OpenAPI docs at `/docs`.

Tests, security, caching, and a read replica are not built yet.

## Running

The [`Makefile`](Makefile) wraps Docker Compose and the local install. Run these from the project root.

| Command | What it does |
|---|---|
| `make up` | `docker compose up --build`. Starts Postgres and the API |
| `make down` | `docker compose down`. Stops the containers and keeps the database volume |
| `make reset` | `docker compose down -v`. Drops the volume so the next start loads the fixture again |
| `make install` | `pip install .` into the active Python environment |

`make up` waits for Postgres, applies migrations, then seeds if the database is empty. The API listens on `http://localhost:8000`. `GET /health` returns `{"status": "ok"}`. Interactive docs are at `http://localhost:8000/docs`.

`make down` keeps buildings, doors, and archives. `make reset` removes them.

## Technologies

| Piece | Choice | Role |
|---|---|---|
| Language | Python 3.12 | Required by the assignment |
| HTTP | FastAPI | Routes, status codes, and OpenAPI from the type hints |
| Request and response shapes | Pydantic | The API contract. This is the Zod equivalent next to Express |
| Persistence | SQLAlchemy 2 | Models, queries, and transactions. This is the Prisma Client equivalent |
| Migrations | Alembic | Schema changes. This is the `prisma migrate` equivalent |
| Driver | psycopg | Postgres connection |
| Database | Postgres | The system of record, run beside the API |
| Packaging | Docker Compose | API and Postgres, with a named volume for the data |

FastAPI is the web framework because the routes are thin, the request bodies are typed, and `/docs` is generated from those types. SQLAlchemy stays behind a repository interface, so the domain does not import it. Postgres is there for transactions, row locks, and constraints. The data file is small. The database earns its place by keeping concurrent edits consistent and by making the stack runnable as two containers.

Flask would be a smaller router with the same pieces assembled by hand. Django would bring a full application stack this service does not need. A process-wide singleton repository is not used. The SQLAlchemy engine is the one shared object per process, and it only owns the connection pool (`pool_size` 5, `max_overflow` 10). Each request gets its own session and its own repository. The session closes in a `finally` block, so a failed request rolls back and releases its locks.

## Layout

Dependencies point inward. The domain imports neither FastAPI nor SQLAlchemy.

```text
app/main.py                 app, engine, startup seed
app/api/routes/             health, buildings, doors
app/api/schemas/            Pydantic models
app/domain/                 Building, Floor, Room, Door
app/services/building_service.py
app/repositories/           Protocol and SQLAlchemy implementation
app/db/                     tables, session factory, mappers
app/seed/loader.py          JSON fixture to a Building
alembic/
```

There is one service, `BuildingService`. The door route calls `add_door` on it. A second service would load the same building and add no rule of its own.

The router checks shape through Pydantic. The domain checks the graph. Handlers map `NotFound` to `404`, `Conflict` to `409`, and `InvalidBuilding` to `422`. The repository does not raise HTTP errors.

## Domain

The building is the aggregate. Floors, rooms, and doors are saved and loaded with it. Room and door ids are the integers from the file or the client, and they are unique inside one building. The building id is a UUID created on insert and kept forever. `version` is a bigint, starts at 1, and is returned on every read.

```python
class Room:
    id: int
    name: str
    category: str
    adjacent_rooms: dict[int, int | None]  # neighbor id -> door id

class Door:
    id: int
    is_external: bool
    connects_rooms: frozenset[int]

class Floor:
    floor_name: str
    level: int
    rooms: dict[int, Room]
    doors: dict[int, Door]

class Building:
    id: UUID
    name: str
    version: int
    archived_at: datetime | None
    floors: list[Floor]
```

`adjacent_rooms` is a dict on the room because the room id is already known. The key is the other room. The value is the door id, or empty when the rooms share a boundary and have no door. A list could store the same neighbor twice. A tuple of both room ids would repeat the room that owns the dict.

The JSON shape of a neighbor is still an object:

```json
{ "room_id": 6, "door_id": 90138 }
```

Responses build that object from the dict and sort lists by id.

Doors and neighbors are different links. In the fixture, room 17 (the hallway) has a door to every neighbor:

| Neighbor | Door |
|---|---|
| 6 | 90138 |
| 7 | 85912 |
| 13 | 51076 |
| 19 | 86128 |

Room 6 stores `{13: None, 17: 90138, 19: None}`. Pairs `6–13`, `6–19`, and `7–13` are neighbors with no door. Door `127033` is external, connects only room 6, and is never stored as a neighbor's door id.

A door's rooms are a `frozenset`, so `[17, 6]` and `[6, 17]` are the same door. The room does not keep a second door list. An internal door is the value in both neighbors' dicts. An external door is a `Door` on the floor.

`validate` walks each floor once:

- Room ids are unique in the building, and door ids are unique in the building.
- Both sides of a pair agree: `rooms[a].adjacent_rooms[b] == rooms[b].adjacent_rooms[a]`.
- The other room is on the same floor. A room is not its own neighbor. A pair appears once.
- A door id points at an internal door whose rooms are exactly that pair.
- An external door connects one room and is not used as a neighbor's door id.
- An internal door's two rooms are adjacent. A neighbor with an empty door id is valid.

`category` stays a string, so a new category does not need a code change. `floor_name` stays, because the fixture has names such as `V2-A-05`. `level` is not unique. A floor's primary key is an internal UUID that the API does not expose.

`add_door` checks the two rooms, then writes both dict entries and one internal door. `replace` builds a new floor graph, validates it, and then swaps it onto the building. A failed check leaves the previous graph in place.

## API

`GET /health` runs `SELECT 1`. It returns `{"status": "ok"}`, or `503` when the database does not answer.

| Method | Path | Behavior |
|---|---|---|
| `GET` | `/api/buildings?limit=50&cursor=` | Active buildings only: `id`, `name`, `version`, `floor_count`, `created_at`, and `next_cursor`. The cursor is `(created_at, id)`. |
| `GET` | `/api/buildings/{building_id}` | The full tree, including an archived building |
| `POST` | `/api/buildings` | Creates a building from `name` and `floors`. `201` with a new UUID and `version: 1` |
| `PUT` | `/api/buildings/{building_id}` | Replaces the tree. The UUID stays. The body includes the `version` last read. Omitted rooms and doors are removed |
| `DELETE` | `/api/buildings/{building_id}` | Sets `archived_at`. The row stays, so a later GET by id still finds it. Requires `version` |
| `POST` | `/api/buildings/{building_id}/doors` | Body `{ "id", "room_ids", "version" }`. The client supplies the integer door id. `201` returns the door and the new version |

Field names follow the fixture: `floor_name`, `adjacent_rooms`, `connects_rooms`, `is_external`, `category`. The seed turns the file's id-keyed objects into lists.

`PUT` is the update verb because the body is the whole tree. Archive is a soft delete: the assignment asks to archive a building, and the list hides archived rows.

The door route sits under the building because room `17` can exist in more than one building. Both rooms must be on the same floor. The new door is internal. External doors arrive through the fixture or a full-tree write. Adding a door also records the neighbor link when it is missing, and fills the door id when the neighbor link is already there with an empty value.

| Situation | Status |
|---|---|
| Unknown building or room | `404` |
| Archived building, stale `version`, duplicate door id, or a second door on the same pair | `409` |
| Broken tree, rooms on different floors, or the same room twice | `422` |
| Building lock not granted within 2 seconds | `503` |

A retry of the same door, same id and same two rooms, returns `200` with that door and the current version. That covers a client whose first success response was lost. The same door id with a different pair stays `409`.

## Persistence and startup

```text
buildings
  floors
    rooms
    doors
  adjacencies   room_id, neighbor_id, door_id
```

- `buildings`: UUID `id`, `name`, `version`, `archived_at`, `created_at`, `updated_at`. Partial index on active rows. Keyset index on `(created_at, id)`.
- `floors`: internal UUID, `building_id`, `level`, `floor_name`. Index on `building_id`.
- `rooms`: primary key `(building_id, id)`.
- `doors`: primary key `(building_id, id)`, plus `is_external` and `external_room_id`.
- `adjacencies`: primary key `(building_id, room_id, neighbor_id)`, `door_id` nullable. One row per direction.

An internal door's rooms are rebuilt from the adjacency rows that cite it. An external door uses `external_room_id`. Both directions and the door row commit together.

Startup runs Alembic, then the seed, then accepts requests. The seed takes a transaction-scoped advisory lock, counts `buildings`, and inserts [`building_data(1).json`](building_data(1).json) only when the count is zero. The path comes from `BUILDING_DATA_PATH`. The seed uses the same `validate` path as a client write. A named volume keeps edits across restarts. `docker compose down -v` drops the volume and the next start loads the fixture again.

The list query never loads rooms. Replacing a building deletes and reinserts its floors, rooms, doors, and adjacencies in one transaction. Adding a door does not rewrite the building. It inserts one door and inserts or updates the two adjacency rows.

## Concurrency

Hundreds of calls a minute is a few requests a second. One API process and one Postgres are enough for that rate. Millions of rooms is a data-size problem, which is why reads and door writes stay scoped to one building.

Writes run at read committed. A full-building read runs at repeatable read, so its queries share one snapshot. The list and the health check are each one statement.

Every write locks in one order: the building row with `SELECT … FOR UPDATE`, then any child rows. A request touches one building, so two requests cannot deadlock by locking two parents in opposite orders. Timestamps come from Postgres `now()`.

Inside the locked transaction the write:

1. Returns `404` when the building row is missing.
2. Returns the existing door when this add-door is an exact retry.
3. Returns `409` when `version` does not match, or when the building is archived.
4. Re-reads the rows it is about to change.
5. Runs the domain check. A failure rolls back.
6. Writes the child rows and increments `version` with `WHERE version = ?`. Zero rows updated is `409`.

This covers two clients saving an old tree, an add-door landing in the middle of a replace, two doors on one pair, a GET mixing old floors with new rooms, and an edit queued behind an archive. Primary keys turn a duplicate room or door id into `409` if the in-memory check is passed twice. A lock that is not granted within 2 seconds returns `503`.

A retried full-tree update returns `409` because the version has moved. The client refetches. Two creates from a double submit insert two buildings.

The list cursor is `(created_at, id)`. `created_at` is set on insert and never changed, so a building created while a client is paging sorts after the cursor. A building archived between pages drops out of the next page.

## Decisions

- **Load the fixture once.** Reloading the JSON on every start would wipe creates, edits, new doors, and archives.
- **Keep neighbors and doors as separate facts.** The fixture has both, and three neighbor pairs have no door.
- **Store the neighbor map on the room.** The key is the other room's id. Both directions are checked by `validate`, and `add_door` writes them together.
- **Let the client choose room and door integers.** The building UUID is the only generated id. The door route includes the building id because those integers repeat across buildings.
- **Replace the whole tree on `PUT`.** A field-by-field merge of two graphs is where the links drift. The UUID and the archive flag stay.
- **Archive with `archived_at`.** `DELETE` does not remove the row.
- **Lock one building row per write.** A shared repository instance would share one session across requests and create races. The engine pool is the shared resource.
- **Page the building list.** Thousands of buildings must not return every room. The cursor is time plus id, not the UUID alone, so a new row does not appear inside an already-returned range.

## Later

Caching, a read replica, security, and tests are the next pass.

Writes stay on the primary when a replica is added. The write response is the copy the client can trust, because a replica can still be on the previous version. A cache is keyed by building id and `version`, and writes are not served from it.

If one building grows to hundreds of thousands of rooms, room reads should be paged by floor. The building lock and the targeted door insert stay. An idempotency key on create is the follow-up for a double submit. Cross-floor doors, a route that creates an external door, and auth are open.

`/docs` is the API reference for the routes above. The test suite will cover the fixture graph, the version conflicts, and the seed running once.
