"""Authenticated FastAPI application for deliberation sessions."""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections import OrderedDict, defaultdict, deque
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse

from model_council import __version__
from model_council.api.schemas import DeliberationCreateRequest, DeliberationListEntry
from model_council.api.store import DeliberationStore
from model_council.engine import Council, DeliberationConfig
from model_council.engine.results import DeliberationResult
from model_council.providers import available_providers

_DEFAULT_MEMBERS = ["echo:optimist", "echo:skeptic", "echo:pragmatist"]
_RATE_LIMIT = 30
_RATE_WINDOW_SECONDS = 60.0
_AUTH_FAILURE_RATE_LIMIT = 10
_MAX_RATE_LIMIT_CLIENTS = 10_000
_MAX_REQUEST_BODY_BYTES = 64 * 1024
_MAX_CONCURRENT_DELIBERATIONS = 2

DESCRIPTION = """
Authenticated deliberation service. Configure MODEL_COUNCIL_API_KEY (at
least 32 characters) before using any endpoint except /health.
"""


class _RequestBodyTooLarge(Exception):
    """Raised when an HTTP request body exceeds the configured byte limit."""


class _RequestBodyLimitMiddleware:
    """Bound request bodies, including chunked bodies without Content-Length."""

    def __init__(self, app, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_length = headers.get(b"content-length")
        if raw_length:
            try:
                if int(raw_length) > self.max_bytes:
                    await self._send_too_large(send)
                    return
            except ValueError:
                await self._send_too_large(send)
                return

        received = 0
        too_large = False
        response_started = False

        async def limited_receive():
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    too_large = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def limited_send(message):
            nonlocal response_started
            if not too_large:
                await send(message)
                return
            if message["type"] == "http.response.start" and not response_started:
                response_started = True
                body = b'{"detail":"Request body exceeds the 65536-byte limit."}'
                await send({
                    "type": "http.response.start",
                    "status": 413,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                })
                await send({"type": "http.response.body", "body": body})
            # Suppress the downstream response once the body limit is crossed.

        await self.app(scope, limited_receive, limited_send)

    @staticmethod
    async def _send_too_large(send) -> None:
        body = b'{"detail":"Request body exceeds the 65536-byte limit."}'
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body})


def create_app(store: DeliberationStore | None = None) -> FastAPI:
    app = FastAPI(
        title="MODEL-COUNCIL API",
        description=DESCRIPTION,
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(_RequestBodyLimitMiddleware, max_bytes=_MAX_REQUEST_BODY_BYTES)
    results = store or DeliberationStore()
    rate_lock = threading.Lock()
    request_times: OrderedDict[str, deque[float]] = OrderedDict()
    auth_failure_times: OrderedDict[str, deque[float]] = OrderedDict()
    deliberation_slots = threading.BoundedSemaphore(_MAX_CONCURRENT_DELIBERATIONS)

    def authorize(request: Request, supplied_key: str | None) -> str:
        expected = os.environ.get("MODEL_COUNCIL_API_KEY", "")
        if len(expected) < 32:
            raise HTTPException(
                status_code=503,
                detail=(
                    "API is not configured: set MODEL_COUNCIL_API_KEY "
                    "to at least 32 characters."
                ),
            )
        client_host = request.client.host if request.client else "unknown"
        now = time.monotonic()
        if not supplied_key or not hmac.compare_digest(supplied_key, expected):
            with rate_lock:
                recent_failures = auth_failure_times.get(client_host)
                if recent_failures is None:
                    if len(auth_failure_times) >= _MAX_RATE_LIMIT_CLIENTS:
                        auth_failure_times.popitem(last=False)
                    recent_failures = deque()
                    auth_failure_times[client_host] = recent_failures
                auth_failure_times.move_to_end(client_host)
                while recent_failures and now - recent_failures[0] >= _RATE_WINDOW_SECONDS:
                    recent_failures.popleft()
                if len(recent_failures) >= _AUTH_FAILURE_RATE_LIMIT:
                    raise HTTPException(
                        status_code=429,
                        detail="Authentication rate limit exceeded; try again later.",
                        headers={"Retry-After": "60"},
                    )
                recent_failures.append(now)
            raise HTTPException(status_code=401, detail="Invalid or missing API key.")
        with rate_lock:
            auth_failure_times.pop(client_host, None)
            recent = request_times.get(client_host)
            if recent is None:
                if len(request_times) >= _MAX_RATE_LIMIT_CLIENTS:
                    request_times.popitem(last=False)
                recent = deque()
                request_times[client_host] = recent
            request_times.move_to_end(client_host)
            while recent and now - recent[0] >= _RATE_WINDOW_SECONDS:
                recent.popleft()
            if len(recent) >= _RATE_LIMIT:
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded; try again later.",
                    headers={"Retry-After": "60"},
                )
            recent.append(now)
        return client_host

    @app.get("/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/v1/providers", tags=["system"])
    def providers(
        request: Request,
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> dict:
        authorize(request, x_api_key)
        return {"providers": available_providers()}

    @app.post("/v1/deliberations", status_code=201, tags=["deliberations"])
    def create_deliberation(
        request: Request,
        payload: DeliberationCreateRequest,
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> DeliberationResult:
        authorize(request, x_api_key)
        if not deliberation_slots.acquire(blocking=False):
            raise HTTPException(
                status_code=503,
                detail="Council capacity is busy; retry later.",
                headers={"Retry-After": "5"},
            )
        try:
            specs = payload.members or _DEFAULT_MEMBERS
            config = DeliberationConfig(
                rounds=payload.rounds,
                timeout=payload.timeout,
                max_duration_seconds=payload.max_duration_seconds,
                temperature=payload.temperature,
                max_tokens=payload.max_tokens,
            )
            try:
                council = Council.from_specs(specs, config=config)
                result = council.deliberate(payload.question)
            except (KeyError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            results.save(result)
            return result
        finally:
            deliberation_slots.release()

    @app.get("/v1/deliberations", tags=["deliberations"])
    def list_deliberations(
        request: Request,
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> dict:
        authorize(request, x_api_key)
        entries = [
            DeliberationListEntry(
                council_id=result.council_id,
                question=result.question,
                status=result.status,
                winner=result.winner,
                consensus_score=result.consensus_score,
                created_at=result.created_at,
            )
            for result in results.list()
        ]
        return {"deliberations": entries, "count": len(entries)}

    @app.get("/v1/deliberations/{council_id}", tags=["deliberations"])
    def get_deliberation(
        council_id: str,
        request: Request,
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> DeliberationResult:
        authorize(request, x_api_key)
        result = results.get(council_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Deliberation not found.")
        return result

    @app.get(
        "/v1/deliberations/{council_id}/transcript.md",
        response_class=PlainTextResponse,
        tags=["deliberations"],
    )
    def get_transcript(
        council_id: str,
        request: Request,
        x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    ) -> str:
        authorize(request, x_api_key)
        result = results.get(council_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Deliberation not found.")
        return result.transcript.render_markdown(result.question)

    return app


app = create_app()
