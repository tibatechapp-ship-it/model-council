"""Shared HTTP plumbing for network providers.

A single ``post_json`` helper with timeout + bounded retry (429/5xx) keeps
the five provider modules small and consistent. Credentials are read from
the environment and are never logged or echoed in errors.
"""

from __future__ import annotations

import time

import httpx

from model_council.providers.errors import (
    ProviderRequestError,
    ProviderResponseError,
)

_RETRYABLE = {408, 425, 429, 500, 502, 503, 504}


def post_json(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict,
    timeout: float,
    max_retries: int = 2,
) -> dict:
    """POST ``payload`` and return the decoded JSON response.

    Retries idempotency-safe failures (429/5xx) with linear backoff. Raises
    :class:`ProviderRequestError` on transport/HTTP failure and
    :class:`ProviderResponseError` when the body is not decodable JSON.
    """
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = httpx.post(
                url,
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        except httpx.HTTPError as exc:
            last_error = ProviderRequestError(
                "Provider request failed "
                f"({type(exc).__name__}); endpoint details redacted."
            )
        else:
            if response.status_code < 400:
                try:
                    return response.json()
                except ValueError as exc:
                    raise ProviderResponseError(
                        f"Provider returned a non-JSON body "
                        f"(HTTP {response.status_code}); response body redacted."
                    ) from exc
            if response.status_code in _RETRYABLE and attempt < max_retries:
                time.sleep(1.0 * (attempt + 1))
                last_error = ProviderRequestError(
                    f"Provider returned retryable HTTP {response.status_code}."
                )
                continue
            raise ProviderRequestError(
                f"Provider returned HTTP {response.status_code}; "
                "response body and endpoint details redacted."
            )
    raise last_error or ProviderRequestError(
        "Provider request failed."
    )  # pragma: no cover

