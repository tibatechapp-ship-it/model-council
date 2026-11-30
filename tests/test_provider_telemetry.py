"""Provider usage telemetry normalization tests; no live provider calls."""

from __future__ import annotations

import pytest

from model_council.providers.telemetry import (
    ProviderTelemetryError,
    anthropic_telemetry,
    google_telemetry,
    ollama_telemetry,
    openai_compatible_telemetry,
)


@pytest.mark.parametrize(
    ("parser", "payload", "expected"),
    [
        (
            openai_compatible_telemetry,
            {"id": "chatcmpl-1", "usage": {"prompt_tokens": 11, "completion_tokens": 7},
             "choices": [{"finish_reason": "stop"}]},
            (11, 7, "complete", "chatcmpl-1", "stop"),
        ),
        (
            anthropic_telemetry,
            {"id": "msg_1", "usage": {"input_tokens": 13, "output_tokens": 5},
             "stop_reason": "end_turn"},
            (13, 5, "complete", "msg_1", "end_turn"),
        ),
        (
            google_telemetry,
            {"responseId": "resp-1", "usageMetadata": {"promptTokenCount": 17,
             "candidatesTokenCount": 3}, "candidates": [{"finishReason": "STOP"}]},
            (17, 3, "complete", "resp-1", "STOP"),
        ),
        (
            ollama_telemetry,
            {"prompt_eval_count": 19, "eval_count": 2, "done_reason": "stop"},
            (19, 2, "complete", None, "stop"),
        ),
    ],
)
def test_provider_usage_is_normalized_without_estimation(
    parser, payload, expected
):
    result = parser(payload)
    assert (
        result.input_tokens,
        result.output_tokens,
        result.usage_status,
        result.provider_request_id,
        result.finish_reason,
    ) == expected
    assert result.total_tokens == expected[0] + expected[1]
    assert result.benchmark_usable is True


def test_openrouter_uses_openai_compatible_usage_shape():
    result = openai_compatible_telemetry(
        {"usage": {"prompt_tokens": 4, "completion_tokens": 6}},
        source="openrouter",
    )
    assert result.usage_source == "openrouter"
    assert result.total_tokens == 10


def test_missing_usage_is_unavailable_not_zero():
    result = openai_compatible_telemetry({"choices": [{"message": {"content": "x"}}]})
    assert result.input_tokens is None
    assert result.output_tokens is None
    assert result.total_tokens is None
    assert result.usage_status == "unavailable"
    assert result.benchmark_usable is False


def test_partial_usage_is_not_benchmark_usable():
    result = anthropic_telemetry({"usage": {"input_tokens": 9}})
    assert result.input_tokens == 9
    assert result.output_tokens is None
    assert result.usage_status == "partial"
    assert result.benchmark_usable is False


@pytest.mark.parametrize("bad", [-1, True, 1.5, "12"])
def test_invalid_token_counts_are_rejected(bad):
    with pytest.raises(ProviderTelemetryError):
        openai_compatible_telemetry(
            {"usage": {"prompt_tokens": bad, "completion_tokens": 1}}
        )


def test_malformed_choice_does_not_crash_usage_extraction():
    result = openai_compatible_telemetry(
        {"usage": {"prompt_tokens": 1, "completion_tokens": 2},
         "choices": ["malformed"]}
    )
    assert result.usage_status == "complete"
    assert result.finish_reason is None
