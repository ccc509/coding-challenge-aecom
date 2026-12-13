# Robustness


A robust service does three things when something goes wrong: it blames the right party, it fails quickly and cleanly, and it never leaves half-written data. This section lists the failures the service is built for, what happens to each one, and the test that proves it. Each row is a case that used to fail badly: a `500`, a misleading `409`, or a request that hung.

| Failure | What happens now | Why it helps | Test |
| --- | --- | --- | --- |
| A client sends a room id of 3 billion, a 10,000-character name, or `version` 2^70 | `422` with the field and the reason | The database columns are 32-bit and 64-bit integers, so the value used to get as far as Postgres and come back as a server error. The client could not tell what was wrong, and the logs filled with errors that were not bugs. The limits are checked at the edge and again in the domain, so no entry point (HTTP, seed, a future importer) can skip them | `test_limits.py` |
| A client sends a body of hundreds of megabytes, or an endless chunked stream | `413` before the body is parsed, or as soon as the count passes the limit | Parsing a huge JSON body costs memory and CPU on a shared worker. The cap also bounds how long a write can hold the building lock | `test_middleware.py`, `test_limits.py` |
| A request carries more floors, rooms, doors, or neighbors than the limits allow | `422` | The cost of one write is bounded, so a single request cannot starve every other request | `test_limits.py` |
| Two clients write the same building at once | One succeeds. The rest get `409 stale version`. Nothing is half-written | The building row is locked while it is loaded, so the version check and the write cannot interleave. The client re-reads and retries | `test_concurrency.py` |
| A client retries a door request after a timeout | Every retry succeeds, and the door is created once | The retry is recognized by door id and rooms, so a lost response does not turn into a `409` | `test_concurrency.py` |
| A writer holds the building lock for a long time | Other writers wait up to `LOCK_TIMEOUT`, then get `503` with `Retry-After`. Reads and `/health` are unaffected | A stuck writer cannot pile up requests until the process runs out of threads. The client is told to retry | `test_concurrency.py` |
| A query runs too long | The database cancels it at `STATEMENT_TIMEOUT` and the client gets `503` | One slow statement cannot hold a connection and its locks forever | `test_session.py` checks that the cancel is reported as `503`. Postgres does the cancelling, and no test runs a slow query |
| A traffic burst uses every database connection | A request waits up to `DB_POOL_TIMEOUT`, then gets `503` with `Retry-After`. Before, it waited 30 seconds and then failed with an unhandled error | The service sheds load quickly and recovers by itself when the burst ends, instead of holding hundreds of hung requests | `test_session.py` |
| A database constraint rejects a write | A duplicate key is `409`. Any other violation is logged with its constraint name and returns `500` | Before, every violation was reported as `409`, so a bug in the service looked like a client mistake and nobody was alerted. Now `409` always means the client can fix it, and `500` in the logs always means a bug | `test_session.py` |
| A write fails halfway | The whole transaction rolls back. The version does not move and no partial rows remain | A client never sees a building that is part old, part new | `test_concurrency.py` checks that a rejected write leaves the version and rows unchanged. `test_replace_diff.py` checks that a replace stores exactly what a create would. No test makes the database fail in the middle of a write |
| A read-only request tries to write, or leaves a connection in a special mode | A read-only transaction refuses writes. The pooled connection is handed back at the default isolation | A bug in a read path cannot change data, and one request's settings cannot leak into the next | `test_limits.py` (`test_server_side_session_settings`) |
| A timeout setting is mistyped, or carries extra connection options | The service refuses to start | The values go into the connection options, so only a number with `ms`, `s`, or `min` is accepted | `test_session.py` |

Two design choices keep these protections in one place:

- **The status code comes from one mapping.** Domain and database failures are turned into `404`, `409`, `422`, and `503` in the exception handlers and in `session_scope`, so a route cannot report the same failure two ways.
- **Every limit has one source.** `app/domain/limits.py` feeds the domain checks, the request schemas, and the documented table above. Changing a limit is one edit.

## Checking that the tests catch regressions

The concurrency tests only mean something if they fail when the protection is gone. Removing the row lock from `SqlAlchemyBuildingRepository.get` makes 4 of the 9 concurrency tests fail on every run, and restoring it brings them back. The tests pass on repeated runs with the lock in place.

## What is not covered yet

- **Back-pressure starts late.** The `503` from the connection pool is tested with a small pool. Under a load test with 100 clients it never fired, because requests wait for a worker thread first and that queue has no limit. The service got slow (`p99` 4.6 s) and stayed correct. See [performance](performance.md). The fix is a proxy timeout and queue limit in front of it.
- **No rate limit.** Login and writes are not limited per client, so one client can still use the whole pool.
- **Liveness and readiness are one check.** `/health` is a database ping. A database outage fails it even though the process is fine, so an orchestrator would restart healthy API containers.
- **No failure injection.** No test breaks the database in the middle of a write or kills a connection. The rollback relies on `session_scope`, which is covered for the error mappings only.
- **Corrupt stored data is a `500`.** A tree that fails the domain checks when loaded means the data was changed outside the service. The service reports it and does not try to repair it.
- **A `500` is still possible.** A constraint violation other than a unique key, a failed connection, or a bug returns `500`. That is intended: those are the cases the service should not hide.
