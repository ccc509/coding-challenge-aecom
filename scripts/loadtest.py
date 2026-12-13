"""Load test for a running Building Management API.

    python scripts/loadtest.py --password '<admin password>' --workers 20 --processes 4
    python scripts/loadtest.py --scenario contended --workers 20 --processes 4 --duration 20

Scenarios
  mixed       Each worker has its own building and mixes reads (shared buildings, the
              list) with writes (rename, add door, create). A realistic spread: reads
              dominate and no two workers fight over a row.
  contended   Every worker renames the same building, re-reading the version after each
              `409`. This is the worst case for the row lock.

One Python process can generate only about 250 requests a second, and at that point the
numbers describe the generator, not the service. Use `--processes 4` for anything above
about 20 workers. Setup (logging in, creating each worker's building) runs before the
clock starts, and a refused request (`503`) is retried after `Retry-After`, with jitter.

The script needs only `httpx`, which is in the dev requirements. It reports throughput
and latency percentiles per operation and counts every status code, so a `503` (the
service shedding load) is visible and never mistaken for success.
"""

import argparse
import asyncio
import json
import multiprocessing
import os
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import httpx

FIXTURE = Path(__file__).resolve().parents[1] / "building_data(1).json"
LADDER_ROOMS = 200


def ladder(name: str) -> dict:
    """A floor of rooms in a row, neighbors with no doors yet, for add-door to fill in."""
    rooms = []
    for room_id in range(1, LADDER_ROOMS + 1):
        neighbors = [r for r in (room_id - 1, room_id + 1) if 1 <= r <= LADDER_ROOMS]
        rooms.append(
            {
                "id": room_id,
                "name": f"R{room_id}",
                "category": "OFFICE",
                "adjacent_rooms": [{"room_id": r, "door_id": None} for r in neighbors],
            }
        )
    return {"name": name, "floors": [{"floor_name": "L1", "level": 0, "rooms": rooms, "doors": []}]}


class Recorder:
    def __init__(self) -> None:
        self.latencies: dict[str, list[float]] = defaultdict(list)
        self.statuses: dict[str, Counter] = defaultdict(Counter)

    def add(self, op: str, started: float, status: int | str) -> None:
        if status == 503:
            op = "503 (shed)"  # its latency is the cost of being refused, not of the work
        self.latencies[op].append((time.perf_counter() - started) * 1000)
        self.statuses[op][status] += 1


BACKOFF = True  # set from --no-backoff


async def call(client, recorder, op, method, url, **kwargs):
    started = time.perf_counter()
    try:
        response = await client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        recorder.add(op, started, type(exc).__name__)
        return None
    recorder.add(op, started, response.status_code)
    if response.status_code == 503 and BACKOFF:
        # A well-behaved client waits as long as the server asks before trying again.
        # Jitter, so refused clients do not all come back in the same instant.
        wait = float(response.headers.get("Retry-After", "1"))
        await asyncio.sleep(wait * random.uniform(0.5, 1.5))
    return response


async def login(client: httpx.AsyncClient, username: str, password: str) -> None:
    response = await client.post("/api/token", json={"username": username, "password": password})
    response.raise_for_status()
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


async def create(client, payload) -> dict:
    """Setup call. A 503 means the service is shedding load, so wait and try again."""
    for _ in range(60):
        response = await client.post("/api/buildings", json=payload)
        if response.status_code != 503:
            response.raise_for_status()
            return response.json()
        await asyncio.sleep(float(response.headers.get("Retry-After", "1")))
    raise RuntimeError("the service kept answering 503 during setup")


async def mixed_worker(client, recorder, shared_ids, mine, deadline, index):
    rng = random.Random(index)
    version, next_pair = mine["version"], 1
    fixture = json.loads(FIXTURE.read_text())
    while time.perf_counter() < deadline:
        roll = rng.random()
        if roll < 0.60:
            target = rng.choice(shared_ids)
            await call(client, recorder, "GET building", "GET", f"/api/buildings/{target}")
        elif roll < 0.75:
            await call(client, recorder, "GET list", "GET", "/api/buildings", params={"limit": 50})
        elif roll < 0.85:
            response = await call(
                client, recorder, "PATCH rename", "PATCH", f"/api/buildings/{mine['id']}",
                json={"name": f"load-{index}-{rng.randrange(10**6)}", "version": version},
            )  # fmt: skip
            if response is not None and response.status_code == 200:
                version = response.json()["version"]
        elif roll < 0.95:
            if next_pair >= LADDER_ROOMS:
                mine = await create(client, ladder(f"load-{index}"))
                version, next_pair = mine["version"], 1
            response = await call(
                client, recorder, "POST door", "POST", f"/api/buildings/{mine['id']}/doors",
                json={"id": next_pair, "room_ids": [next_pair, next_pair + 1], "version": version},
            )  # fmt: skip
            if response is not None and response.status_code == 201:
                version = response.json()["version"]
                next_pair += 1
        else:
            fixture["name"] = f"fixture-{index}-{rng.randrange(10**6)}"
            await call(client, recorder, "POST building", "POST", "/api/buildings", json=fixture)


async def contended_worker(client, recorder, building_id, deadline, index):
    while time.perf_counter() < deadline:
        read = await call(client, recorder, "GET building", "GET", f"/api/buildings/{building_id}")
        if read is None or read.status_code != 200:
            continue
        await call(
            client, recorder, "PATCH rename", "PATCH", f"/api/buildings/{building_id}",
            json={"name": f"w{index}-{time.perf_counter_ns()}", "version": read.json()["version"]},
        )  # fmt: skip


def percentile(sorted_values: list[float], fraction: float) -> float:
    return sorted_values[min(len(sorted_values) - 1, int(len(sorted_values) * fraction))]


def report(recorder: Recorder, elapsed: float, args) -> int:
    print(f"\nscenario={args.scenario} workers={args.workers} duration={elapsed:.1f}s\n")
    columns = ("count", "req/s", "p50 ms", "p95 ms", "p99 ms", "max ms")
    print(f"{'operation':<14}" + "".join(f"{c:>9}" for c in columns) + "  statuses")
    total = server_errors = 0
    for op in sorted(recorder.latencies):
        values = sorted(recorder.latencies[op])
        statuses = recorder.statuses[op]
        total += len(values)
        server_errors += sum(n for s, n in statuses.items() if not isinstance(s, int) or s >= 500)
        shown = ", ".join(f"{s}:{n}" for s, n in sorted(statuses.items(), key=str))
        print(
            f"{op:<14}{len(values):>9}{len(values) / elapsed:>9.1f}"
            f"{statistics.median(values):>9.1f}{percentile(values, 0.95):>9.1f}"
            f"{percentile(values, 0.99):>9.1f}{values[-1]:>9.1f}  {shown}"
        )
    print(f"\ntotal {total} requests, {total / elapsed:.1f} req/s")
    busy = sum(c[503] for c in recorder.statuses.values())
    other = server_errors - busy
    print(f"503 (load shed, retryable): {busy}   other 5xx and transport errors: {other}")
    return 1 if other else 0


async def run_load(args, workers: int, offset: int, barrier, target: str | None):
    """One process's share of the load. Returns what it recorded and how long it ran."""
    global BACKOFF
    BACKOFF = not args.no_backoff
    limits = httpx.Limits(max_connections=workers + 2, max_keepalive_connections=workers + 2)
    async with httpx.AsyncClient(base_url=args.base_url, timeout=30, limits=limits) as client:
        await login(client, args.username, args.password)
        recorder = Recorder()
        shared: list[str] = []
        own: list[dict] = []
        if args.scenario == "mixed":
            fixture = json.loads(FIXTURE.read_text())
            shared = [
                (await create(client, fixture | {"name": f"shared-{offset}-{i}"}))["id"]
                for i in range(10)
            ]
            # Each worker's own building is created before the clock starts, so the
            # measurement is of steady traffic and not of a burst of setup writes.
            own = [await create(client, ladder(f"load-{offset + i}")) for i in range(workers)]
        if barrier is not None:  # every process starts the clock together
            await asyncio.get_running_loop().run_in_executor(None, barrier.wait)
        deadline = time.perf_counter() + args.duration
        started = time.perf_counter()
        if args.scenario == "mixed":
            tasks = [
                mixed_worker(client, recorder, shared, own[i], deadline, offset + i)
                for i in range(workers)
            ]
        else:
            tasks = [
                contended_worker(client, recorder, target, deadline, offset + i)
                for i in range(workers)
            ]
        await asyncio.gather(*tasks)
        return recorder, time.perf_counter() - started


def _child(args, workers, offset, barrier, target, queue) -> None:
    queue.put(asyncio.run(run_load(args, workers, offset, barrier, target)))


async def _make_target(args) -> str:
    async with httpx.AsyncClient(base_url=args.base_url, timeout=30) as client:
        await login(client, args.username, args.password)
        return (await create(client, ladder("contended")))["id"]


def run(args) -> int:
    target = asyncio.run(_make_target(args)) if args.scenario == "contended" else None
    if args.processes == 1:
        recorder, elapsed = asyncio.run(run_load(args, args.workers, 0, None, target))
        return report(recorder, elapsed, args)

    # One Python process can only generate a few hundred requests a second, so a single
    # load generator measures itself. Split the workers over several processes.
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(args.processes)
    queue = context.Queue()
    shares = [
        args.workers // args.processes + (i < args.workers % args.processes)
        for i in range(args.processes)
    ]
    offsets = [sum(shares[:i]) for i in range(args.processes)]
    procs = [
        context.Process(target=_child, args=(args, shares[i], offsets[i], barrier, target, queue))
        for i in range(args.processes)
    ]
    for proc in procs:
        proc.start()
    merged, elapsed = Recorder(), 0.0
    for _ in procs:
        part, took = queue.get()
        elapsed = max(elapsed, took)
        for op, values in part.latencies.items():
            merged.latencies[op].extend(values)
            merged.statuses[op].update(part.statuses[op])
    for proc in procs:
        proc.join()
    return report(merged, elapsed, args)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default=os.environ.get("ADMIN_PASSWORD", ""))
    parser.add_argument("--scenario", choices=["mixed", "contended"], default="mixed")
    parser.add_argument("--workers", type=int, default=20)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument(
        "--processes",
        type=int,
        default=1,
        help="load generator processes. Use more than 1 above about 100 requests a second",
    )
    parser.add_argument(
        "--no-backoff",
        action="store_true",
        help="retry a 503 at once instead of waiting for Retry-After (a badly behaved client)",
    )
    args = parser.parse_args()
    if not args.password:
        parser.error("--password (or ADMIN_PASSWORD) is required")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
