"""Tests for truthful provider completion telemetry."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from model_council.providers.base import CompletionRequest, TaskKind
from model_council.providers.completion import ProviderCompletion
from model_council.providers.echo import EchoProvider


def test_legacy_provider_reports_usage_as_unavailable_not_estimated():
    provider = EchoProvider()
    result = provider.complete_with_metadata(
        CompletionRequest(task=TaskKind.POSITION, user="hello")
    )

    assert result.text
    assert result.input_tokens is None
    assert result.output_tokens is None
    assert result.request_id is None
    assert result.usage_source == "unavailable"
    assert result.has_reported_usage is False


def test_provider_reported_usage_requires_both_token_counts():
    result = ProviderCompletion(
        text="answer",
        input_tokens=12,
        output_tokens=7,
        request_id="req-123",
        usage_source="provider_reported",
    )

    assert result.has_reported_usage is True


@pytest.mark.parametrize(
    "payload",
    [
        {"text": "answer", "input_tokens": -1},
        {"text": "answer", "output_tokens": -1},
        {"text": "answer", "unexpected": "must reject"},
    ],
)
def test_completion_rejects_invalid_telemetry(payload):
    with pytest.raises(ValidationError):
        ProviderCompletion(**payload)


def test_partial_usage_is_not_claimed_as_complete_reported_usage():
    result = ProviderCompletion(
        text="answer",
        input_tokens=12,
        usage_source="provider_reported",
    )

    assert result.has_reported_usage is False


def test_completion_result_is_immutable():
    result = ProviderCompletion(text="answer")
    with pytest.raises(ValidationError):
        result.text = "changed"
