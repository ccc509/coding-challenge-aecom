# Tests

pytest drives both suites. Unit tests stay in-process. API tests hit the real FastAPI app and Postgres. [`tests/conftest.py`](../tests/conftest.py) sets the environment before any `app` module is imported, so a unit test cannot freeze the wrong settings for the API tests.

| Command | What it runs |
| --- | --- |
| `make test` | Unit tests. No database |
| `make test-api` | API tests. Needs `docker compose up -d db` |
| `make coverage` | Both, with a coverage report in the terminal, `htmlcov/index.html`, and `coverage.xml` |
| `make lint` / `make typecheck` | `ruff check`, `ruff format --check`, and `mypy` |
| `make smoke` | [`scripts/smoke.sh`](../scripts/smoke.sh): a short end-to-end run against the running Compose stack |
| `make loadtest` | See [performance](performance.md) |

## Coverage

`pytest --cov` measures `app/` with branch coverage. `fail_under = 95` in `pyproject.toml` fails the run when coverage drops, so CI notices a skipped integration suite. At the time of writing: 257 tests, 97.8% of statements and branches.

What is left uncovered is 18 of 1,342 statements, and some branches. Mostly these are defensive checks in the domain and the request models (`floor.py`, `models.py`, `building.py`, `drafts.py`, `bodies.py`, `token.py`, `tokens.py`) and the branch in the admin seed that handles two processes inserting the admin at once. The routes, the service, the repository, the mappers, and the session code have no uncovered statements. Coverage shows which lines ran, not that the assertions are strong. The concurrency tests are checked another way: removing the row lock makes 4 of the 9 fail (see [robustness](robustness.md)).

## CI

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every push to `main` and every pull request:

| Job | What it does |
| --- | --- |
| Lint and types | `ruff check`, `ruff format --check`, `mypy` |
| Lock files | Recompiles `requirements*.txt` from `pyproject.toml` and fails if they differ |
| Tests and coverage | Postgres 16 as a service; unit and API tests with the coverage threshold; uploads `coverage.xml` and `htmlcov/` as an artifact |
| Image and smoke test | `docker compose up --build`, [`scripts/smoke.sh`](../scripts/smoke.sh), and a check that the container does not run as root |

The workflow has been checked with `actionlint`, and each step was run locally. It has not yet run on GitHub.

## Unit tests (`make test`)

No database. Coverage lives under `tests/domain/`, `tests/seed/`, `tests/api/`, `tests/auth/`, and `tests/services/`.

| Area           | What it checks                                                                                                                                                                                                                                                                                                              |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Domain         | `Room`, `Door`, `Floor`, and `Building` reject bad ids, blank names, duplicates, self neighbors, doors off a neighbor pair, and a second door on a pair. `Building.add_door` / `replace` / `archive`: version and archive checks, idempotent door retry, no change on failure, recorded changes. `floors_from_draft` accepts a valid floor and rejects one-sided links, disagreeing doors, and broken door references |
| Fixture loader | [`building_data(1).json`](<../building_data(1).json>) loads through the fixture model, validates, and matches the graph facts in [design](design.md) (room 17’s doors, room 6’s null neighbors, external door `127033`)                                                                                                                                                  |
| API helpers    | Cursor encode/decode; request schema trim and rejects; response sorting; exception handlers map to 404 / 409 / 422 / 503                                                                                                                                                                                                    |
| Service        | Every use case against an in-memory unit of work: lock only on writes, save only when something changed, `404` / `409` / `422` paths, and the clock and id supplied by the service |
| Session errors | A unique violation is `409`; other constraint violations are logged and re-raised; lock and statement timeouts and an exhausted pool are `DatabaseBusy`; other database errors are not hidden; duration settings reject anything that is not a number with `ms`, `s`, or `min` |
| Body limit     | A declared length over the limit is `413`; a chunked body is stopped at the limit; bodies within it pass |
| Setup commands | `init` waits, migrates, then seeds, in that order; `migrate` and `seed` run alone; API startup does not touch the database; `wait_for_database` retries and then gives up with the last error |
| OpenAPI | Every route lists the statuses it can return (`401`, `404`, `409`, `413`, `422`, `503` with `Retry-After`), has a summary, shows the token requirement, and every example body is accepted by the request models and the domain rules |
| Auth           | Argon2id verify; generated password when `ADMIN_PASSWORD` is blank; JWT round trip, expiry, wrong secret, tamper, `alg: none`, and a missing `typ`                                                                                                                                                                          |

## API tests (`make test-api`)

FastAPI `TestClient` against `app.main:app`, marked `integration`. A dedicated database `buildings_test` is created if needed, migrated on session start, and truncated between tests so one test's data does not leak into the next. The API no longer migrates or seeds at start, so the fixture migrates the test database itself.

| Area      | What it checks                                                                                                                                                                                                                                                                      |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Setup     | The fixture loads once and never over existing buildings; the admin gets a generated password that is logged once and stored only as a hash, or the configured one, which is never logged; a second run keeps the first password; a blank username is refused |
| Health    | `GET /health` returns `200` when Postgres answers, including with no token                                                                                                                                                                                                          |
| Auth      | Token `200` with `expires_in` 900; unknown user and wrong password share one `401` body; missing, invalid, and expired tokens are `401` on buildings and doors; an existing admin password is not replaced; OpenAPI marks building and door routes and leaves health and token open |
| Buildings | Create `201` with `version: 1`; get full tree; list summaries without rooms; unknown id `404`; invalid tree `422`; replace bumps version; stale version `409`; archive hides from list but get-by-id still works; write on archived `409`; keyset paging with `limit` and `cursor`  |
| Doors     | Add door `201` and version +1; exact retry `200` without bumping version; unknown room `404`; stale version `409`                                                                                                                                                                   |
| Fixture shape | The fixture file posts unchanged and stores the same tree as its API-shape copy; it replaces a building; the room `doors` list is optional; mismatched keys, door lists, and neighbors, and a second door on one pair, are `422`; errors are reported against the fixture shape |
| Rename    | `PATCH` changes the name and version and leaves the tree; stale version and archived building are `409`; blank name `422`; unknown building `404` |
| Limits | Out-of-range ids, levels, versions, names, and categories are `422` on every write, in both body shapes; the largest allowed values are stored; a body over the limit is `413` |
| Concurrency | Eight threads race renames, doors on one pair, retries of one door, doors on different pairs, and every kind of write from one version: exactly one wins and the rest are `409`, retries all succeed and create the door once, writers on different buildings do not wait. The same tests fail when the row lock is removed |
| Busy database | A held building lock gives `503` with `Retry-After` while reads and `/health` still work, and the write succeeds once the lock is released; a failed write leaves no partial rows |
| Session | Server timeouts are applied per connection; a read-only scope is read-only at repeatable read and the pooled connection comes back at read committed |
| Replace diff | Eight replacements (rename, drop and add rooms, doors, and floors, move a room between floors, swap doors, move an external door, no change) each store the same tree as a fresh create. An unchanged room and its adjacency rows are not rewritten |
