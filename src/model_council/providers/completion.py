"""Typed completion telemetry returned by model providers.

Usage values are optional because providers and compatibility endpoints do not
all expose token accounting. Missing values must remain missing; callers must
never estimate them and label the estimate as provider-reported usage.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProviderCompletion(BaseModel):
    """One provider response plus only telemetry actually observed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    request_id: str | None = None
    usage_source: Literal["provider_reported", "unavailable"] = "unavailable"

    @property
    def has_reported_usage(self) -> bool:
        """Whether both token counts were explicitly supplied by the provider."""
        return (
            self.usage_source == "provider_reported"
            and self.input_tokens is not None
            and self.output_tokens is not None
        )
