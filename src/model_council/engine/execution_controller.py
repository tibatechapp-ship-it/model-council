"""Runtime controller for the currently supported atomic council protocol."""
from __future__ import annotations

from dataclasses import dataclass
from time import monotonic

from model_council.engine.config import DeliberationConfig
from model_council.engine.execution import (
    ExecutionLedger,
    ExecutionSnapshot,
    ExecutionStatus,
)
from model_council.engine.orchestration import (
    ManagementPlan,
    PlanPolicy,
    PlanRejectedError,
    TaskProfile,
    build_council_from_plan,
    validate_management_plan,
)
from model_council.providers import ProviderRegistry


@dataclass(frozen=True)
class ExecutionOutcome:
    """Observed result, lifecycle snapshot, and in-memory approval handle."""

    snapshot: ExecutionSnapshot
    result: object | None
    ledger: ExecutionLedger
    error: str | None = None


class ExecutionController:
    """Execute only plans that map exactly to the existing public runtime."""

    def __init__(self, registry: ProviderRegistry | None = None) -> None:
        self.registry = registry or ProviderRegistry()

    def execute(
        self,
        question: str,
        profile: TaskProfile,
        plan: ManagementPlan,
        policy: PlanPolicy,
    ) -> ExecutionOutcome:
        """Run the complete council protocol as one observed atomic phase.

        ProtocolRunner does not expose independently callable phase boundaries.
        Only [council_protocol, decision_gate] is executable. Provider call
        counts and token usage remain unknown; only elapsed wall time is measured.
        """
        if not isinstance(question, str):
            raise ValueError("Question must be text.")
        question = question.strip()
        if not 3 <= len(question) <= 20000:
            raise ValueError("Question must contain between 3 and 20000 characters.")
        validation = validate_management_plan(profile, plan, policy)
        if not validation.accepted:
            raise PlanRejectedError(validation.errors)
        if plan.phase_order != ["council_protocol", "decision_gate"]:
            raise PlanRejectedError([
                "Unsupported execution graph: only council_protocol followed "
                "by decision_gate is currently executable."
            ])
        if plan.max_cost_usd is not None or policy.max_cost_usd is not None:
            raise PlanRejectedError([
                "USD cost ceilings cannot be executed until this runtime receives "
                "authoritative billing telemetry."
            ])
        council = build_council_from_plan(
            profile,
            plan,
            policy,
            registry=self.registry,
            config=DeliberationConfig(
                max_duration_seconds=float(plan.max_wall_time_seconds)
            ),
        )
        ledger = ExecutionLedger(profile, plan, policy)
        ledger.start()
        started = monotonic()
        try:
            result = council.deliberate(question)
        except Exception as exc:  # noqa: BLE001 - runtime/provider boundary
            snapshot = ledger.fail(
                f"Runtime failed: {type(exc).__name__}; details redacted."
            )
            return ExecutionOutcome(
                snapshot=snapshot,
                result=None,
                ledger=ledger,
                error=f"runtime_failed:{type(exc).__name__}",
            )

        elapsed = monotonic() - started
        usage_snapshot = ledger.record_usage(elapsed_seconds=elapsed)
        if usage_snapshot.status is ExecutionStatus.BLOCKED:
            return ExecutionOutcome(
                snapshot=usage_snapshot, result=result, ledger=ledger
            )
        if getattr(getattr(result, "status", None), "value", None) != "completed":
            snapshot = ledger.fail(
                "Council protocol returned a non-completed result; "
                "partial output is not treated as successful execution."
            )
            return ExecutionOutcome(
                snapshot=snapshot,
                result=result,
                ledger=ledger,
                error="protocol_not_completed",
            )
        governance = getattr(result, "governance", None)
        if governance is None and plan.governance_assignments:
            # A required governance team that emits no report is incomplete.
            ledger.human_approval_required = True
        elif governance is not None:
            governance_status = (
                governance.get("status") if isinstance(governance, dict) else None
            )
            if governance_status == "blocked":
                snapshot = ledger.block(
                    "Independent governance gate returned blocked."
                )
                return ExecutionOutcome(
                    snapshot=snapshot,
                    result=result,
                    ledger=ledger,
                    error="governance_blocked",
                )
            if governance_status != "provisional_pass":
                # Missing, malformed, or review_required governance output
                # must never be silently treated as a pass.
                ledger.human_approval_required = True
        ledger.record_phase_completed("council_protocol")
        snapshot = ledger.record_phase_completed("decision_gate")
        return ExecutionOutcome(
            snapshot=snapshot, result=result, ledger=ledger
        )

    @staticmethod
    def decide(outcome: ExecutionOutcome, approved: bool) -> ExecutionSnapshot:
        """Apply an explicit human decision at the ledger's decision gate."""
        return outcome.ledger.record_human_approval(approved)
