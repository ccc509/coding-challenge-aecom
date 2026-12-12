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
- Username and password exchanged for a 15-minute bearer token. Building and door routes require it. Health does not.
- Unit tests for the domain graph, tokens, and API helpers, and API tests against Postgres.

Caching and a read replica are not built yet.

## Running

The [`Makefile`](Makefile) wraps Docker Compose and the local install. Run these from the project root.

| Command | What it does |
|---|---|
| `make up` | `docker compose up --build`. Starts Postgres and the API |
| `make down` | `docker compose down`. Stops the containers and keeps the database volume |
| `make reset` | `docker compose down -v`. Drops the volume so the next start loads the fixture again |
| `make install` | `pip install .` into the active Python environment |
| `make test` | Unit tests only (no database) |
| `make test-api` | API tests against Postgres (`buildings_test`) |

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

| Piece | Choice | Role |
|---|---|---|
| Language | Python 3.12 | Required by the assignment |
| HTTP | FastAPI | Routes, status codes, and OpenAPI from the type hints |
| Request and response shapes | Pydantic | The API contract. This is the Zod equivalent next to Express |
| Persistence | SQLAlchemy 2 | Models, queries, and transactions. This is the Prisma Client equivalent |
| Migrations | Alembic | Schema changes. This is the `prisma migrate` equivalent |
| Driver | psycopg | Postgres connection |
| Passwords | Argon2id (`argon2-cffi`) | Hash for the seeded admin. The database stores the hash |
| Tokens | PyJWT | HS256 bearer tokens, checked in this process |
| Database | Postgres | The system of record, run beside the API |
| Packaging | Docker Compose | API and Postgres, with a named volume for the data |

FastAPI is the web framework because the routes are thin, the request bodies are typed, and `/docs` is generated from those types. SQLAlchemy stays behind a repository interface, so the domain does not import it. Postgres is there for transactions, row locks, and constraints. The data file is small. The database earns its place by keeping concurrent edits consistent and by making the stack runnable as two containers.

Flask would be a smaller router with the same pieces assembled by hand. Django would bring a full application stack this service does not need. A process-wide singleton repository is not used. The SQLAlchemy engine is the one shared object per process, and it only owns the connection pool (`pool_size` 5, `max_overflow` 10). Each request gets its own session and its own repository. The session closes in a `finally` block, so a failed request rolls back and releases its locks.

## Layout

Dependencies point inward. The domain imports neither FastAPI nor SQLAlchemy.

```text
app/main.py                 app, engine, startup seed
app/api/routes/             health, token, buildings, doors
app/api/schemas/            Pydantic models
app/auth/                   password hash, JWT, login check
app/domain/                 Building, Floor, Room, Door
app/services/building_service.py
app/repositories/           Protocol and SQLAlchemy implementation
app/db/                     tables, session factory, mappers
app/seed/                   JSON fixture and the admin user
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

- Floor names are unique in the building. `level` may repeat. Room ids and door ids are unique in the building.
- Both sides of a pair agree: `rooms[a].adjacent_rooms[b] == rooms[b].adjacent_rooms[a]`.
- The other room is on the same floor. A room is not its own neighbor. A pair appears once.
- A door id points at an internal door whose rooms are exactly that pair.
- An external door connects one room and is not used as a neighbor's door id.
- An internal door's two rooms are adjacent. A neighbor with an empty door id is valid.

`category` stays a string, so a new category does not need a code change. A floor is identified by its name inside the building, so `V2-A-05` and `V2-B-05` can both sit at level 0. The name is trimmed, and a second floor with the same name is rejected. The API does not have a separate floor id.

`add_door` checks the two rooms, then writes both dict entries and one internal door. `replace` builds a new floor graph, validates it, and then swaps it onto the building. A failed check leaves the previous graph in place.

## API

`GET /health` runs `SELECT 1`. It returns `{"status": "ok"}`, or `503` when the database does not answer. It does not require a token.

Building and door routes require `Authorization: Bearer <token>`. `POST /api/token` does not.

| Method | Path | Behavior |
|---|---|---|
| `POST` | `/api/token` | Body `{ "username", "password" }`. Returns `access_token`, `token_type: "bearer"`, and `expires_in` (900 seconds). |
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
| Broken tree, duplicate floor name, rooms on different floors, or the same room twice | `422` |
| Building lock not granted within 2 seconds | `503` |
| Wrong username or password on `POST /api/token` | `401` |
| Missing, expired, or altered bearer token | `401` |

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

**buildings.** `id` UUID primary key, `name`, `version` bigint, `archived_at`, `created_at`, `updated_at`. `buildings_pkey` is the btree index on `id`, so a fetch by id needs no second index. `ix_buildings_active_created` indexes `(created_at, id)` where `archived_at` is null, and that is the list query.

**floors.** Primary key `(building_id, floor_name)`. `level` is an integer and is not part of the key, so two floors in one building can share a level. `building_id` references `buildings.id` and the floor is deleted with the building.

**rooms.** Primary key `(building_id, id)`. `floor_name` references that floor. `name` and `category` are text. `category` holds the label from the fixture (`BEDROOM`, `KITCHEN`, `LIVING_ROOM`, `HALLWAY`). It is not an enum.

**doors.** Primary key `(building_id, id)`. `floor_name` references that floor. `external_room_id` is null for an internal door and, for an external door, references `(building_id, id)` on `rooms`. The response field `is_external` is true when this column is set.

**adjacencies.** Primary key `(building_id, room_id, neighbour_id)`. `door_id` is null when the rooms share a boundary and have no door. `room_id` is the lower room id. Check `ck_adjacencies_room_order` requires `room_id < neighbour_id`. Both room columns reference `rooms`. `door_id` references `doors`.

**users.** `id` UUID primary key, `username` unique, `password_hash`, `created_at`. `password_hash` is Argon2id. The password is not a column.

An internal door's rooms are rebuilt from the adjacency row that cites it. An external door uses `external_room_id`. Both directions and the door row commit together.

Startup runs Alembic, then the building seed, then the admin user seed, then accepts requests. The building seed takes a transaction-scoped advisory lock, counts `buildings`, and inserts [`building_data(1).json`](building_data(1).json) only when the count is zero. The admin seed uses its own lock and inserts the user only when that username is missing. The path comes from `BUILDING_DATA_PATH`. The seed uses the same `validate` path as a client write. A named volume keeps edits across restarts. `docker compose down -v` drops the volume and the next start loads the fixture again.

The list query never loads rooms. Replacing a building deletes and reinserts its floors, rooms, doors, and adjacencies in one transaction. Adding a door does not rewrite the building. It inserts one door and inserts or updates the one adjacency row.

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
- **Store one adjacency row per pair.** `room_id` is the lower id and `neighbour_id` is the higher id. The check constraint rejects the reverse row. Loading a building fills both rooms' neighbor maps from that row.
- **Let the client choose room and door integers.** The building UUID is the only generated id. The door route includes the building id because those integers repeat across buildings.
- **Key a floor by name inside the building.** `(building_id, floor_name)` is the primary key, so `level` can repeat. A second floor with the same name is `422`. The API has no floor id.
- **Count versions on the building.** `version` starts at 1. A replace, an archive, and a new door each add 1. The client sends the number from its last read. A write from an older copy returns `409`, so it cannot erase a change the writer never saw. An exact retry of a door that is already saved returns the current version and does not add 1.
- **Derive `is_external` from `external_room_id`.** Null means the door is internal and its rooms come from the adjacency row. A room id means the door is external. Requests and responses still use `is_external`.
- **Leave `category` as text on the room.** The fixture values are labels. A new label is another string, so it does not need an enum or a category table.
- **Rely on the primary key to find a building.** `buildings_pkey` covers fetch by id. The list uses `ix_buildings_active_created`.
- **Replace the whole tree on `PUT`.** A field-by-field merge of two graphs is where the links drift. The UUID and the archive flag stay.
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

| Area | What it checks |
|---|---|
| Domain graph | `building_from_draft` / `validate` accept a valid floor (mutual doors, neighbor with no door, external door) and reject blank names, bad ids, duplicates, one-sided links, and broken door references. `plan_add_door` covers create-links, fill-existing, conflict, inconsistent links, missing room, and different floors |
| Fixture loader | [`building_data(1).json`](building_data(1).json) loads, validates, and matches the README graph facts (room 17’s doors, room 6’s null neighbors, external door `127033`) |
| API helpers | Cursor encode/decode; request schema trim and rejects; response sorting; exception handlers map to 404 / 409 / 422 / 503 |
| Service | `get_building` raises `NotFound` when the repository returns `None`; `add_door` forwards arguments |
| Auth | Argon2id verify; generated password when `ADMIN_PASSWORD` is blank; JWT round trip, expiry, wrong secret, tamper, `alg: none`, and a missing `typ` |

### API tests (`make test-api`)

FastAPI `TestClient` against `app.main:app`, marked `integration`. A dedicated database `buildings_test` is created if needed, migrated on session start, and truncated between tests so the one-time lifespan seed does not leak into assertions.

| Area | What it checks |
|---|---|
| Health | `GET /health` returns `200` when Postgres answers, including with no token |
| Auth | Token `200` with `expires_in` 900; unknown user and wrong password share one `401` body; missing, invalid, and expired tokens are `401` on buildings and doors; an existing admin password is not replaced; OpenAPI marks building and door routes and leaves health and token open |
| Buildings | Create `201` with `version: 1`; get full tree; list summaries without rooms; unknown id `404`; invalid tree `422`; replace bumps version; stale version `409`; archive hides from list but get-by-id still works; write on archived `409`; keyset paging with `limit` and `cursor` |
| Doors | Add door `201` and version +1; exact retry `200` without bumping version; unknown room `404`; stale version `409` |

## Future improvements

- **E2E tests** against the full Docker Compose stack (real `api` and `db` containers): health after startup, seeded fixture present, seed does not reload on restart, and a short happy-path create / add-door flow. Keep this suite thin; status-code matrices stay in the API tests above.
- Lock-timeout `503` under a held building row lock.
- Caching and a read replica.
- Login rate limits, a way to cancel a token before it expires, TLS, and an identity provider once more than one person calls the API. A second user needs a check on the building, not only a valid token.
- Writes stay on the primary when a replica is added. The write response is the copy the client can trust, because a replica can still be on the previous version. A cache is keyed by building id and `version`, and writes are not served from it.
- If one building grows to hundreds of thousands of rooms, room reads should be paged by floor. The building lock and the targeted door insert stay.
- An idempotency key on create for double submit. Cross-floor doors and a route that creates an external door.

`/docs` is the API reference for the routes above.
