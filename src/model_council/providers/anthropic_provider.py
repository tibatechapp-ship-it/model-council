"""Anthropic provider (Messages API)."""

from __future__ import annotations

import os

from model_council.providers.base import CompletionRequest, ModelProvider
from model_council.providers.completion import ProviderCompletion
from model_council.providers.errors import ProviderResponseError
from model_council.providers.http import post_json_response
from model_council.providers.telemetry import completion_with_usage

DEFAULT_BASE_URL = "https://api.anthropic.com"


class AnthropicProvider(ModelProvider):
    name = "anthropic"
    label = "Anthropic (Messages API)"
    env_var = "ANTHROPIC_API_KEY"
    default_model = "claude-3-5-haiku-latest"

    def __init__(
        self,
        model: str | None = None,
        timeout: float | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ):
        super().__init__(model=model, timeout=timeout)
        self.api_key = api_key or os.environ.get(self.env_var, "").strip()
        self.base_url = (
            base_url or os.environ.get("ANTHROPIC_BASE_URL", "").strip()
            or DEFAULT_BASE_URL
        ).rstrip("/")

    def is_available(self) -> bool:
        return bool(self.api_key)

    def complete(self, request: CompletionRequest) -> str:
        return self.complete_with_metadata(request).text

    def complete_with_metadata(
        self, request: CompletionRequest
    ) -> ProviderCompletion:
        self.require_available()
        response = post_json_response(
            f"{self.base_url}/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            payload={
                "model": self.model,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
                "system": request.system,
                "messages": [{"role": "user", "content": request.user}],
            },
            timeout=self.timeout or 60.0,
        )
        data = response.data
        try:
            blocks = data["content"]
            text = "".join(
                str(block.get("text", "")) for block in blocks
            )
        except (KeyError, TypeError, AttributeError) as exc:
            raise ProviderResponseError(
                "Anthropic response missing content blocks."
            ) from exc
        usage = data.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        return completion_with_usage(
            text=text.strip(),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            request_id=data.get("id") or response.request_id,
            finish_reason=data.get("stop_reason"),
        )
