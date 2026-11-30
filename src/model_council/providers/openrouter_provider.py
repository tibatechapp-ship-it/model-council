"""OpenRouter provider (OpenAI-compatible router for many models)."""

from __future__ import annotations

import os

from model_council.providers.base import CompletionRequest, ModelProvider
from model_council.providers.errors import ProviderResponseError
from model_council.providers.http import post_json_response
from model_council.providers.completion import ProviderCompletion
from model_council.providers.telemetry import completion_with_usage

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterProvider(ModelProvider):
    name = "openrouter"
    label = "OpenRouter (multi-provider router)"
    env_var = "OPENROUTER_API_KEY"
    default_model = "openai/gpt-4o-mini"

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
            base_url or os.environ.get("OPENROUTER_BASE_URL", "").strip()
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
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        response = post_json_response(
            f"{self.base_url}/chat/completions",
            headers=headers,
            payload={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": request.user},
                ],
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
            },
            timeout=self.timeout or 60.0,
        )
        data = response.data
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderResponseError(
                "OpenRouter response missing choices[0].message.content."
            ) from exc
        usage = data.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        return completion_with_usage(
            text=str(content or "").strip(),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            request_id=data.get("id") or response.request_id,
            finish_reason=choice.get("finish_reason"),
        )
