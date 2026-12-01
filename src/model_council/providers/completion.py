"""Typed completion telemetry returned by model providers.

Usage values are optional because providers and compatibility endpoints do not
all expose token accounting. Missing values must remain missing.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProviderCompletion(BaseModel):
    """One provider response plus only telemetry actually observed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    input_tokens: int | None = Field(default=None, strict=True, ge=0)
    output_tokens: int | None = Field(default=None, strict=True, ge=0)
    request_id: str | None = None
    finish_reason: str | None = None
    usage_source: Literal["provider_reported", "unavailable"] = "unavailable"

    @property
    def usage_status(self) -> Literal["complete", "partial", "unavailable"]:
        """Describe whether both, one, or neither token count was reported."""
        if self.input_tokens is not None and self.output_tokens is not None:
            return "complete"
        if self.input_tokens is not None or self.output_tokens is not None:
            return "partial"
        return "unavailable"

    @property
    def has_reported_usage(self) -> bool:
        """Whether both token counts were explicitly supplied by the provider."""
        return (
            self.usage_source == "provider_reported"
            and self.input_tokens is not None
            and self.output_tokens is not None
        )
