"""Deterministic execution ledger for approved management plans.

This module records lifecycle and resource facts only. It does not invoke
providers, execute tools, or treat a model's proposed phase as permission.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal
from uuid import uuid4

from pydantic import Field

from model_council.engine.orchestration import (
    ManagementPlan,
    PlanPolicy,
    PlanRejectedError,
    PlanValidation,
    StrictModel,
    TaskProfile,
    validate_management_plan,
)


class ExecutionStatus(str, Enum):
    CREATED = "created"
    RUNNING = "running"
    AWAITING_HUMAN = "awaiting_human"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"


class UsageRecord(StrictModel):
    # None means the runtime has no authoritative observation for this metric.
    provider_calls: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)
    elapsed_seconds: float | None = Field(default=None, ge=0)


class ExecutionEvent(StrictModel):
    sequence: int = Field(ge=1)
    event_type: Literal[
        "created", "started", "phase_completed", "usage_recorded",
        "human_privacy_approval_granted",
        "human_approval_granted", "human_approval_denied",
        "completed", "blocked", "failed",
    ]
    phase: str | None = None
    detail: str = Field(default="", max_length=1000)
    timestamp: datetime


class ExecutionSnapshot(StrictModel):
    execution_id: str
    status: ExecutionStatus
    current_phase_index: int
    usage: UsageRecord
    events: list[ExecutionEvent]
    human_approval_required: bool
    human_approved: bool


class ExecutionLedger:
    """Fail-closed, in-memory lifecycle ledger for one validated plan.

    Persistence and provider execution are deliberately separate follow-up
    concerns. A ledger instance is not a durable audit store.
    """

    def __init__(
        self,
        profile: TaskProfile,
        plan: ManagementPlan,
        policy: PlanPolicy,
        *,
        execution_id: str | None = None,
    ) -> None:
        validation: PlanValidation = validate_management_plan(profile, plan, policy)
        if not validation.accepted:
            raise PlanRejectedError(validation.errors)
        self.profile = profile
        self.plan = plan
        self.policy = policy
        self.execution_id = execution_id or str(uuid4())
        self.status = ExecutionStatus.CREATED
        self.current_phase_index = -1
        self.usage = UsageRecord()
        self.human_approval_required = profile.stakes in {"high", "critical"}
        self.human_approved = False
        self.events: list[ExecutionEvent] = []
        self._append(
            "created",
            detail="Validated plan accepted; no provider work performed.",
        )

    def _append(
        self, event_type: str, *, phase: str | None = None, detail: str = ""
    ) -> None:
        self.events.append(ExecutionEvent(
            sequence=len(self.events) + 1,
            event_type=event_type,
            phase=phase,
            detail=detail,
            timestamp=datetime.now(timezone.utc),
        ))

    def record_human_privacy_approval(self) -> ExecutionSnapshot:
        """Record explicit human approval before sensitive data is disclosed.

        The caller is responsible for obtaining the human decision. This event
        is only valid before the execution enters RUNNING.
        """
        if self.status is not ExecutionStatus.CREATED:
            raise ValueError(
                "Privacy approval must be recorded before execution starts."
            )
        if self.profile.privacy_class not in {"confidential", "restricted"}:
            raise ValueError(
                "Pre-execution privacy approval is only used for sensitive data."
            )
        if any(
            event.event_type == "human_privacy_approval_granted"
            for event in self.events
        ):
            raise ValueError("Privacy approval can only be recorded once.")
        self._append(
            "human_privacy_approval_granted",
            detail=(
                "Human approved disclosure of "
                f"{self.profile.privacy_class} data to the configured providers."
            ),
        )
        return self.snapshot()

    def start(self) -> ExecutionSnapshot:
        if self.status is not ExecutionStatus.CREATED:
            raise ValueError("Execution can only be started once.")
        self.status = ExecutionStatus.RUNNING
        self._append("started")
        return self.snapshot()

    def record_phase_completed(self, phase: str) -> ExecutionSnapshot:
        if self.status is not ExecutionStatus.RUNNING:
            raise ValueError("A phase can only complete while execution is running.")
        expected_index = self.current_phase_index + 1
        if expected_index >= len(self.plan.phase_order):
            raise ValueError("No phases remain in this plan.")
        expected = self.plan.phase_order[expected_index]
        if phase != expected:
            raise ValueError(f"Out-of-order phase: expected {expected}.")
        self.current_phase_index = expected_index
        self._append("phase_completed", phase=phase)
        if phase == "decision_gate":
            if (
                (
                    self.plan.max_cost_usd is not None
                    or self.policy.max_cost_usd is not None
                )
                and self.usage.cost_usd is None
            ):
                self.status = ExecutionStatus.BLOCKED
                self._append(
                    "blocked",
                    detail=(
                        "USD budget cannot be verified: authoritative cost "
                        "telemetry is unknown."
                    ),
                )
                return self.snapshot()
            self.status = (
                ExecutionStatus.AWAITING_HUMAN
                if self.human_approval_required and not self.human_approved
                else ExecutionStatus.COMPLETED
            )
            if self.status is ExecutionStatus.COMPLETED:
                self._append("completed")
        return self.snapshot()

    def record_usage(
        self,
        *,
        provider_calls: int | None = None,
        total_tokens: int | None = None,
        cost_usd: float | None = None,
        elapsed_seconds: float | None = None,
    ) -> ExecutionSnapshot:
        if self.status is not ExecutionStatus.RUNNING:
            raise ValueError("Usage can only be recorded while execution is running.")
        deltas = {
            "provider_calls": provider_calls,
            "total_tokens": total_tokens,
            "cost_usd": cost_usd,
            "elapsed_seconds": elapsed_seconds,
        }
        if any(value is not None and value < 0 for value in deltas.values()):
            raise ValueError("Usage deltas cannot be negative.")
        updated_values = {}
        for field_name, delta in deltas.items():
            current = getattr(self.usage, field_name)
            updated_values[field_name] = (
                (current or 0) + delta if delta is not None else current
            )
        updated = UsageRecord(**updated_values)
        violations = []
        if (
            updated.provider_calls is not None
            and updated.provider_calls > self.plan.max_provider_calls
        ):
            violations.append("provider-call ceiling exceeded")
        if (
            updated.total_tokens is not None
            and updated.total_tokens > self.plan.max_total_tokens
        ):
            violations.append("token ceiling exceeded")
        if (
            updated.elapsed_seconds is not None
            and updated.elapsed_seconds > self.plan.max_wall_time_seconds
        ):
            violations.append("wall-time ceiling exceeded")
        if self.plan.max_cost_usd is not None:
            if (
                not self.policy.cost_accounting_enforced
                or self.policy.max_cost_usd is None
            ):
                violations.append("USD accounting is not enforceable")
            elif updated.cost_usd is not None and updated.cost_usd > min(
                self.plan.max_cost_usd, self.policy.max_cost_usd
            ):
                violations.append("USD cost ceiling exceeded")
        elif (
            self.policy.cost_accounting_enforced
            and self.policy.max_cost_usd is not None
            and updated.cost_usd is not None
            and updated.cost_usd > self.policy.max_cost_usd
        ):
            violations.append("USD policy cost ceiling exceeded")
        if violations:
            self.status = ExecutionStatus.BLOCKED
            self._append("blocked", detail="; ".join(violations))
            return self.snapshot()
        self.usage = updated
        self._append("usage_recorded", detail=(
            f"provider_calls={updated.provider_calls}; "
            f"tokens={updated.total_tokens}; cost_usd={updated.cost_usd}; "
            f"elapsed_seconds={updated.elapsed_seconds}"
        ))
        return self.snapshot()

    def block(self, reason: str) -> ExecutionSnapshot:
        """Stop an active execution after a deterministic policy gate blocks."""
        if self.status not in {ExecutionStatus.RUNNING, ExecutionStatus.CREATED}:
            raise ValueError("Only active executions can be blocked.")
        self.status = ExecutionStatus.BLOCKED
        self._append("blocked", detail=reason[:1000])
        return self.snapshot()

    def record_human_approval(self, approved: bool) -> ExecutionSnapshot:
        if self.status is not ExecutionStatus.AWAITING_HUMAN:
            raise ValueError("Human approval is only accepted at the decision gate.")
        if approved:
            self.human_approved = True
            self.status = ExecutionStatus.COMPLETED
            self._append("human_approval_granted")
            self._append("completed")
        else:
            self.status = ExecutionStatus.BLOCKED
            self._append("human_approval_denied")
            self._append("blocked", detail="Human approval denied.")
        return self.snapshot()

    def fail(self, reason: str) -> ExecutionSnapshot:
        if self.status not in {ExecutionStatus.RUNNING, ExecutionStatus.CREATED}:
            raise ValueError("Only active executions can fail.")
        self.status = ExecutionStatus.FAILED
        self._append("failed", detail=reason[:1000])
        return self.snapshot()

    def snapshot(self) -> ExecutionSnapshot:
        return ExecutionSnapshot(
            execution_id=self.execution_id,
            status=self.status,
            current_phase_index=self.current_phase_index,
            usage=self.usage,
            events=list(self.events),
            human_approval_required=self.human_approval_required,
            human_approved=self.human_approved,
        )
