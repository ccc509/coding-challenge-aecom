# Building Management API

A Python service that loads a building fixture and then exposes an API for creating, reading, replacing, and archiving buildings, and for adding a door between two rooms.

The fixture is [`building_data(1).json`](<building_data(1).json>): one building, one floor, five rooms, five doors. Postgres is the source of truth after the first load. Restarting the service does not read the file again.

## What is built

The service is implemented and runs in Docker.

- FastAPI routes for health, building list, fetch, create, full-tree replace, rename, archive, and add-door.
- Create and replace accept the fixture file as it is, or the list-based API shape.
- Domain checks for the neighbor graph, including neighbors with no door and external door `127033`.
- SQLAlchemy repository, Alembic migration, and a one-time seed. Startup migrates, then loads the fixture only when `buildings` is empty.
- Per-request database sessions, a building-row lock, and `version` on every write. A repeated add-door returns the existing door. A stale version returns `409`.
- Keyset paging on the building list. The list does not load rooms.
- OpenAPI docs at `/docs`.
- Username and password exchanged for a 15-minute bearer token. Building and door routes require it. Health does not.
- Unit tests for the domain graph, tokens, and API helpers, and API tests against Postgres.

Caching and a read replica are not built yet.

## Running

The [`Makefile`](Makefile) wraps Docker Compose and the local install. Run these from the project root.

| Command         | What it does                                                                         |
| --------------- | ------------------------------------------------------------------------------------ |
| `make up`       | `docker compose up --build`. Starts Postgres and the API                             |
| `make down`     | `docker compose down`. Stops the containers and keeps the database volume            |
| `make reset`    | `docker compose down -v`. Drops the volume so the next start loads the fixture again |
| `make install`  | `pip install .` into the active Python environment                                   |
| `make test`     | Unit tests only (no database)                                                        |
| `make test-api` | API tests against Postgres (`buildings_test`)                                        |

Copy [`.env.example`](.env.example) to `.env` before the first start:

```bash
cp .env.example .env
```

`.env` is gitignored. Compose reads it and passes the variables into the API container. The image does not contain `.env`.

Open `.env` and set `JWT_SECRET` to at least 32 characters. Generate one with:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

`ADMIN_USERNAME` is `admin`. Leave `ADMIN_PASSWORD` unset so the API generates the password. Set `ADMIN_PASSWORD` in `.env` before the first start to choose the password instead.

If `.env` is missing, `make up` writes one with `ADMIN_USERNAME=admin` and a random `JWT_SECRET`. The copy above is the file to edit.

The API listens on `http://localhost:8000`. Startup waits for Postgres, applies migrations, loads the building fixture when `buildings` is empty, then seeds the admin user. `GET /health` returns `{"status": "ok"}`. Interactive docs are at `http://localhost:8000/docs`.

When `ADMIN_PASSWORD` is unset, the first start generates a password, stores only the Argon2id hash, and prints the password once. Read it from the API log:

```bash
docker compose logs api
```

```text
generated admin password for admin: <password> (shown once; stored only as a hash)
```

A later start does not print it and does not change the hash. The plaintext is not stored. Restarting after an edit to `.env` does not replace a password that is already in the database. To generate a new one, leave `ADMIN_PASSWORD` unset, run `make reset`, then `make up`, and read the log again. `make reset` drops the volume. To choose the password, set `ADMIN_PASSWORD`, then run `make reset` and `make up`.

Send that password to `POST /api/token` as `{"username": "admin", "password": "<password>"}`. Put the returned `access_token` on building and door calls as `Authorization: Bearer <access_token>`.

`make down` keeps buildings, doors, archives, and the admin user. `make reset` removes them.

For tests, install the package with the dev extra in a Python 3.12 environment: `pip install -e ".[dev]"`. API tests need Postgres reachable on `localhost:5432` (for example `docker compose up -d db`). They use a separate database named `buildings_test` and skip with a clear message if Postgres is down.

## Technologies

| Piece                       | Choice                   | Role                                                                    |
| --------------------------- | ------------------------ | ----------------------------------------------------------------------- |
| Language                    | Python 3.12              | Required by the assignment                                              |
| HTTP                        | FastAPI                  | Routes, status codes, and OpenAPI from the type hints                   |
| Request and response shapes | Pydantic                 | The API contract. This is the Zod equivalent next to Express            |
| Persistence                 | SQLAlchemy 2             | Models, queries, and transactions. This is the Prisma Client equivalent |
| Migrations                  | Alembic                  | Schema changes. This is the `prisma migrate` equivalent                 |
| Driver                      | psycopg                  | Postgres connection                                                     |
| Passwords                   | Argon2id (`argon2-cffi`) | Hash for the seeded admin. The database stores the hash                 |
| Tokens                      | PyJWT                    | HS256 bearer tokens, checked in this process                            |
| Database                    | Postgres                 | The system of record, run beside the API                                |
| Packaging                   | Docker Compose           | API and Postgres, with a named volume for the data                      |

FastAPI is the web framework because the routes are thin, the request bodies are typed, and `/docs` is generated from those types. SQLAlchemy stays behind a repository interface, so the domain does not import it. Postgres is there for transactions, row locks, and constraints. The data file is small. The database earns its place by keeping concurrent edits consistent and by making the stack runnable as two containers.

Flask would be a smaller router with the same pieces assembled by hand. Django would bring a full application stack this service does not need. A process-wide singleton repository is not used. The SQLAlchemy engine is the one shared object per process, and it only owns the connection pool (`pool_size` 5, `max_overflow` 10). Each request gets its own session and its own repository. The session closes in a `finally` block, so a failed request rolls back and releases its locks.

## Layout

Dependencies point inward. The domain imports neither FastAPI nor SQLAlchemy.

```text
app/main.py                 app, engine, startup seed
app/api/routes/             health, token, buildings, doors
app/api/schemas/            Pydantic models
app/auth/                   password hash, JWT, login check
app/domain/                 Building (aggregate), Floor, Room, Door, drafts
app/services/building_service.py
app/repositories/           Protocols (repository, unit of work) and SQLAlchemy repository
app/db/                     tables, session factory, mappers, unit of work
app/seed/                   JSON fixture and the admin user
alembic/
```

There is one service, `BuildingService`. Each method is one use case and one transaction: open a unit of work, load the building, call a method on the aggregate, save. The service holds no business rule. The rules live on `Building` and `Floor`, so they run in unit tests against an in-memory unit of work (`tests/fakes.py`) with no database.

The router checks shape through Pydantic. The domain checks the rules. Handlers map `NotFound` to `404`, `Conflict` to `409`, and `InvalidBuilding` to `422`. The repository only loads and stores. It raises no HTTP errors and decides nothing.

## Domain

The building is the aggregate. Floors, rooms, and doors are saved and loaded with it. Room and door ids are the integers from the file or the client, and they are unique inside one building. Postgres assigns the building id with `gen_random_uuid()` when the row is inserted, and that id is kept forever. `version` is a bigint, starts at 1, and is returned on every read.

```python
@dataclass(frozen=True)
class Room:                        # validates itself on construction
    id: int
    name: str
    category: str

@dataclass(frozen=True)
class Door:
    id: int
    connects_rooms: frozenset[int]  # one room: external. two rooms: internal.
    is_external: bool               # derived from the size of connects_rooms

class Floor:                       # invariants checked in __init__ and kept by add_internal_door
    name: str
    level: int
    rooms: Mapping[int, Room]       # read-only view
    doors: Mapping[int, Door]       # read-only view
    # private: one undirected neighbor pair per two rooms, and the door on that pair

class Building:                    # aggregate root
    id: UUID
    name: str
    version: int
    created_at: datetime
    archived_at: datetime | None
    floors: tuple[Floor, ...]       # ordered by (level, name)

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

## API

`GET /health` runs `SELECT 1`. It returns `{"status": "ok"}`, or `503` when the database does not answer. It does not require a token.

Building and door routes require `Authorization: Bearer <token>`. `POST /api/token` does not.

| Method   | Path                                 | Behavior                                                                                                                          |
| -------- | ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| `POST`   | `/api/token`                         | Body `{ "username", "password" }`. Returns `access_token`, `token_type: "bearer"`, and `expires_in` (900 seconds).                |
| `GET`    | `/api/buildings?limit=50&cursor=`    | Active buildings only: `id`, `name`, `version`, `floor_count`, `created_at`, and `next_cursor`. The cursor is `(created_at, id)`. |
| `GET`    | `/api/buildings/{building_id}`       | The full tree, including an archived building                                                                                     |
| `POST`   | `/api/buildings`                     | Creates a building from `name` and `floors`, in the API shape or the fixture shape. `201` with a new UUID and `version: 1`        |
| `PUT`    | `/api/buildings/{building_id}`       | Replaces the tree, in either shape. The UUID stays. The body includes the `version` last read. Omitted rooms and doors are removed |
| `PATCH`  | `/api/buildings/{building_id}`       | Body `{ "name", "version" }`. Renames the building and bumps `version`. The tree is not touched                                   |
| `DELETE` | `/api/buildings/{building_id}`       | Sets `archived_at`. The row stays, so a later GET by id still finds it. Requires `version`                                        |
| `POST`   | `/api/buildings/{building_id}/doors` | Body `{ "id", "room_ids", "version" }`. The client supplies the integer door id. `201` returns the door and the new version       |

Field names follow the fixture: `floor_name`, `adjacent_rooms`, `connects_rooms`, `is_external`, `category`. Create and replace take either of two body shapes. The shape is chosen from the data: a floor whose `rooms` is an object means the fixture shape.

| | API shape (responses use it) | Fixture shape (`building_data(1).json`) |
| --- | --- | --- |
| `rooms`, `doors` | lists | objects keyed by id. A key must equal the id inside |
| Room `adjacent_rooms` | `[{ "room_id", "door_id" }]` | `[6, 7]`. The door is the internal door between the two rooms |
| Room `doors` | not present | optional. When present it must match the floor's doors that touch the room |
| Ids | integers | integers, or digit strings such as `"51076"` |

Both shapes are turned into the same drafts and go through the same checks, so a bad request fails with `422` against the shape that was sent. The seed reads the file through the fixture model, so the seed and `POST /api/buildings` are one path. Responses always use the API shape.

`PUT` is the update verb because the body is the whole tree. `PATCH` changes the name alone, so a rename does not resend the tree. Archive is a soft delete: the assignment asks to archive a building, and the list hides archived rows.

The door route sits under the building because room `17` can exist in more than one building. Both rooms must be on the same floor. The new door is internal. External doors arrive through the fixture or a full-tree write. Adding a door also records the neighbor link when it is missing, and fills the door id when the neighbor link is already there with an empty value.

| Situation                                                                                | Status |
| ---------------------------------------------------------------------------------------- | ------ |
| Unknown building or room                                                                 | `404`  |
| Archived building, stale `version`, duplicate door id, or a second door on the same pair | `409`  |
| Broken tree, duplicate floor name, rooms on different floors, or the same room twice     | `422`  |
| Building lock not granted within 2 seconds                                               | `503`  |
| Wrong username or password on `POST /api/token`                                          | `401`  |
| Missing, expired, or altered bearer token                                                | `401`  |

A retry of the same door, same id and same two rooms, returns `200` with that door and the current version. That covers a client whose first success response was lost. The same door id with a different pair stays `409`.

## Persistence and startup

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

Startup runs Alembic, then the building seed, then the admin user seed, then accepts requests. The building seed takes a transaction-scoped advisory lock, counts `buildings`, and inserts [`building_data(1).json`](<building_data(1).json>) only when the count is zero. The admin seed uses its own lock and inserts the user only when that username is missing. The path comes from `BUILDING_DATA_PATH`. The seed reads the file through the same model and checks as a client write. A named volume keeps edits across restarts. `docker compose down -v` drops the volume and the next start loads the fixture again.

The list query never loads rooms. Replacing a building compares the stored tree with the new one and, in one transaction, inserts, updates, and deletes only the floor, room, door, and adjacency rows that differ, in an order that keeps every foreign key valid. A rename writes the building row only. Adding a door does not rewrite the building. It inserts one door and inserts or updates the one adjacency row.

## Concurrency

Hundreds of calls a minute is a few requests a second. One API process and one Postgres are enough for that rate. Millions of rooms is a data-size problem, which is why reads and door writes stay scoped to one building.

Writes run at read committed. A full-building read runs at repeatable read, so its queries share one snapshot. The list and the health check are each one statement.

Every write locks the building row with `SELECT … FOR UPDATE` when it loads the building, then writes child rows. A request touches one building, so two requests cannot deadlock by locking two parents in opposite orders. `archived_at` comes from the service clock, which is set once per request. `id` is the column default `gen_random_uuid()` on insert. `created_at` is the column default `now()` on insert. `updated_at` is Postgres `now()` on each write.

Inside the locked transaction the write:

1. Locks and loads the building. `404` when the row is missing.
2. Asks the aggregate to make the change. It returns the existing door when this add-door is an exact retry, and raises `409` when `version` does not match or the building is archived. Other rule failures are `404`, `409`, or `422`. Any failure rolls back.
3. Saves the changes the aggregate recorded: the targeted rows for a door, a delete and reinsert for a replace. `version` is written from the aggregate. The row lock already makes the version check final, so there is no second `WHERE version = ?` check.

This covers two clients saving an old tree, an add-door landing in the middle of a replace, two doors on one pair, a GET mixing old floors with new rooms, and an edit queued behind an archive. Primary keys turn a duplicate room or door id into `409` if two requests ever pass the in-memory check. A lock that is not granted within 2 seconds returns `503`.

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

## Tests

pytest drives both suites. Unit tests stay in-process. API tests hit the real FastAPI app and Postgres.

### Unit tests (`make test`)

No database. Coverage lives under `tests/domain/`, `tests/seed/`, `tests/api/`, `tests/auth/`, and `tests/services/`.

| Area           | What it checks                                                                                                                                                                                                                                                                                                              |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Domain         | `Room`, `Door`, `Floor`, and `Building` reject bad ids, blank names, duplicates, self neighbors, doors off a neighbor pair, and a second door on a pair. `Building.add_door` / `replace` / `archive`: version and archive checks, idempotent door retry, no change on failure, recorded changes. `floors_from_draft` accepts a valid floor and rejects one-sided links, disagreeing doors, and broken door references |
| Fixture loader | [`building_data(1).json`](<building_data(1).json>) loads through the fixture model, validates, and matches the README graph facts (room 17’s doors, room 6’s null neighbors, external door `127033`)                                                                                                                                                  |
| API helpers    | Cursor encode/decode; request schema trim and rejects; response sorting; exception handlers map to 404 / 409 / 422 / 503                                                                                                                                                                                                    |
| Service        | Every use case against an in-memory unit of work: lock only on writes, save only when something changed, `404` / `409` / `422` paths, and the clock and id supplied by the service |
| Auth           | Argon2id verify; generated password when `ADMIN_PASSWORD` is blank; JWT round trip, expiry, wrong secret, tamper, `alg: none`, and a missing `typ`                                                                                                                                                                          |

### API tests (`make test-api`)

FastAPI `TestClient` against `app.main:app`, marked `integration`. A dedicated database `buildings_test` is created if needed, migrated on session start, and truncated between tests so the one-time lifespan seed does not leak into assertions.

| Area      | What it checks                                                                                                                                                                                                                                                                      |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Health    | `GET /health` returns `200` when Postgres answers, including with no token                                                                                                                                                                                                          |
| Auth      | Token `200` with `expires_in` 900; unknown user and wrong password share one `401` body; missing, invalid, and expired tokens are `401` on buildings and doors; an existing admin password is not replaced; OpenAPI marks building and door routes and leaves health and token open |
| Buildings | Create `201` with `version: 1`; get full tree; list summaries without rooms; unknown id `404`; invalid tree `422`; replace bumps version; stale version `409`; archive hides from list but get-by-id still works; write on archived `409`; keyset paging with `limit` and `cursor`  |
| Doors     | Add door `201` and version +1; exact retry `200` without bumping version; unknown room `404`; stale version `409`                                                                                                                                                                   |
| Fixture shape | The fixture file posts unchanged and stores the same tree as its API-shape copy; it replaces a building; the room `doors` list is optional; mismatched keys, door lists, and neighbors, and a second door on one pair, are `422`; errors are reported against the fixture shape |
| Rename    | `PATCH` changes the name and version and leaves the tree; stale version and archived building are `409`; blank name `422`; unknown building `404` |
| Replace diff | Eight replacements (rename, drop and add rooms, doors, and floors, move a room between floors, swap doors, move an external door, no change) each store the same tree as a fresh create. An unchanged room and its adjacency rows are not rewritten |

## Future improvements

- **E2E tests** against the full Docker Compose stack (real `api` and `db` containers): health after startup, seeded fixture present, seed does not reload on restart, and a short happy-path create / add-door flow. Keep this suite thin; status-code matrices stay in the API tests above.
- Lock-timeout `503` under a held building row lock.
- Caching and a read replica.
- **Read production secrets from a secret manager.** The platform injects `DATABASE_URL`, `JWT_SECRET`, and `ADMIN_PASSWORD` when the process starts. Host, port, database name, pool size, and the timeouts stay in deploy config. This service keeps reading the environment. A production deploy omits the `buildings:buildings` default on `Settings.database_url`, so startup fails when that secret is missing. Short-lived database credentials (Vault database secrets, RDS IAM auth, or Cloud SQL IAM) supply the password in the URL when the platform can issue them. The local Compose password and the fixed secrets in the API tests stay as they are.
- Login rate limits, a way to cancel a token before it expires, TLS, and an identity provider once more than one person calls the API. A second user needs a check on the building, not only a valid token.
- Writes stay on the primary when a replica is added. The write response is the copy the client can trust, because a replica can still be on the previous version. A cache is keyed by building id and `version`, and writes are not served from it.
- If one building grows to hundreds of thousands of rooms, room reads should be paged by floor. The building lock and the targeted door insert stay.
- An idempotency key on create for double submit. Cross-floor doors and a route that creates an external door.

`/docs` is the API reference for the routes above.
