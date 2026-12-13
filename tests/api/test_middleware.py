from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.middleware import TOO_LARGE, BodySizeLimitMiddleware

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
