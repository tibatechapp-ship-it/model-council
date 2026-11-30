"""Shared HTTP plumbing for network providers.

The metadata-aware helper preserves selected response headers while the
legacy post_json API remains backward compatible.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from model_council.providers.errors import (
    ProviderRequestError,
    ProviderResponseError,
)

_RETRYABLE = {408, 425, 429, 500, 502, 503, 504}


@dataclass(frozen=True, slots=True)
class ProviderHTTPResponse:
    """Decoded JSON body and a non-secret provider request identifier."""

    data: dict
    request_id: str | None = None


def post_json_response(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict,
    timeout: float,
    max_retries: int = 2,
) -> ProviderHTTPResponse:
    """POST JSON and retain a provider request ID from response headers."""
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = httpx.post(
                url, headers=headers, json=payload, timeout=timeout
            )
        except httpx.HTTPError as exc:
            last_error = ProviderRequestError(
                f"{url} failed: {type(exc).__name__}"
            )
        else:
            if response.status_code < 400:
                try:
                    data = response.json()
                except ValueError as exc:
                    raise ProviderResponseError(
                        f"{url} returned a non-JSON body "
                        f"(status {response.status_code})."
                    ) from exc
                if not isinstance(data, dict):
                    raise ProviderResponseError(
                        f"{url} returned a JSON body that is not an object."
                    )
                request_id = next(
                    (
                        response.headers.get(key)
                        for key in (
                            "x-request-id",
                            "request-id",
                            "anthropic-request-id",
                            "x-goog-request-id",
                        )
                        if response.headers.get(key)
                    ),
                    None,
                )
                return ProviderHTTPResponse(data=data, request_id=request_id)
            if response.status_code in _RETRYABLE and attempt < max_retries:
                time.sleep(1.0 * (attempt + 1))
                last_error = ProviderRequestError(
                    f"{url} returned HTTP {response.status_code}"
                )
                continue
            raise ProviderRequestError(
                f"{url} returned HTTP {response.status_code}: "
                f"{_safe_body(response.text)}"
            )
    raise last_error or ProviderRequestError(f"{url} failed")  # pragma: no cover


def post_json(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict,
    timeout: float,
    max_retries: int = 2,
) -> dict:
    """Backward-compatible JSON-only wrapper."""
    return post_json_response(
        url, headers=headers, payload=payload,
        timeout=timeout, max_retries=max_retries,
    ).data


def _safe_body(text: str, limit: int = 300) -> str:
    """Truncate provider error bodies; they are untrusted input."""
    flat = " ".join(text.split())
    return flat[:limit]
