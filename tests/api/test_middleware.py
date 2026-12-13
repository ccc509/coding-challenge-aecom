import asyncio

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.middleware import (
    OVERLOADED,
    TOO_LARGE,
    BodySizeLimitMiddleware,
    InFlightLimitMiddleware,
)

LIMIT = 100


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=LIMIT)

    @app.post("/echo")
    async def echo(request: Request) -> dict:
        return {"size": len(await request.body())}

    return TestClient(app)


def test_a_body_within_the_limit_passes():
    assert _client().post("/echo", content=b"x" * LIMIT).json() == {"size": LIMIT}


def test_a_declared_length_over_the_limit_is_413():
    response = _client().post("/echo", content=b"x" * (LIMIT + 1))
    assert response.status_code == 413
    assert response.json() == {"detail": TOO_LARGE}


def test_a_chunked_body_over_the_limit_is_413():
    def chunks():
        for _ in range(5):
            yield b"x" * 30

    response = _client().post("/echo", content=chunks())
    assert response.status_code == 413
    assert response.json() == {"detail": TOO_LARGE}


def test_a_chunked_body_within_the_limit_passes():
    def chunks():
        yield b"x" * 40
        yield b"x" * 40

    assert _client().post("/echo", content=chunks()).json() == {"size": 80}


class _Gate:
    """An ASGI app that holds every request until `release` is set."""

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.started = 0
        self.fail = False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        self.started += 1
        await self.release.wait()
        if self.fail:
            raise RuntimeError("boom")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


async def _call(app, path="/api/buildings"):
    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await app({"type": "http", "path": path, "headers": []}, receive, send)
    return sent


def _status(sent):
    return sent[0]["status"]


async def _settle():
    for _ in range(5):
        await asyncio.sleep(0)


def test_requests_over_the_limit_get_503_with_retry_after_and_never_reach_the_app():
    async def scenario():
        gate = _Gate()
        app = InFlightLimitMiddleware(gate, max_in_flight=2)
        running = [asyncio.create_task(_call(app)) for _ in range(2)]
        await _settle()

        refused = await _call(app)
        assert gate.started == 2
        assert app.in_flight == 2

        gate.release.set()
        done = await asyncio.gather(*running)
        return refused, done

    refused, done = asyncio.run(scenario())
    assert _status(refused) == 503
    assert (b"retry-after", b"1") in refused[0]["headers"]
    assert OVERLOADED.encode() in refused[1]["body"]
    assert [_status(sent) for sent in done] == [200, 200]


def test_a_slot_is_free_again_once_a_request_finishes():
    async def scenario():
        gate = _Gate()
        gate.release.set()
        app = InFlightLimitMiddleware(gate, max_in_flight=1)
        return [_status(await _call(app)) for _ in range(5)], app.in_flight

    statuses, in_flight = asyncio.run(scenario())
    assert statuses == [200] * 5
    assert in_flight == 0


def test_a_request_that_fails_still_frees_its_slot():
    async def scenario():
        gate = _Gate()
        gate.fail = True
        gate.release.set()
        app = InFlightLimitMiddleware(gate, max_in_flight=1)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                await _call(app)
        return app.in_flight

    assert asyncio.run(scenario()) == 0


def test_the_health_check_is_neither_counted_nor_refused():
    async def scenario():
        gate = _Gate()
        app = InFlightLimitMiddleware(gate, max_in_flight=1)
        busy = asyncio.create_task(_call(app))
        await _settle()
        health = asyncio.create_task(_call(app, "/health"))
        await _settle()
        counted = app.in_flight
        gate.release.set()
        return counted, [_status(s) for s in await asyncio.gather(busy, health)]

    counted, statuses = asyncio.run(scenario())
    assert counted == 1
    assert statuses == [200, 200]


def test_the_limit_is_read_from_settings():
    from app.config import Settings
    from app.main import app

    layers = {layer.cls: layer.kwargs for layer in app.user_middleware}
    assert layers[InFlightLimitMiddleware]["max_in_flight"] == Settings().max_in_flight_requests


def test_the_limit_runs_before_the_body_is_read():
    from app.main import app

    order = [layer.cls for layer in app.user_middleware]
    assert order.index(InFlightLimitMiddleware) < order.index(BodySizeLimitMiddleware)


def test_a_zero_limit_is_refused_at_startup():
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(max_in_flight_requests=0)
