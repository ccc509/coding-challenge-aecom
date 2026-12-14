# Building Management API

A Python service that loads a building fixture and exposes an API to create, read, replace, rename, and archive buildings, and to add a door between two rooms. FastAPI, SQLAlchemy, Postgres, Docker Compose.

The fixture is [`building_data(1).json`](<building_data(1).json>): one building, one floor, five rooms, five doors. The service loads it once, on the first start. After that, Postgres is the source of truth and a restart does not read the file again.

· [Quickstart](#quickstart)
· [Configuration](#configuration)
· [API](#api)
· [Tech stack](#tech-stack-and-why)
· [Design](#design)
· [Robustness](#robustness)
· [Performance](#performance-and-load-shedding)
· [Tests](#tests-coverage-and-ci)
· [Limitations](#limitations-and-what-i-would-do-next)

## Quickstart

You need Docker with Compose. Nothing else.

```bash
make up
```

The first run writes a `.env` with a random `JWT_SECRET`, builds the image, starts Postgres, runs the one-time setup (migrations, the fixture, the admin user), and then starts the API on <http://localhost:8000>. Leave it running and open a second terminal.

**1. Get the password.** The admin password is generated on the first start and printed once in the setup log. Look for the line `generated admin password for admin: ...` in the terminal where you ran `make up`, or run:

```bash
docker compose logs init | grep "admin password"
```

To choose the password yourself, set `ADMIN_PASSWORD` in `.env` before the first start (see [`.env.example`](.env.example)). Only a hash is stored, so a lost generated password cannot be recovered. Run `make reset` to start over with a new one.

**2. Get a token.** Send the username and password to `POST /api/token`:

```bash
curl -s localhost:8000/api/token -H 'Content-Type: application/json' \
  -d '{"username": "admin", "password": "<the password>"}'
```

The response holds an `access_token`.

**3. Use the token.** Send it as `Authorization: Bearer <access_token>` on every request under `/api/buildings`. `GET /health` and `POST /api/token` need no token.

**Postman is the easiest way to try the API.** Import <http://localhost:8000/openapi.json> (Import, then Link) to get every route with example bodies. Call `POST /api/token`, then put the token in the collection's Authorization tab (type Bearer Token). Swagger UI at <http://localhost:8000/docs> works the same way: Authorize, then try each route.

A good first walk-through:

1. `GET /api/buildings` lists the seeded building. Copy its `id`.
2. `GET /api/buildings/{id}` returns the whole tree and its `version`.
3. `POST /api/buildings/{id}/doors` with `{"id": 99001, "room_ids": [6, 13], "version": 1}` adds a door between two neighbors that had none. The building is now at version 2.
4. `PATCH /api/buildings/{id}` with `{"name": "Renamed", "version": 1}` is refused with `409`, because the version is stale. With `"version": 2` it succeeds.
5. `POST /api/buildings` with the contents of [`building_data(1).json`](<building_data(1).json>) creates a second building from the fixture, unchanged.
6. `DELETE /api/buildings/{id}` with `{"version": 3}` archives the first one. It leaves the list, and `GET` by id still finds it.

`scripts/smoke.sh` runs a similar sequence and checks each status code (`make smoke`).

| Command                        | What it does                                                                            |
| ------------------------------ | --------------------------------------------------------------------------------------- |
| `make up`                      | Build and start Postgres, the setup step, and the API                                   |
| `make down`                    | Stop the containers and keep the data                                                   |
| `make reset`                   | Stop and delete the data. The next `make up` loads the fixture and a new admin password |
| `make test`                    | Unit tests. No database                                                                 |
| `make test-api`                | API tests. Need Postgres: `docker compose up -d db`                                     |
| `make coverage`                | Both suites with a coverage report (terminal, `htmlcov/index.html`, `coverage.xml`)     |
| `make lint` / `make typecheck` | `ruff check`, `ruff format --check`, and `mypy`                                         |
| `make smoke`                   | End-to-end run against the running stack                                                |
| `make loadtest`                | Load test against the running stack (see [Performance](#performance-and-load-shedding)) |
| `make lock`                    | Regenerate `requirements*.txt` after editing dependencies (needs `uv`)                  |

For development, `make install-dev` installs the pinned dependencies into a Python 3.12 environment.

## Configuration

Everything is an environment variable. Compose reads `.env` and passes them to the containers. `JWT_SECRET` is the only one you must provide, and `make up` writes it for you. The rest have working defaults.

| Variable                                               | Default                      | Meaning                                                                 |
| ------------------------------------------------------ | ---------------------------- | ----------------------------------------------------------------------- |
| `JWT_SECRET`                                           | none, required               | At least 32 characters. `make up` writes one                            |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD`                    | `admin` / generated          | The admin user, created once. Leave the password unset to generate it   |
| `ACCESS_TOKEN_TTL_SECONDS`                             | `900`                        | Token lifetime                                                          |
| `LOCK_TIMEOUT` / `STATEMENT_TIMEOUT`                   | `2s` / `10s`                 | Postgres limits per connection. A number with `ms`, `s`, or `min`       |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_POOL_TIMEOUT` | `5` / `10` / `5`             | Connections per process, and seconds to wait for one                    |
| `MAX_IN_FLIGHT_REQUESTS`                               | `15`                         | Requests one process works on at once. The next gets `503`              |
| `MAX_BODY_BYTES`                                       | `10000000`                   | Largest request body                                                    |
| `WEB_CONCURRENCY`                                      | `1`                          | API processes. Each has its own pool and its own in-flight limit        |
| `DATABASE_URL`, `BUILDING_DATA_PATH`, `ALEMBIC_CONFIG` | set by Compose and the image | Paths are used as given: absolute, or relative to the working directory |

## API

`GET /health` and `POST /api/token` are open. Everything under `/api/buildings` needs `Authorization: Bearer <token>`. The generated reference is at `/docs` (Swagger UI) and `/openapi.json`. Each route there lists the statuses it can return and has an example body for each body shape.

| Method   | Path                              | Behavior                                                                                                                 |
| -------- | --------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `GET`    | `/health`                         | `{"status": "ok"}`, or `503` when the database does not answer. Runs `SELECT 1`                                          |
| `POST`   | `/api/token`                      | Body `{ "username", "password" }`. Returns `access_token`, `token_type: "bearer"`, `expires_in` (900)                    |
| `GET`    | `/api/buildings?limit=50&cursor=` | Active buildings: `id`, `name`, `version`, `floor_count`, `created_at`, `next_cursor`. No rooms. `limit` is 1 to 100     |
| `GET`    | `/api/buildings/{id}`             | The full tree, archived buildings included                                                                               |
| `POST`   | `/api/buildings`                  | Creates a building from `name` and `floors`, in either body shape. `201` with a new UUID and `version: 1`                |
| `PUT`    | `/api/buildings/{id}`             | Replaces the tree, in either shape. The UUID stays. Omitted rooms and doors are removed. Needs `version`                 |
| `PATCH`  | `/api/buildings/{id}`             | Body `{ "name", "version" }`. Renames and bumps `version`. The tree is not touched                                       |
| `DELETE` | `/api/buildings/{id}`             | Archives: sets `archived_at`. The row stays, so GET by id still finds it. Needs `version`                                |
| `POST`   | `/api/buildings/{id}/doors`       | Body `{ "id", "room_ids", "version" }`. The client picks the integer door id. `201` returns the door and the new version |

**Versions.** A building has a `version`, starting at 1. Every write bumps it and must send the version the client last read. A stale one is `409`, so nobody overwrites a change they have not seen.

**Two body shapes.** Create and replace accept the fixture's own shape or a list-based API shape, chosen from the data (a floor whose `rooms` is an object means the fixture shape). Responses always use the API shape. Both go through the same checks, and a bad request fails with `422` against the shape that was sent. The seed reads the file through the same model, so the seed and `POST /api/buildings` are one path.

|                       | API shape                    | Fixture shape (`building_data(1).json`)                                                                  |
| --------------------- | ---------------------------- | -------------------------------------------------------------------------------------------------------- |
| `rooms`, `doors`      | lists                        | objects keyed by id. A key must equal the id inside                                                      |
| Room `adjacent_rooms` | `[{ "room_id", "door_id" }]` | `[6, 7]`. The door is the internal door between the two rooms                                            |
| Room `doors`          | not present                  | optional. When present it must match the floor's doors that touch the room                               |
| Ids                   | integers                     | integers. Digit strings such as `"51076"` are accepted too, as the fixture writes room door ids that way |

Field names follow the fixture: `floor_name`, `adjacent_rooms`, `connects_rooms`, `is_external`, `category`.

**Why these verbs.** `PUT` takes the whole tree, so there is no field-by-field merge where links drift. The service still writes only the rows that differ. `PATCH` renames without resending the tree. Archiving is a soft delete, as the assignment asks. The door route sits under the building because room ids repeat across buildings.

**Doors.** Both rooms must be on the same floor. The new door is internal. Adding it also creates the neighbor link when the rooms were not neighbors. External doors arrive through the fixture or a full-tree write. Retrying the same door (same id, same two rooms) returns `200` with that door and the current version, so a client whose success response was lost can retry. The same id with a different pair is `409`.

| Situation                                                                                                                                                                                                 | Status |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| Missing, expired, or altered token. Wrong username or password (the same body for both)                                                                                                                   | `401`  |
| Unknown building or room                                                                                                                                                                                  | `404`  |
| Archived building, stale `version`, duplicate door id, or a second door on one pair                                                                                                                       | `409`  |
| Broken tree, duplicate floor name, rooms on different floors, same room twice, or a value over the limits below                                                                                           | `422`  |
| Request body over `MAX_BODY_BYTES`                                                                                                                                                                        | `413`  |
| Over `MAX_IN_FLIGHT_REQUESTS`, a lock not granted within `LOCK_TIMEOUT`, a statement over `STATEMENT_TIMEOUT`, or no connection within `DB_POOL_TIMEOUT`. Sends `Retry-After: 1`, and nothing was changed | `503`  |

**Limits.** The domain, the request schemas, and the database columns share one set (`app/domain/limits.py`), so an oversized value is a `422` and never a database error.

| Value                                                           | Limit                                                                                                     |
| --------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| Room, door, and neighbor ids                                    | 1 to 2,147,483,647 (32-bit, as in the database)                                                           |
| `level`                                                         | 32-bit integer                                                                                            |
| `version`                                                       | 1 to 9,223,372,036,854,775,807 (bigint)                                                                   |
| Building, floor, and room names; room category                  | 200; 100 characters, after trimming                                                                       |
| Floors per building; rooms, doors per floor; neighbors per room | 1,000; 50,000; 100,000; 1,000                                                                             |
| Request body                                                    | 10 MB. A declared length is rejected before the body is read, and a chunked body is stopped as it is read |

## Tech stack and why

| Piece       | Choice                 | Why                                                                          |
| ----------- | ---------------------- | ---------------------------------------------------------------------------- |
| Web         | FastAPI + Pydantic     | Typed request bodies are the contract, and `/docs` comes from the same types |
| Persistence | SQLAlchemy 2 + Alembic | Explicit control over locks and row-level writes, and versioned migrations   |
| Database    | Postgres 16            | Transactions, row locks, and constraints keep concurrent edits consistent    |
| Auth        | Argon2id + PyJWT       | Hashed admin password, short-lived signed token checked in-process           |
| Packaging   | Docker Compose         | One command runs the API, setup, and the database                            |
| Tests       | pytest, ruff, mypy     | Unit tests need no database, and API tests run against a real Postgres       |

Python was required. FastAPI over Flask because validation and API docs would otherwise be hand-assembled. Over Django because this service needs no admin, templates, or ORM-owned schema. The data set is tiny, so the database is not there for volume. It is there because two clients editing one building must not corrupt it, and row locks and constraints do that better than application code.

## Design

### Layers

Dependencies point inward. The domain imports neither FastAPI nor SQLAlchemy.

```text
routes (FastAPI) -> BuildingService -> Building aggregate (pure Python)
                          |
              UnitOfWork / Repository protocols -> SQLAlchemy -> Postgres
```

```text
app/api/             routes, Pydantic schemas, error handlers, middleware, OpenAPI text
app/services/        BuildingService: one method per use case, one transaction each
app/domain/          Building (aggregate), Floor, Room, Door, drafts (wire format), limits
app/repositories/    The repository interface the service depends on (a Protocol)
app/db/              everything SQLAlchemy: tables, sessions, mappers, the repository, unit of work, migrations runner
app/auth/            password hash, JWT, login check
app/seed/            the fixture and the admin user
app/cli.py           `init`, `migrate`, `seed`: run before the API
```

The service holds no business rule. A method opens a unit of work, loads the building, calls the aggregate, and saves. The rules live on `Building` and `Floor`, so they run in unit tests against an in-memory unit of work (`tests/fakes.py`) with no database. The router checks shape through Pydantic and the domain checks the rules. Handlers map `NotFound` to `404`, `Conflict` to `409`, `InvalidBuilding` to `422`. The repository only loads and stores. It raises no HTTP errors and decides nothing.

### Domain

`Building` is the aggregate root. Floors, rooms, and doors are saved and loaded with it. Room and door ids are the integers from the file or the client and are unique inside one building. Postgres assigns the building UUID on insert and it never changes.

```text
Room(id, name, category)                    frozen, validates itself
Door(id, connects_rooms: frozenset[int])    one room: external. two rooms: internal
Floor(name, level, rooms, doors)            read-only views, invariants hold after every change
Building(id, name, version, created_at, archived_at, floors)
    add_door(expected_version, door_id, room_ids) -> AddDoorOutcome
    replace(expected_version, name, floors)
    archive(expected_version, now)
    pull_changes() -> list[BuildingChange]  what the repository must save
```

**A neighbor pair is stored once.** The fixture lists each pair from both rooms, so the two copies could disagree ("room 6 says door 90138, room 17 says none"). The domain keeps one undirected edge per pair with the door as its attribute, the same shape as the `adjacencies` table, so that state cannot be represented. Room-level views are derived: `floor.neighbors_of(6)` gives `[Neighbor(13, None), Neighbor(17, 90138), Neighbor(19, None)]`. `floors_from_draft` (`app/domain/drafts.py`) is the one place that knows the wire format. It checks that both copies agree and that every cited door is the door between that pair.

**Neighbors and doors are different facts.** In the fixture, hallway 17 has a door to each of 6, 7, 13, and 19. Pairs `6–13`, `6–19`, and `7–13` are neighbors with no door. Door `127033` is external and joins only room 6. A door's rooms are a `frozenset`, so `[17, 6]` and `[6, 17]` are the same door, and a room keeps no door list of its own.

**Where each rule lives:**

- `Room` and `Door` check ids, names, and the one-or-two-room count when built.
- `Floor` checks that a room is not its own neighbor, neighbors and door rooms exist on the floor, an internal door sits on a neighbor pair, and a pair has at most one door.
- `Building` checks what spans floors: floor names, room ids, and door ids are unique in the building. `level` may repeat, because a floor is identified by its name (`V2-A-05` and `V2-B-05` can both be level 0).
- `add_door`, `replace`, and `archive` check `expected_version` and the archive flag, bump `version`, and record a change. `replace` builds and checks the new floors first and swaps them in only if every check passes. `add_door` returns the existing door for an exact retry before it looks at `version`.

`category` stays a string, so a new category needs no code change.

### Persistence and setup

```text
buildings (id)
  floors (building_id, floor_name)
    rooms (building_id, id)
    doors (building_id, id)
  adjacencies (building_id, room_id, neighbour_id)
users (id)
```

| Table         | Notes                                                                                                                                                                                                                                             |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `buildings`   | `id` uuid default `gen_random_uuid()`, `name`, `version` bigint, `archived_at`, `created_at` default `now()`, `updated_at`. The primary key serves fetch by id. A partial index on `(created_at, id)` where `archived_at` is null serves the list |
| `floors`      | `level` is not part of the key, so floors can share a level. Deleted with the building                                                                                                                                                            |
| `rooms`       | `name` and `category` are text. `category` is not an enum                                                                                                                                                                                         |
| `doors`       | `external_room_id` is null for an internal door and a room for an external one. `is_external` is derived from it. An internal door's rooms come from the adjacency row that cites it                                                              |
| `adjacencies` | One row per pair. `room_id < neighbour_id` is a check constraint, so the reverse row is impossible. `door_id` is null when the rooms are neighbors with no door                                                                                   |
| `users`       | `username` unique, `password_hash` (Argon2id). The password is not stored                                                                                                                                                                         |

The list query never loads rooms. Replacing a building compares the stored tree with the new one and, in one transaction, inserts, updates, and deletes only the rows that differ, in an order that keeps every foreign key valid. A rename writes the building row only. Adding a door inserts one door and inserts or updates one adjacency row.

**Setup is not part of the API process.** `python -m app.cli init` waits for Postgres, runs Alembic to `head`, loads the fixture, then creates the admin user. Compose runs it as the one-shot `init` service, and `api` starts only after it succeeds. Every step can be repeated: Alembic skips applied revisions, and each seed takes an advisory lock and acts only when needed (the fixture only when `buildings` is empty, the admin only when that username is missing). `migrate` and `seed` run the two halves alone. A second replica or a rolling restart therefore never races a migration, a failed migration stops the deploy before a new API process takes traffic, and the API could run with a database role that cannot change the schema. The cost is one more step when starting without Compose. A named volume keeps data across restarts, and `make reset` drops it.

### Concurrency

Writes run at read committed. A full-building read is a read-only transaction at repeatable read, so its queries share one snapshot. `lock_timeout` and `statement_timeout` are set once per connection, in the connection options, so a request pays no extra round trip.

Every write locks the building row (`SELECT … FOR UPDATE`) when it loads it. A request touches one building, so two requests cannot deadlock by locking two parents in opposite orders. Inside the lock, the write:

1. Loads the building (`404` if missing).
2. Asks the aggregate to make the change. It raises `409` when `version` does not match or the building is archived, and `404` or `422` for other rule failures. Any failure rolls back.
3. Saves the changes the aggregate recorded and writes `version` from the aggregate. The row lock already makes the version check final, so there is no second `WHERE version = ?`.

This covers two clients saving an old tree, an add-door landing in the middle of a replace, two doors on one pair, and an edit queued behind an archive. Reads take no row lock, so they keep working while a writer holds the building. A retried full-tree update returns `409`, because the version has moved, and the client refetches.

The list cursor is `(created_at, id)`: time plus id, not the UUID alone, which is random and would let a new row land inside a range the client already has. `created_at` never changes, so a building created while a client pages sorts after the cursor, and one archived between pages drops out of the next page.

Routes are synchronous. FastAPI runs them on about 40 threads, and each process has a pool of 15 connections. Raise `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, and Postgres `max_connections` together when running several processes.

### Auth

`POST /api/token` checks the admin password against its Argon2id hash and returns a 15-minute HS256 JWT, checked in-process with `JWT_SECRET`. A wrong username and a wrong password return the same `401` body. There is no token table, so a token stays valid until it expires. When `ADMIN_PASSWORD` is unset the first start generates one, because a fixed default would be a known credential. It is printed once, and a later change to `.env` does not replace an existing hash.

### The container

The image is multi-stage, installs hash-pinned dependencies (`requirements.txt`, checked with `--require-hashes`), and runs as a non-root user with the code owned by root. In Compose the API also has a read-only filesystem, no Linux capabilities, and `no-new-privileges`. `requirements*.txt` are generated from `pyproject.toml` with `make lock`, and CI fails when they differ. Compose publishes Postgres on `127.0.0.1:5432` only, so the API tests can reach it. Its password (`buildings`) is a demo value, so change it before using this anywhere shared.

## Robustness

A robust service blames the right party, fails quickly and cleanly, and never leaves half-written data. Each row is a failure that used to end in a `500`, a misleading `409`, or a hung request, and what the service does now.

| Failure                                                          | What happens now                                                                                                                                                                                                                                  | Test                                          |
| ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| Room id of 3 billion, a 10,000-character name, or `version` 2^70 | `422` with the field and reason. Before, the value reached Postgres and came back as a `500`. The limits are checked at the edge and in the domain, so no entry point (HTTP, seed, a future importer) can skip them                               | `test_limits.py`                              |
| A body of hundreds of megabytes, or an endless chunked stream    | `413` before the body is parsed, or as soon as the count passes the limit                                                                                                                                                                         | `test_middleware.py`, `test_limits.py`        |
| More floors, rooms, doors, or neighbors than the limits allow    | `422`, so one request cannot starve the rest                                                                                                                                                                                                      | `test_limits.py`                              |
| Two clients write one building at once                           | One succeeds, the rest get `409`. The row lock makes the version check and the write one step                                                                                                                                                     | `test_concurrency.py`                         |
| A client retries a door request after a timeout                  | Every retry succeeds, and the door is created once                                                                                                                                                                                                | `test_concurrency.py`                         |
| A writer holds the building lock for a long time                 | Other writers wait `LOCK_TIMEOUT`, then get `503` with `Retry-After`. Reads and `/health` are unaffected                                                                                                                                          | `test_concurrency.py`                         |
| A query runs too long                                            | Postgres cancels it at `STATEMENT_TIMEOUT` and the client gets `503`. The test checks the mapping only. No test runs a slow query                                                                                                                 | `test_session.py`                             |
| A burst uses every database connection                           | A request waits `DB_POOL_TIMEOUT`, then gets `503`. Before, it waited 30 seconds and then failed unhandled                                                                                                                                        | `test_session.py`                             |
| More requests than one process can serve                         | Requests over `MAX_IN_FLIGHT_REQUESTS` get `503` in about 5 ms, before any body is read. `/health` is not counted                                                                                                                                 | `test_middleware.py`, load test               |
| The database rejects a write                                     | A duplicate key is `409`. Any other violation is logged with its constraint name and returns `500`. Before, all were `409`, so a service bug looked like a client mistake. Now `409` means the client can fix it and a `500` in the logs is a bug | `test_session.py`                             |
| A write fails halfway                                            | The transaction rolls back and the version does not move. The tests check that a rejected write leaves version and rows unchanged and that a replace stores exactly what a create would. No test makes the database fail mid-write                | `test_concurrency.py`, `test_replace_diff.py` |
| A read tries to write, or a connection keeps a special mode      | Read scopes are read-only transactions, and the connection returns to the pool at the default isolation                                                                                                                                           | `test_limits.py`                              |
| A timeout setting is mistyped or carries extra options           | The service refuses to start. The values go into connection options, so only a number with `ms`, `s`, or `min` is accepted                                                                                                                        | `test_session.py`                             |

The concurrency tests only mean something if they fail when the protection is gone. Removing the row lock from `SqlAlchemyBuildingRepository.get` makes 4 or 5 of the 9 fail (it varies by run), and restoring it brings them back.

## Performance and load shedding

**How to repeat it:**

```bash
make up                                      # or: docker compose up -d --build
export ADMIN_PASSWORD=<the admin password>   # docker compose logs init
make loadtest                                # 20 clients, 30 seconds, mixed scenario
python scripts/loadtest.py --workers 100 --processes 4 --duration 20
python scripts/loadtest.py --scenario contended --workers 20 --processes 4 --duration 20
MAX_IN_FLIGHT_REQUESTS=1000 docker compose up -d api   # no limit, to compare
```

[`scripts/loadtest.py`](scripts/loadtest.py) creates each worker's building, then runs the workers for a fixed time and prints throughput and latency percentiles per operation, with a count of every status code. It exits non-zero on any `5xx` other than `503`, or any transport error. A refused request waits for `Retry-After`, with jitter, as a well-behaved client does. `mixed` is 60% reads of a shared building, 15% list, 10% rename, 10% add door, 5% create, each worker writing its own building. `contended` has every worker renaming one building. Use `--processes 4` above about 20 workers. One Python process can only send about 250 requests a second, beyond which the numbers describe the load generator and not the service.

**What was measured.** One 20-second run each on a fresh database, on a laptop: Docker Desktop with 8 CPUs, the load generator on the same machine, Postgres 16 with defaults, one API process unless stated. Read these as an order of magnitude, with no run-to-run spread.

| Clients                 | In-flight limit  | Served req/s | `GET` building p50 / p95 / p99 | Refused |
| ----------------------- | ---------------- | ------------ | ------------------------------ | ------- |
| 1                       | none             | 165          | 4.5 / 5.9 / 7 ms               | none    |
| 20                      | none             | 202          | 90 / 138 / 175 ms              | none    |
| 20                      | **15 (default)** | 212          | 63 / 96 / 112 ms               | 2%      |
| 100                     | none             | 193          | 503 / 641 / 737 ms             | none    |
| 100                     | 40               | 163          | 221 / 356 / 478 ms             | 25%     |
| 100                     | **15 (default)** | 193          | **69 / 103 / 119 ms**          | 30%     |
| 100                     | 8                | 189          | 36 / 60 / 75 ms                | 32%     |
| 100, four API processes | none             | 534          | 131 / 518 / 808 ms             | none    |
| 100, four API processes | 15 per process   | 485          | 109 / 576 / 946 ms             | 1.5%    |

No run had a `5xx` other than the intended `503`, or a transport error. At 100 clients with the default limit, median latency was 69 ms for a read, 82 ms for a rename, 93 ms for an add-door, and 128 ms for a create. A refused request took 5 ms.

**What it shows:**

- **The load in the brief is far below the ceiling.** "Hundreds of calls a minute" is a few requests a second. One process serves about 200 a second, and a single client sees a 4.5 ms median read.
- **One process works close to one request at a time.** One client got 165 requests a second and 20 got 202. Extra clients add queueing, not throughput. The API container used about 130% CPU, so one Python process looks CPU-bound (my inference, not profiled). Latency is then roughly the number of waiting requests divided by 200 a second.
- **The in-flight limit turns waiting into an immediate refusal.** A middleware counts requests in progress. Up to the limit they run. The next is answered at once with `503` and `Retry-After`, without taking a thread or touching the database. At 100 clients the service served the same 193 requests a second with and without it, but the median read fell from 503 ms to 69 ms and `p99` from 737 ms to 119 ms. It adds no capacity. It makes the wait visible to the client and keeps the answers fast.
- **The limit has to be small to work.** A limit of 40, matching the worker threads, gave a 221 ms median. The default of 15 follows the connection pool: past that a request would wait for a connection anyway. Measure before changing it. The limit is per process, and a request waiting for a building lock holds its slot until `LOCK_TIMEOUT`.
- **More processes add capacity.** Four API processes served 534 requests a second, 2.8 times one. On this laptop they shared 8 cores with Postgres and the load generator, which probably explains the long tails. The limit made no difference there.
- **One hot building is the weak spot.** Writers on different buildings do not wait on each other. Twenty clients renaming one building got 148 requests a second but only 85 successful renames in 20 seconds. The other 94% were `409`, because the version moved between their read and their write. No change was lost, but it is a few successful writes a second for clients that retry at once. A client that reads, edits, and saves once does not hit this.

**Not measured:** larger buildings (the fixture has 5 rooms and the generated one 200, and a read or add-door loads the whole building), a database on another host, runs longer than 20 seconds (no data on memory growth or connection leaks), and tuned pool or Postgres settings.

## Tests, coverage, and CI

**264 tests, 97.8% coverage** (branch coverage, `fail_under = 95`). Unit tests need no database. API tests run against Postgres (`buildings_test`, created and migrated by the test fixture, truncated between tests). They live in `tests/api_db/`, and every other folder under `tests/` mirrors `app/` and needs no database. [`tests/conftest.py`](tests/conftest.py) sets the environment before any `app` module is imported, so a unit test cannot freeze the wrong settings for the API tests.

| Suite          | What it checks                                                                                                                                                                                                                            |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Domain         | Every rule above: bad ids, duplicates, self neighbors, doors off a pair, version and archive checks, idempotent retry, no change on failure; `floors_from_draft` rejects one-sided links and disagreeing doors                            |
| Service        | Every use case against an in-memory unit of work: lock only on writes, save only when something changed, `404` / `409` / `422` paths                                                                                                      |
| API helpers    | Cursor encoding, request schemas, error handlers, the body-size and in-flight middleware, the OpenAPI document (every route lists its statuses, and every example body is accepted by the models and the domain rules)                    |
| Database layer | Error mapping and timeouts in `session_scope`, mappers, `wait_for_database`, and the `init` / `migrate` / `seed` commands. API startup does not touch the database                                                                        |
| Auth           | Argon2id verify, generated password, JWT round trip, expiry, wrong secret, tamper, `alg: none`, missing `typ`                                                                                                                             |
| API (Postgres) | Create, get, list and paging, replace, rename, archive, doors, the fixture file posted unchanged, limits on every write, token rules, and the seed (loads once, never over existing data, password logged once and never when configured) |
| Concurrency    | Eight threads race renames, doors on one pair, retries of one door, and every kind of write from one version: exactly one wins, retries all succeed, writers on different buildings do not wait                                           |
| Replace diff   | Eight replacements (rename, add and drop rooms, doors, floors, move a room, swap doors, move an external door, no change) each store the same tree as a fresh create, and unchanged rows are not rewritten                                |

Coverage shows which lines ran, not that the assertions are strong. About 18 of 1,342 statements are uncovered, mostly defensive checks in the domain and request models. The concurrency tests are checked differently: see [Robustness](#robustness).

**CI** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs on every push to `main` and every pull request: lint and types (`ruff`, `mypy`); a check that the lock files match `pyproject.toml`; the tests with coverage against a Postgres service, uploading `coverage.xml` and `htmlcov/`; and a Docker build with [`scripts/smoke.sh`](scripts/smoke.sh) and a check that the container is not root. I checked the workflow with `actionlint` and ran each step locally, but it has not run on GitHub yet.

## Limitations and what I would do next

In rough order of importance:

- **One hot building is slow to write.** Many clients retrying a rename of one building mostly get `409`. Fine for people editing a building, not for a bulk job.
- **The in-flight limit is a default measured on one laptop.** Single 20-second runs, no long soak, no database on another host. It does not add capacity: run more processes (`WEB_CONCURRENCY`) and put a proxy with a request timeout in front. No CI test sends a flood through a running server.
- **One admin user.** Tokens cannot be revoked before they expire, login has no rate limit, and there is no TLS. Next: an identity provider, and a per-building check once there is a second user.
- **Reads and door writes load the whole building.** Fine for hundreds of rooms. For very large buildings, load only the affected floor and page room reads.
- **One health check.** `/health` pings the database, so a database outage fails it even though the process is fine. It should be split into liveness and readiness.
- **No failure injection.** No test breaks the database in the middle of a write or kills a connection. Corrupt stored data, or a non-unique constraint violation, returns `500` by design, since those are cases the service should not hide.
- **API shape.** The version is in the body of `PUT`, `PATCH`, and `DELETE`. An `If-Match` header would be more conventional. A create has no idempotency key, so a double submit makes two buildings. Doors across floors and creating an external door are not supported.
- **No caching or read replica.** Writes would stay on the primary, and a cache would be keyed by building id and `version`.
- **Secrets** come from the environment. Production should inject them from a secret manager and use short-lived database credentials.
- **CI has not run on GitHub.**
