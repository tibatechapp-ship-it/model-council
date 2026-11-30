"""Provider-native completion telemetry tests; no external API calls."""

from __future__ import annotations

import httpx
import pytest

from model_council.providers.base import CompletionRequest, TaskKind
from model_council.providers.http import ProviderHTTPResponse

REQUEST = CompletionRequest(task=TaskKind.POSITION, user="test prompt")


@pytest.mark.parametrize(
    ("module_name", "class_name", "payload", "expected"),
    [
        (
            "openai_provider", "OpenAIProvider",
            {"id": "chat-1", "choices": [{"message": {"content": "answer"}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 12, "completion_tokens": 8}},
            (12, 8, "chat-1", "stop"),
        ),
        (
            "openrouter_provider", "OpenRouterProvider",
            {"id": "router-1", "choices": [{"message": {"content": "answer"}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 21, "completion_tokens": 9}},
            (21, 9, "router-1", "stop"),
        ),
        (
            "anthropic_provider", "AnthropicProvider",
            {"id": "msg-1", "content": [{"text": "answer"}],
             "usage": {"input_tokens": 14, "output_tokens": 6}, "stop_reason": "end_turn"},
            (14, 6, "msg-1", "end_turn"),
        ),
        (
            "google_provider", "GoogleProvider",
            {"responseId": "gem-1", "candidates": [{"content": {"parts": [{"text": "answer"}]},
             "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 16, "candidatesTokenCount": 4}},
            (16, 4, "gem-1", "STOP"),
        ),
    ],
)
def test_network_provider_extracts_native_usage(
    monkeypatch, module_name, class_name, payload, expected
):
    import importlib

    module = importlib.import_module(f"model_council.providers.{module_name}")
    monkeypatch.setattr(
        module,
        "post_json_response",
        lambda *args, **kwargs: ProviderHTTPResponse(data=payload),
    )
    provider = getattr(module, class_name)(api_key="test-key")
    result = provider.complete_with_metadata(REQUEST)
    assert result.text == "answer"
    assert (result.input_tokens, result.output_tokens, result.request_id, result.finish_reason) == expected
    assert result.has_reported_usage is True
    assert result.usage_status == "complete"
    assert provider.complete(REQUEST) == "answer"


def test_missing_usage_stays_unavailable(monkeypatch):
    from model_council.providers import openai_provider

    monkeypatch.setattr(
        openai_provider,
        "post_json_response",
        lambda *args, **kwargs: ProviderHTTPResponse(
            data={"choices": [{"message": {"content": "answer"}}]}
        ),
    )
    result = openai_provider.OpenAIProvider(api_key="test-key").complete_with_metadata(REQUEST)
    assert result.input_tokens is None
    assert result.output_tokens is None
    assert result.usage_source == "unavailable"
    assert result.has_reported_usage is False
    assert result.usage_status == "unavailable"


def test_partial_usage_is_preserved_but_not_marked_complete(monkeypatch):
    from model_council.providers import anthropic_provider

    monkeypatch.setattr(
        anthropic_provider,
        "post_json_response",
        lambda *args, **kwargs: ProviderHTTPResponse(
            data={"content": [{"text": "answer"}], "usage": {"input_tokens": 5}}
        ),
    )
    result = anthropic_provider.AnthropicProvider(api_key="test-key").complete_with_metadata(REQUEST)
    assert result.input_tokens == 5
    assert result.output_tokens is None
    assert result.has_reported_usage is False
    assert result.usage_status == "partial"


def test_header_request_id_is_used_when_body_has_none(monkeypatch):
    from model_council.providers import openai_provider

    monkeypatch.setattr(
        openai_provider,
        "post_json_response",
        lambda *args, **kwargs: ProviderHTTPResponse(
            data={"choices": [{"message": {"content": "answer"}}]},
            request_id="header-request-7",
        ),
    )
    result = openai_provider.OpenAIProvider(api_key="test-key").complete_with_metadata(REQUEST)
    assert result.request_id == "header-request-7"


def test_invalid_usage_count_fails_closed(monkeypatch):
    from model_council.providers import openai_provider
    from model_council.providers.errors import ProviderResponseError

    monkeypatch.setattr(
        openai_provider,
        "post_json_response",
        lambda *args, **kwargs: ProviderHTTPResponse(
            data={"choices": [{"message": {"content": "answer"}}],
                  "usage": {"prompt_tokens": True, "completion_tokens": 3}}
        ),
    )
    with pytest.raises(ProviderResponseError):
        openai_provider.OpenAIProvider(api_key="test-key").complete_with_metadata(REQUEST)


def test_ollama_provider_extracts_native_usage(monkeypatch):
    from model_council.providers import ollama_provider

    response = httpx.Response(
        200,
        json={"message": {"content": "local answer"}, "prompt_eval_count": 18,
              "eval_count": 7, "created_at": "2026-11-30T12:00:00Z",
              "done_reason": "stop"},
        request=httpx.Request("POST", "http://localhost:11434/api/chat"),
    )
    monkeypatch.setattr(ollama_provider.httpx, "post", lambda *args, **kwargs: response)
    result = ollama_provider.OllamaProvider().complete_with_metadata(REQUEST)
    assert result.text == "local answer"
    assert (result.input_tokens, result.output_tokens) == (18, 7)
    assert result.request_id is None
    assert result.has_reported_usage is True
    assert result.usage_status == "complete"


def test_http_helper_preserves_request_id_header(monkeypatch):
    from model_council.providers import http as provider_http

    response = httpx.Response(
        200,
        json={"ok": True},
        headers={"x-request-id": "req-header"},
        request=httpx.Request("POST", "https://example.invalid"),
    )
    monkeypatch.setattr(provider_http.httpx, "post", lambda *args, **kwargs: response)
    result = provider_http.post_json_response(
        "https://example.invalid", headers={}, payload={}, timeout=1
    )
    assert result.data == {"ok": True}
    assert result.request_id == "req-header"


def test_legacy_complete_uses_one_provider_http_request(monkeypatch):
    from model_council.providers import openai_provider

    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        return ProviderHTTPResponse(
            data={
                "id": "single-call",
                "choices": [{"message": {"content": "answer"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            }
        )

    monkeypatch.setattr(openai_provider, "post_json_response", fake_post)
    provider = openai_provider.OpenAIProvider(api_key="test-key")

    assert provider.complete(REQUEST) == "answer"
    assert len(calls) == 1
