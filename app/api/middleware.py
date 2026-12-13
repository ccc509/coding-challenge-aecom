from collections.abc import Collection

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import BUSY_RETRY_AFTER_SECONDS

TOO_LARGE = "request body is too large"
OVERLOADED = "the service is handling as many requests as it can; retry shortly"


class BodySizeLimitMiddleware:
    """Reject request bodies over `max_bytes` with 413.

    A declared `Content-Length` is checked before the app runs. A body sent in chunks has
    no length up front, so it is counted as it is read and stopped at the limit.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
            return

        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self.app(scope, counting_receive, send)


class InFlightLimitMiddleware:
    """Refuse a request with 503 when `max_in_flight` requests are already being handled.

    Without a cap, a burst queues for a worker thread with no limit: every request still
    succeeds, but each one waits behind the rest and latency grows with the burst. With a
    cap, the requests that fit run at normal speed and the rest are told at once to retry,
    which costs one cheap response and no thread.

    The count is per process. It limits requests in progress, not connected clients. Paths
    in `exempt` (the health check) are never counted or refused, so a busy service can still
    answer its own probe.

    The counter needs no lock: the check and the increment run on the event loop with no
    `await` between them.
    """

    def __init__(
        self, app: ASGIApp, *, max_in_flight: int, exempt: Collection[str] = ("/health",)
    ) -> None:
        self.app = app
        self.max_in_flight = max_in_flight
        self.exempt = frozenset(exempt)
        self.in_flight = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in self.exempt:
            await self.app(scope, receive, send)
            return

        if self.in_flight >= self.max_in_flight:
            await JSONResponse(
                {"detail": OVERLOADED},
                status_code=503,
                headers={"Retry-After": BUSY_RETRY_AFTER_SECONDS},
            )(scope, receive, send)
            return

        self.in_flight += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.in_flight -= 1
