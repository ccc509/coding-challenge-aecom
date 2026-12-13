# Performance

The assignment asks that the service stays performant under load. This page says what was measured, how to repeat it, and what the numbers do and do not show.

## How to repeat it

```bash
make up                                  # or: docker compose up -d --build
export ADMIN_PASSWORD=<the admin password>   # docker compose logs init
make loadtest                            # 20 workers for 30 seconds, the mixed scenario
python scripts/loadtest.py --scenario contended --workers 20 --duration 20
WEB_CONCURRENCY=4 docker compose up -d api   # four API processes, then run it again
```

[`scripts/loadtest.py`](../scripts/loadtest.py) logs in once, then runs N concurrent workers for a fixed time and prints throughput and latency percentiles per operation, with a count of every status code. It exits non-zero on any `5xx` other than `503`, or any transport error. A `503` is counted on its own line, because it is the service shedding load on purpose.

| Scenario | What each worker does |
| --- | --- |
| `mixed` | Reads 60% (a shared building) and 15% (the list). Writes 10% (rename), 10% (add a door), 5% (create a building from the fixture). Each worker writes to its own building, so no two workers wait on one row |
| `contended` | Every worker reads one building, then renames it with the version it just read. The worst case for the row lock |

## What was measured

One run of each, on a laptop: Docker Desktop with 8 CPUs and 7.6 GB, the load generator on the same machine, Postgres 16 with default settings, one `uvicorn` process unless stated (`DB_POOL_SIZE` 5, `DB_MAX_OVERFLOW` 10). Treat the numbers as an order of magnitude. They will differ on other hardware.

| Run | Requests/s | GET building p50 / p95 / p99 | Errors |
| --- | --- | --- | --- |
| `mixed`, 1 worker (no queueing) | 103 | 7 / 13 / 19 ms | none |
| `mixed`, 20 workers | 181 | 98 / 153 / 195 ms | none, no `503` |
| `mixed`, 20 workers, `WEB_CONCURRENCY=4` | 310 | 36 / 190 / 321 ms | none, no `503` |
| `mixed`, 100 workers | 101 | 514 / 1983 / 4557 ms | none, no `503` |
| `contended`, 20 workers | 137 (80 successful renames in 20 s) | 58 / 96 / 162 ms | `409` on 94% of renames, no `5xx` |

Per operation at 20 workers on one process (`mixed`):

| Operation | Requests/s | p50 | p95 | p99 |
| --- | --- | --- | --- | --- |
| `GET /api/buildings/{id}` | 110 | 98 ms | 153 ms | 195 ms |
| `GET /api/buildings` | 27 | 71 ms | 120 ms | 196 ms |
| `PATCH` rename | 18 | 114 ms | 174 ms | 244 ms |
| `POST` add door | 17 | 135 ms | 190 ms | 233 ms |
| `POST` create building | 9 | 179 ms | 239 ms | 430 ms |

## What the numbers show

- **The expected load is far below the ceiling.** The brief mentions hundreds of calls a minute, which is a few requests a second. One process handled about 180 requests a second with no errors, which is 10,000 a minute. With a single client the median read is 7 ms.
- **One process is CPU-bound.** At 20 workers the API container used about 130% CPU, which is one Python process holding the GIL plus Postgres driver work. Latency under load is mostly queueing, not slow queries. Four processes gave 1.7 times the throughput on this machine. The load generator and Docker networking share the same laptop, so the real gain is not measured here.
- **Writes under a lock are fine until they share a row.** Writers on different buildings do not wait on each other. Twenty clients that all rename one building each get a `409` most of the time, because the version moved between their read and their write. That is the optimistic check working: no change was lost. It also means one hot building accepts only a few successful writes a second from clients that retry immediately (4 a second in this run). A real client that reads, edits, and saves once does not hit this.
- **There is no early load shedding.** At 100 concurrent clients throughput fell and `p99` reached 4.6 s, yet no request got a `503`. The `503` from the connection pool did not trigger because requests queue for one of the 40 worker threads before they ask for a connection, and that queue has no limit. The service stays correct, but it gets slow instead of saying no. The fix belongs in front of it: a reverse proxy with a request timeout and a limit on queued connections, and more API processes.

## Not measured

- Larger buildings. The fixture has 5 rooms and the generated ladder building has 200. Cost grows with the size of the building being read, because a read and an add-door load the whole building.
- A database on another host, so network latency to Postgres is missing.
- A long run. Each measurement is 20 to 30 seconds, so there is no data on memory growth or connection leaks over hours.
- Tuned settings. The pool size, thread count, and Postgres settings are defaults.
