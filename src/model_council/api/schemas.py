"""Request/response payloads of the REST API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from model_council.domain.models import CouncilStatus
from model_council.providers import parse_member_spec


class DeliberationCreateRequest(BaseModel):
    """Body of ``POST /v1/deliberations``.

    ``members`` accepts compact specs such as ``"openai:gpt-4o-mini"``.
    When omitted, the offline demo council is used so the endpoint is
    always callable, even with no provider keys configured.
    """

    question: str = Field(min_length=3, max_length=20000)
    members: list[str] | None = Field(default=None, max_length=10)
    rounds: int = Field(default=1, ge=0, le=2)
    timeout: float = Field(default=30.0, gt=0, le=60)
    max_duration_seconds: float = Field(default=180.0, gt=0, le=180)
    temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, gt=0, le=4096)
    metadata: dict[str, str] = Field(default_factory=dict, max_length=32)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, str]) -> dict[str, str]:
        for key, item in value.items():
            if len(key) > 64:
                raise ValueError("metadata keys must be at most 64 characters")
            if len(item) > 512:
                raise ValueError("metadata values must be at most 512 characters")
        return value

    @field_validator("members")
    @classmethod
    def validate_members(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return value
        if not value:
            raise ValueError("members must not be empty when provided")
        for spec in value:
            try:
                parse_member_spec(spec)
            except ValueError as exc:
                raise ValueError(str(exc)) from exc
        return value

    @model_validator(mode="after")
    def validate_resource_budget(self) -> DeliberationCreateRequest:
        default_members = ["echo:optimist", "echo:skeptic", "echo:pragmatist"]
        member_count = len(self.members or default_members)
        # Upper-bound generated tokens across POSITION, CRITIQUE, REVISE rounds,
        # and VOTE. This is a conservative token ceiling, not a currency estimate.
        phase_calls_per_member = 2 + (2 * self.rounds)
        estimated_tokens = member_count * self.max_tokens * phase_calls_per_member
        if estimated_tokens > 100_000:
            raise ValueError(
                "Request exceeds the 100000-token estimated council budget; "
                "reduce members, rounds, or max_tokens."
            )
        return self


class DeliberationListEntry(BaseModel):
    council_id: str
    question: str
    status: CouncilStatus
    winner: str | None = None
    consensus_score: float = 0.0
    created_at: datetime
