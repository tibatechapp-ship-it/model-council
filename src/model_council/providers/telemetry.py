"""Provider-neutral normalization of provider-reported usage metadata.

This module deliberately does not estimate tokens or prices. Missing provider
usage remains missing and must not be converted into a benchmark-ready zero.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class ProviderTelemetryError(ValueError):
    """Provider usage metadata is malformed or internally inconsistent."""


@dataclass(frozen=True, slots=True)
class CompletionTelemetry:
    """Usage facts reported by a provider for one completion.

    Token counts are None when the provider did not report them. Cost is
    intentionally absent: pricing is time/version dependent and belongs to a
    separately versioned pricing policy, not response parsing.
    """

    input_tokens: int | None
    output_tokens: int | None
    usage_status: str
    usage_source: str
    provider_request_id: str | None = None
    finish_reason: str | None = None

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None or self.output_tokens is None:
            return None
        return self.input_tokens + self.output_tokens

    @property
    def benchmark_usable(self) -> bool:
        return self.usage_status == "complete"


def _count(value: Any, *, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ProviderTelemetryError(f"{field} must be a non-negative integer")
    return value


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _build(
    payload: Mapping[str, Any],
    *,
    input_value: Any,
    output_value: Any,
    source: str,
    request_id: Any = None,
    finish_reason: Any = None,
) -> CompletionTelemetry:
    input_tokens = _count(input_value, field=f"{source}.input_tokens")
    output_tokens = _count(output_value, field=f"{source}.output_tokens")
    status = (
        "complete"
        if input_tokens is not None and output_tokens is not None
        else "partial"
        if input_tokens is not None or output_tokens is not None
        else "unavailable"
    )
    return CompletionTelemetry(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        usage_status=status,
        usage_source=source,
        provider_request_id=_text(request_id),
        finish_reason=_text(finish_reason),
    )


def openai_compatible_telemetry(
    payload: Mapping[str, Any], *, source: str = "openai-compatible"
) -> CompletionTelemetry:
    """Normalize OpenAI Chat Completions/OpenRouter response usage."""
    usage = payload.get("usage")
    if not isinstance(usage, Mapping):
        usage = {}
    choices = payload.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else {}
    if not isinstance(choice, Mapping):
        choice = {}
    return _build(
        payload,
        input_value=usage.get("prompt_tokens"),
        output_value=usage.get("completion_tokens"),
        source=source,
        request_id=payload.get("id"),
        finish_reason=choice.get("finish_reason"),
    )


def anthropic_telemetry(payload: Mapping[str, Any]) -> CompletionTelemetry:
    usage = payload.get("usage")
    if not isinstance(usage, Mapping):
        usage = {}
    return _build(
        payload,
        input_value=usage.get("input_tokens"),
        output_value=usage.get("output_tokens"),
        source="anthropic",
        request_id=payload.get("id"),
        finish_reason=payload.get("stop_reason"),
    )


def google_telemetry(payload: Mapping[str, Any]) -> CompletionTelemetry:
    usage = payload.get("usageMetadata")
    if not isinstance(usage, Mapping):
        usage = {}
    candidates = payload.get("candidates")
    candidate = candidates[0] if isinstance(candidates, list) and candidates else {}
    if not isinstance(candidate, Mapping):
        candidate = {}
    return _build(
        payload,
        input_value=usage.get("promptTokenCount"),
        output_value=usage.get("candidatesTokenCount"),
        source="google-gemini",
        request_id=payload.get("responseId"),
        finish_reason=candidate.get("finishReason"),
    )


def ollama_telemetry(payload: Mapping[str, Any]) -> CompletionTelemetry:
    return _build(
        payload,
        input_value=payload.get("prompt_eval_count"),
        output_value=payload.get("eval_count"),
        source="ollama",
        request_id=payload.get("created_at"),
        finish_reason=payload.get("done_reason"),
    )
