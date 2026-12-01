"""Provider-native usage extraction; never estimates missing telemetry."""
from __future__ import annotations

from typing import Any

from model_council.providers.completion import ProviderCompletion
from model_council.providers.errors import ProviderResponseError


def _token_count(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ProviderResponseError(
            f"Provider returned invalid {field}; expected a non-negative integer."
        )
    return value


def completion_with_usage(
    *,
    text: str,
    input_tokens: Any,
    output_tokens: Any,
    request_id: str | None,
    finish_reason: Any = None,
) -> ProviderCompletion:
    """Build a completion from provider-reported fields only."""
    input_count = _token_count(input_tokens, "input token count")
    output_count = _token_count(output_tokens, "output token count")
    return ProviderCompletion(
        text=text,
        input_tokens=input_count,
        output_tokens=output_count,
        request_id=request_id,
        finish_reason=finish_reason if isinstance(finish_reason, str) else None,
        usage_source=(
            "provider_reported"
            if input_count is not None or output_count is not None
            else "unavailable"
        ),
    )
