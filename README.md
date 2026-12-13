# Building Management API

A Python service that loads a building fixture and exposes an API to create, read, replace, rename, and archive buildings, and to add a door between two rooms. FastAPI, SQLAlchemy, Postgres, Docker Compose.

The fixture is [`building_data(1).json`](<building_data(1).json>): one building, one floor, five rooms, five doors. The service loads it once, on the first start. After that, Postgres is the source of truth and a restart does not read the file again.

## Quickstart

You need Docker with Compose. Nothing else.

```bash
make up
```

The first run writes a `.env` with a random `JWT_SECRET`, builds the image, starts Postgres, runs the one-time setup (migrations, the fixture, the admin user), and then starts the API on <http://localhost:8000>. Interactive API docs are at <http://localhost:8000/docs>. Leave it running and open a second terminal.

The admin password is generated on the first start, stored only as a hash, and printed once in the setup log. Log in with it:

```bash
PASSWORD=$(docker compose logs init | sed -n 's/.*generated admin password for admin: \([^ ]*\).*/\1/p' | tail -1)
TOKEN=$(curl -s localhost:8000/api/token -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$PASSWORD\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer $TOKEN"
```

To choose the password instead, set `ADMIN_PASSWORD` in `.env` before the first start (see [`.env.example`](.env.example)). The generated password lives only in the setup container's log, so rebuilding that container loses it. Run `make reset` to start over with a new one, or set `ADMIN_PASSWORD` before you do.

Then try it:

```bash
# The seeded building (a list, then the whole tree)
ID=$(curl -s localhost:8000/api/buildings -H "$AUTH" | python3 -c 'import json,sys; print(json.load(sys.stdin)["buildings"][0]["id"])')
curl -s localhost:8000/api/buildings/$ID -H "$AUTH"

# Add a door between rooms 6 and 13, which are neighbors with no door. Send the version you read.
curl -s -X POST localhost:8000/api/buildings/$ID/doors -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"id": 99001, "room_ids": [6, 13], "version": 1}'

# The building is now at version 2, so a write that still says 1 is refused with 409
curl -s -w ' -> %{http_code}\n' -X PATCH localhost:8000/api/buildings/$ID -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"name": "Renamed", "version": 1}'
curl -s -X PATCH localhost:8000/api/buildings/$ID -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"name": "Renamed", "version": 2}'

# Create a second building by posting the fixture file unchanged
curl -s -X POST localhost:8000/api/buildings -H "$AUTH" -H 'Content-Type: application/json' \
  --data-binary @'building_data(1).json'

# Archive the first one (it leaves the list, and GET by id still finds it)
curl -s -X DELETE localhost:8000/api/buildings/$ID -H "$AUTH" -H 'Content-Type: application/json' -d '{"version": 3}'
```

`scripts/smoke.sh` runs a similar sequence and checks each status code (`make smoke`).

| Command        | What it does                                                                   |
| -------------- | ------------------------------------------------------------------------------ |
| `make up`      | Build and start Postgres, the setup step, and the API                          |
| `make down`    | Stop the containers and keep the data                                          |
| `make reset`   | Stop and delete the data. The next `make up` loads the fixture and a new admin password |
| `make coverage`| Run all tests with a coverage report (needs `docker compose up -d db`)         |

Other targets (`lint`, `typecheck`, `test`, `test-api`, `lock`, `loadtest`) are in the [`Makefile`](Makefile).

## The API

`GET /health` and `POST /api/token` are open. Everything under `/api/buildings` needs `Authorization: Bearer <token>` (tokens last 15 minutes).

| Method   | Path                                 | Does                                                                   |
| -------- | ------------------------------------ | ---------------------------------------------------------------------- |
| `GET`    | `/health`                            | `{"status": "ok"}`, or `503` when the database does not answer         |
| `POST`   | `/api/token`                         | Username and password for a bearer token                               |
| `GET`    | `/api/buildings`                     | Active buildings, paged with a cursor. No rooms                        |
| `GET`    | `/api/buildings/{id}`                | The whole tree, archived buildings included                            |
| `POST`   | `/api/buildings`                     | Create from the fixture's shape or the API's list shape                |
| `PUT`    | `/api/buildings/{id}`                | Replace the whole tree. Only the rows that differ are written          |
| `PATCH`  | `/api/buildings/{id}`                | Rename                                                                 |
| `DELETE` | `/api/buildings/{id}`                | Archive (soft delete)                                                  |
| `POST`   | `/api/buildings/{id}/doors`          | Add a door between two rooms on one floor                              |

Every write carries the `version` the client last read. A stale one is `409`, so nobody overwrites a change they have not seen. Status codes: `401` bad or missing token, `404` unknown building or room, `409` stale version, archived building, or duplicate door, `413` body over 10 MB, `422` invalid data, `503` database busy (with `Retry-After`).

The generated reference at `/docs` lists every route's statuses and has an example body for each shape. [`docs/api.md`](docs/api.md) explains the rules and limits behind it.

## Tech stack and why

| Piece        | Choice                    | Why                                                                                                   |
| ------------ | ------------------------- | ----------------------------------------------------------------------------------------------------- |
| Web          | FastAPI + Pydantic        | Typed request bodies are the contract, and `/docs` comes from the same types                           |
| Persistence  | SQLAlchemy 2 + Alembic    | Explicit SQL control for locks and row-level writes, and versioned migrations                          |
| Database     | Postgres 16               | Transactions, row locks, and constraints keep concurrent edits consistent                              |
| Auth         | Argon2id + PyJWT          | Hashed admin password, short-lived signed token checked in-process                                     |
| Packaging    | Docker Compose            | One command runs the API, setup, and the database                                                      |
| Tests        | pytest, ruff, mypy        | Unit tests need no database, and API tests run against a real Postgres                                 |

Python was required. FastAPI over Flask because validation and API docs would otherwise be hand-assembled. Over Django because this service needs no admin, templates, or ORM-owned schema. The data set is tiny, so the database is not there for volume: it is there because two clients editing one building must not corrupt it, and row locks and constraints do that better than application code.

## How it is built

```text
routes (FastAPI) -> BuildingService -> Building aggregate (pure Python)
                          |
              UnitOfWork / Repository protocols -> SQLAlchemy -> Postgres
```

- **The domain does not import FastAPI or SQLAlchemy.** `Building` is the aggregate. It owns the rules (unique ids, doors only between neighbors, one door per pair, version and archive checks) and records what changed. The repository only saves it. Rules therefore run in unit tests against an in-memory fake, with no database.
- **A neighbor pair is stored once.** The fixture lists each pair from both rooms, so the two copies could disagree. The domain keeps one undirected edge with the door as its attribute, the same shape as the `adjacencies` table. The wire format is still the fixture's.
- **Neighbors and doors are different facts.** Three pairs in the fixture are neighbors with no door. Door `127033` is external and joins one room.
- **Writes are versioned and locked.** Each write locks the building row, checks `version`, writes, and bumps it. Retrying an add-door that already succeeded returns the existing door.
- **Setup is not part of the API process.** `python -m app.cli init` migrates and seeds. Compose runs it as a one-shot service, and the API starts after it succeeds.
- **The container is locked down.** Non-root user, read-only filesystem, no capabilities, hash-pinned dependencies.

[`docs/design.md`](docs/design.md) has the domain model, schema, concurrency rules, and the list of decisions. [`docs/robustness.md`](docs/robustness.md) shows what happens for each failure: oversized input, two writers, a busy database.

## Tests, coverage, and performance

- **257 tests**, 97.8% coverage (branch coverage, threshold 95%). Unit tests need no database. API tests run against Postgres, including threaded race tests. `make coverage` writes `htmlcov/index.html`.
- **CI** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): lint and types, lock files up to date, tests with coverage against Postgres, and a Docker build with an end-to-end smoke test. I validated it with `actionlint` and ran each step locally, but it has not run on GitHub yet.
- **Load test** ([`scripts/loadtest.py`](scripts/loadtest.py)): on a laptop with one API process, 20 concurrent clients mixing reads and writes got about 180 requests a second with no errors, and the median read took 7 ms with one client. Four processes got about 310. Full numbers and caveats are in [`docs/performance.md`](docs/performance.md).

[`docs/testing.md`](docs/testing.md) lists what each suite checks.

## Limitations and what I would do next

What is known to be missing or weak, in rough order of importance:

- **No early load shedding.** At 100 concurrent clients the service stays correct but slow (`p99` 4.6 s), because requests queue for a worker thread with no limit and the pool's `503` never triggers. Put a proxy with a request timeout in front, and run more processes (`WEB_CONCURRENCY`).
- **A hot building is slow to write.** Many clients retrying a rename of one building mostly get `409`. Fine for people editing a building, not for a bulk job.
- **One admin user.** Tokens cannot be revoked before they expire, login has no rate limit, and there is no TLS. Next: an identity provider, and a per-building check once there is a second user.
- **Reads and door writes load the whole building.** Fine for hundreds of rooms. For very large buildings, load only the affected floor and page room reads.
- **One health check.** `/health` pings the database, so a database outage fails it even though the process is fine. It should be split into liveness and readiness.
- **No failure injection.** No test breaks the database in the middle of a write. Rollback is covered for rejected writes and error mapping, not for a killed connection.
- **Doors across floors and creating an external door are not supported**, and a create has no idempotency key, so a double submit makes two buildings.
- **API shape.** `DELETE` takes the version in its body and the version is in the body of `PUT` and `PATCH`. An `If-Match` header would be more conventional.
- **No caching or read replica.** Writes would stay on the primary and a cache would be keyed by building id and `version`.
- **Secrets** come from the environment. Production should inject them from a secret manager and use short-lived database credentials.
- **CI has not run on GitHub**, and the load numbers come from one machine and short runs.

## How I used an LLM

The assignment encourages it, so for transparency: I built this with an LLM coding assistant (Cursor, with Claude), and I directed it.

- **Where it helped.** Scaffolding the first version, writing most of the code and tests, and acting as a reviewer. I asked it to review the project as a principal engineer against the assignment, then had it fix the findings in priority order: the domain model first, then fixture input, robustness, and finally coverage, load testing, API docs, CI, and the build.
- **What it found that mattered.** The first version stored each neighbor link twice and relied on the repository to keep the copies consistent. It was rewritten so the aggregate owns the rules and a pair is stored once. The robustness pass found that out-of-range values reached Postgres and came back as `500`, and that every constraint violation was reported as `409`.
- **What I did not take on trust.** Each change came with tests. The concurrency tests were checked by removing the row lock and confirming they fail. The README's claims were re-read against the tests more than once, and several were narrowed because the test showed less than the text said (for example, a test that checks a timeout is reported as `503`, not that Postgres cancels the query).
- **Decisions are mine to explain.** The reasons for the choices are in [`docs/design.md`](docs/design.md), not just the code.
