# Design

How the service is put together and why. The [README](../README.md) has the short version.

## Layout

Dependencies point inward. The domain imports neither FastAPI nor SQLAlchemy.

```text
app/main.py                 app and middleware. No migration or seed
app/api/routes/             health, token, buildings, doors
app/api/schemas/            Pydantic models
app/api/openapi.py          error bodies, per-route responses, and examples for the API docs
app/auth/                   password hash, JWT, login check
app/domain/                 Building (aggregate), Floor, Room, Door, drafts
app/services/building_service.py
app/repositories/           Protocols (repository, unit of work) and SQLAlchemy repository
app/db/                     tables, session factory, mappers, unit of work
app/seed/                   JSON fixture and the admin user
app/cli.py                  `init`, `migrate`, `seed` commands, run before the API
alembic/
```

There is one service, `BuildingService`. Each method is one use case and one transaction: open a unit of work, load the building, call a method on the aggregate, save. The service holds no business rule. The rules live on `Building` and `Floor`, so they run in unit tests against an in-memory unit of work (`tests/fakes.py`) with no database.

The router checks shape through Pydantic. The domain checks the rules. Handlers map `NotFound` to `404`, `Conflict` to `409`, and `InvalidBuilding` to `422`. The repository only loads and stores. It raises no HTTP errors and decides nothing.

## Domain

The building is the aggregate. Floors, rooms, and doors are saved and loaded with it. Room and door ids are the integers from the file or the client, and they are unique inside one building. Postgres assigns the building id with `gen_random_uuid()` when the row is inserted, and that id is kept forever. `version` is a bigint, starts at 1, and is returned on every read.

```python
@dataclass(frozen=True)
class Room:  # validates itself on construction
    id: int
    name: str
    category: str


@dataclass(frozen=True)
class Door:
    id: int
    connects_rooms: frozenset[int]  # one room: external. two rooms: internal.
    is_external: bool  # derived from the size of connects_rooms


class Floor:  # invariants checked in __init__ and kept by add_internal_door
    name: str
    level: int
    rooms: Mapping[int, Room]  # read-only view
    doors: Mapping[int, Door]  # read-only view
    # private: one undirected neighbor pair per two rooms, and the door on that pair


class Building:  # aggregate root
    id: UUID
    name: str
    version: int
    created_at: datetime
    archived_at: datetime | None
    floors: tuple[Floor, ...]  # ordered by (level, name)

    def add_door(self, *, expected_version, door_id, room_ids) -> AddDoorOutcome: ...
    def replace(self, *, expected_version, name, floors) -> None: ...
    def archive(self, *, expected_version, now) -> None: ...
    def pull_changes(self) -> list[BuildingChange]: ...
```

A neighbor pair is stored once, as an undirected edge on the floor, and the door on the pair is an attribute of that edge. This is the same shape as the `adjacencies` table. "Room 6 says door 90138 and room 17 says none" cannot be represented, so the domain does not need a check for it. Room-level views are derived: `floor.neighbors_of(6)` returns `[Neighbor(13, None), Neighbor(17, 90138), Neighbor(19, None)]`.

The JSON shape of a neighbor is still an object, with one entry per side:

```json
{ "room_id": 6, "door_id": 90138 }
```

A request lists each pair from both rooms, as the fixture does. `floors_from_draft` (in `app/domain/drafts.py`) is the one place that knows this wire format. It checks that the two copies agree and that every cited door is the door between that pair, then builds the canonical `Floor`. Responses are built from `neighbors_of` and sorted by id.

Doors and neighbors are different links. In the fixture, room 17 (the hallway) has a door to every neighbor:

| Neighbor | Door  |
| -------- | ----- |
| 6        | 90138 |
| 7        | 85912 |
| 13       | 51076 |
| 19       | 86128 |

Pairs `6–13`, `6–19`, and `7–13` are neighbors with no door. Door `127033` is external, connects only room 6, and is never the door of a neighbor pair.

A door's rooms are a `frozenset`, so `[17, 6]` and `[6, 17]` are the same door. A room keeps no door list of its own.

The rules, and where they are enforced:

- `Room` and `Door` check ids, names, and the one-or-two-room count when they are built.
- `Floor` checks that a room is not its own neighbor, that neighbors are on the floor, that a door's rooms exist, that an internal door sits on a neighbor pair, and that a pair has at most one door.
- `Building` checks what spans floors: floor names, room ids, and door ids are unique in the building. `level` may repeat.
- `Building.add_door`, `replace`, and `archive` check `expected_version` and the archive flag first, bump `version`, and record a change (`DoorAdded`, `Replaced`, `Archived`). The repository saves those recorded changes with `save` and does nothing else.

`category` stays a string, so a new category does not need a code change. A floor is identified by its name inside the building, so `V2-A-05` and `V2-B-05` can both sit at level 0. The name is trimmed, and a second floor with the same name is rejected. The API does not have a separate floor id.

`add_door` returns the existing door when the same id and the same two rooms are already saved, before it looks at `version`. Otherwise it checks the version and archive flag, then the rooms, then puts the door on the pair, creating the neighbor pair when the rooms were not neighbors. `replace` builds and checks the new floors first and swaps them in only when every check passes, so a failed check leaves the previous tree in place.

## Persistence and setup

```text
buildings (id)
  floors (building_id, floor_name)
    rooms (building_id, id)
    doors (building_id, id)
  adjacencies (building_id, room_id, neighbour_id)
users (id)
```

**buildings.** `id` UUID primary key, `name`, `version` bigint, `archived_at`, `created_at`, `updated_at`. `id` defaults to `gen_random_uuid()`. `created_at` is `timestamptz not null default now()`. The insert omits both, so Postgres sets them when the row is written. Later writes leave them alone. `buildings_pkey` is the btree index on `id`, so a fetch by id needs no second index. `ix_buildings_active_created` indexes `(created_at, id)` where `archived_at` is null, and that is the list query.

**floors.** Primary key `(building_id, floor_name)`. `level` is an integer and is not part of the key, so two floors in one building can share a level. `building_id` references `buildings.id` and the floor is deleted with the building.

**rooms.** Primary key `(building_id, id)`. `floor_name` references that floor. `name` and `category` are text. `category` holds the label from the fixture (`BEDROOM`, `KITCHEN`, `LIVING_ROOM`, `HALLWAY`). It is not an enum.

**doors.** Primary key `(building_id, id)`. `floor_name` references that floor. `external_room_id` is null for an internal door and, for an external door, references `(building_id, id)` on `rooms`. The response field `is_external` is true when this column is set.

**adjacencies.** Primary key `(building_id, room_id, neighbour_id)`. `door_id` is null when the rooms share a boundary and have no door. `room_id` is the lower room id. Check `ck_adjacencies_room_order` requires `room_id < neighbour_id`. Both room columns reference `rooms`. `door_id` references `doors`.

**users.** `id` UUID primary key, `username` unique, `password_hash`, `created_at`. `created_at` defaults to `now()` the same way. `password_hash` is Argon2id. The password is not a column.

An internal door's rooms are rebuilt from the adjacency row that cites it. An external door uses `external_room_id`. Both directions and the door row commit together.

The API process does not migrate or seed. Setup is a separate command, `python -m app.cli init` (`app/cli.py`), which Compose runs as the one-shot `init` service. The `api` service starts only after `init` exits successfully. `init` waits for Postgres, runs Alembic to `head`, loads the building fixture, then creates the admin user. Every step can be repeated: Alembic skips applied revisions, the building seed takes a transaction-scoped advisory lock, counts `buildings`, and inserts [`building_data(1).json`](<../building_data(1).json>) only when the count is zero, and the admin seed uses its own lock and inserts the user only when that username is missing. `python -m app.cli migrate` and `python -m app.cli seed` run the halves on their own.

Keeping setup out of the web process means a second replica or a rolling restart never races a migration, a failed migration stops the deploy before any new API process takes traffic, and the API can run with a database role that cannot change the schema. The cost is one more step to run when starting without Compose.

Paths come from settings, never from the source tree's location: `BUILDING_DATA_PATH` (the fixture) and `ALEMBIC_CONFIG` (`alembic.ini`, whose `script_location` is relative to the file). The image sets both to absolute paths under `/app`. The seed reads the file through the same model and checks as a client write. A named volume keeps edits across restarts. `docker compose down -v` drops the volume and the next `up` loads the fixture again.

The list query never loads rooms. Replacing a building compares the stored tree with the new one and, in one transaction, inserts, updates, and deletes only the floor, room, door, and adjacency rows that differ, in an order that keeps every foreign key valid. A rename writes the building row only. Adding a door does not rewrite the building. It inserts one door and inserts or updates the one adjacency row.

## Concurrency

Hundreds of calls a minute is a few requests a second. One API process and one Postgres are enough for that rate. Millions of rooms is a data-size problem, which is why reads and door writes stay scoped to one building.

Writes run at read committed. A full-building read is a read-only transaction at repeatable read, so its queries share one snapshot and cannot write. The list and the health check are each one statement. `lock_timeout` and `statement_timeout` are set once per connection, in the connection options, so a request pays no extra round trip for them. A scope that changes the isolation level hands its connection back to the pool at the default level.

Every write locks the building row with `SELECT … FOR UPDATE` when it loads the building, then writes child rows. A request touches one building, so two requests cannot deadlock by locking two parents in opposite orders. `archived_at` comes from the service clock, which is set once per request. `id` is the column default `gen_random_uuid()` on insert. `created_at` is the column default `now()` on insert. `updated_at` is Postgres `now()` on each write.

Inside the locked transaction the write:

1. Locks and loads the building. `404` when the row is missing.
2. Asks the aggregate to make the change. It returns the existing door when this add-door is an exact retry, and raises `409` when `version` does not match or the building is archived. Other rule failures are `404`, `409`, or `422`. Any failure rolls back.
3. Saves the changes the aggregate recorded: the targeted rows for a door, a delete and reinsert for a replace. `version` is written from the aggregate. The row lock already makes the version check final, so there is no second `WHERE version = ?` check.

This covers two clients saving an old tree, an add-door landing in the middle of a replace, two doors on one pair, a GET mixing old floors with new rooms, and an edit queued behind an archive. A unique-key violation is `409`. Any other constraint violation means the domain allowed something the database refuses, so it is logged with the constraint name and returns `500`, not a `409` that blames the client. A lock that is not granted within `LOCK_TIMEOUT`, a statement over `STATEMENT_TIMEOUT`, and a pool with no free connection all return `503` with `Retry-After`. Reads take no row lock, so they keep working while a writer holds the building.

The service is a set of synchronous routes. FastAPI runs them on a thread pool of about 40 threads, and the database pool is 15 connections. The pool is the limit that matters: a thread without a connection waits up to `DB_POOL_TIMEOUT` and then answers `503`. Raise `DB_POOL_SIZE` and `DB_MAX_OVERFLOW` together with the Postgres `max_connections` when running several API processes.

A retried full-tree update returns `409` because the version has moved. The client refetches. Two creates from a double submit insert two buildings.

The list cursor is `(created_at, id)`. `created_at` is set on insert and never changed, so a building created while a client is paging sorts after the cursor. A building archived between pages drops out of the next page.

## Decisions

- **Load the fixture once.** Reloading the JSON on every start would wipe creates, edits, new doors, and archives.
- **Keep neighbors and doors as separate facts.** The fixture has both, and three neighbor pairs have no door.
- **Store each neighbor pair once, on the floor.** The domain uses the same undirected edge as the table, so the two sides of a pair cannot disagree. Per-room neighbor lists are derived for responses.
- **Store one adjacency row per pair.** `room_id` is the lower id and `neighbour_id` is the higher id. The check constraint rejects the reverse row.
- **Put the rules on the aggregate, not the repository.** `Building` decides what a write may do and records what changed. The repository saves it. A service test can run every rule against an in-memory fake.
- **Load the whole building to add a door.** The aggregate checks the rules with the floor in memory. The writes stay targeted: one door row and one adjacency row. For a building too large to load, load only the affected floor.
- **Let the client choose room and door integers.** Postgres assigns the building UUID on insert. The door route includes the building id because those integers repeat across buildings.
- **Key a floor by name inside the building.** `(building_id, floor_name)` is the primary key, so `level` can repeat. A second floor with the same name is `422`. The API has no floor id.
- **Count versions on the building.** `version` starts at 1. A replace, an archive, and a new door each add 1. The client sends the number from its last read. A write from an older copy returns `409`, so it cannot erase a change the writer never saw. An exact retry of a door that is already saved returns the current version and does not add 1.
- **Derive `is_external` from `external_room_id`.** Null means the door is internal and its rooms come from the adjacency row. A room id means the door is external. Requests and responses still use `is_external`.
- **Leave `category` as text on the room.** The fixture values are labels. A new label is another string, so it does not need an enum or a category table.
- **Rely on the primary key to find a building.** `buildings_pkey` covers fetch by id. The list uses `ix_buildings_active_created`.
- **Replace the whole tree on `PUT`, but write only the difference.** The client sends the full tree, so there is no field-by-field merge where links drift. The service stores the result as a row-level diff, and a test checks that replacing a tree gives the same stored rows as creating it.
- **Take the fixture shape as input.** The assignment says the service ingests the JSON file. A client can post the file unchanged.
- **Archive with `archived_at`.** `DELETE` does not remove the row.
- **Lock one building row per write.** A shared repository instance would share one session across requests and create races. The engine pool is the shared resource.
- **Page the building list.** Thousands of buildings must not return every room. The cursor is time plus id, not the UUID alone, so a new row does not appear inside an already-returned range.
- **Generate the admin password when `ADMIN_PASSWORD` is unset.** A fixed default would be a known credential. The database keeps the Argon2id hash. The plaintext is printed once, on the start that creates the user.
- **Leave an existing admin password in place.** A later change to `.env` does not overwrite the hash. `make reset` is what issues a new generated password.
- **Sign a 15-minute JWT in this process.** One service checks `Authorization: Bearer` with `JWT_SECRET`. There is no token table, so a token stays valid until it expires. `GET /health` and `POST /api/token` stay open. A wrong username and a wrong password return the same `401` body.
