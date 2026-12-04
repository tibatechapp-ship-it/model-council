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
from model_council.engine.execution_store import (
    SQLiteExecutionStore,
    management_plan_hash,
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
    """Observed result, lifecycle snapshot, and optional durable store handle."""

    snapshot: ExecutionSnapshot
    result: object | None
    ledger: ExecutionLedger
    error: str | None = None
    store: SQLiteExecutionStore | None = None
    plan_hash: str | None = None


class ExecutionController:
    """Execute only plans that map exactly to the existing public runtime."""

    def __init__(
        self,
        registry: ProviderRegistry | None = None,
        store: SQLiteExecutionStore | None = None,
    ) -> None:
        self.registry = registry or ProviderRegistry()
        self.store = store

    def _persist(
        self,
        ledger: ExecutionLedger,
        plan_hash: str,
        *,
        create: bool = False,
    ) -> None:
        if self.store is None:
            return
        snapshot = ledger.snapshot()
        if create:
            self.store.create(snapshot, plan_hash=plan_hash)
        else:
            self.store.append(snapshot, plan_hash=plan_hash)

    def execute(
        self,
        question: str,
        profile: TaskProfile,
        plan: ManagementPlan,
        policy: PlanPolicy,
        *,
        human_privacy_approved: bool = False,
    ) -> ExecutionOutcome:
        """Run the council protocol as one observed atomic phase.

        ProtocolRunner does not expose independently callable phase boundaries.
        Only [council_protocol, decision_gate] is executable. Confidential and
        restricted data require an explicit human privacy approval assertion
        before provider resolution. Provider call counts and token usage remain
        unknown; only elapsed wall time is measured. If a store is configured,
        every observed ledger transition is committed before execution proceeds
        or an outcome is returned.
        """
        if not isinstance(question, str):
            raise ValueError("Question must be text.")
        question = question.strip()
        if not 3 <= len(question) <= 20000:
            raise ValueError("Question must contain between 3 and 20000 characters.")
        validation = validate_management_plan(profile, plan, policy)
        if not validation.accepted:
            raise PlanRejectedError(validation.errors)
        if not isinstance(human_privacy_approved, bool):
            raise ValueError("human_privacy_approved must be a boolean.")
        sensitive_data = profile.privacy_class in {"confidential", "restricted"}
        if sensitive_data and not human_privacy_approved:
            raise PlanRejectedError([
                "Confidential or restricted data requires explicit human privacy "
                "approval before any provider is resolved or called."
            ])
        if human_privacy_approved and not sensitive_data:
            raise ValueError(
                "Human privacy approval is only accepted for confidential "
                "or restricted data."
            )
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
        ledger = ExecutionLedger(profile, plan, policy)
        if sensitive_data:
            ledger.record_human_privacy_approval()
        digest = management_plan_hash(plan)
        # Persist the privacy decision before resolving any configured provider.
        self._persist(ledger, digest, create=True)
        try:
            council = build_council_from_plan(
                profile,
                plan,
                policy,
                registry=self.registry,
                config=DeliberationConfig(
                    max_duration_seconds=float(plan.max_wall_time_seconds)
                ),
            )
        except Exception as exc:  # noqa: BLE001 - provider-resolution boundary
            snapshot = ledger.fail(
                f"Provider resolution failed: {type(exc).__name__}; details redacted."
            )
            self._persist(ledger, digest)
            raise
        # Durable RUNNING transition must commit before provider work.
        ledger.start()
        self._persist(ledger, digest)
        started = monotonic()
        try:
            result = council.deliberate(question)
        except Exception as exc:  # noqa: BLE001 - runtime/provider boundary
            snapshot = ledger.fail(
                f"Runtime failed: {type(exc).__name__}; details redacted."
            )
            self._persist(ledger, digest)
            return ExecutionOutcome(
                snapshot=snapshot,
                result=None,
                ledger=ledger,
                error=f"runtime_failed:{type(exc).__name__}",
                store=self.store,
                plan_hash=digest,
            )

        elapsed = monotonic() - started
        usage_snapshot = ledger.record_usage(elapsed_seconds=elapsed)
        self._persist(ledger, digest)
        if usage_snapshot.status is ExecutionStatus.BLOCKED:
            return ExecutionOutcome(
                snapshot=usage_snapshot,
                result=result,
                ledger=ledger,
                store=self.store,
                plan_hash=digest,
            )
        if getattr(getattr(result, "status", None), "value", None) != "completed":
            snapshot = ledger.fail(
                "Council protocol returned a non-completed result; "
                "partial output is not treated as successful execution."
            )
            self._persist(ledger, digest)
            return ExecutionOutcome(
                snapshot=snapshot,
                result=result,
                ledger=ledger,
                error="protocol_not_completed",
                store=self.store,
                plan_hash=digest,
            )
        governance = getattr(result, "governance", None)
        if governance is None and plan.governance_assignments:
            ledger.human_approval_required = True
        elif governance is not None:
            governance_status = (
                governance.get("status") if isinstance(governance, dict) else None
            )
            if governance_status == "blocked":
                snapshot = ledger.block(
                    "Independent governance gate returned blocked."
                )
                self._persist(ledger, digest)
                return ExecutionOutcome(
                    snapshot=snapshot,
                    result=result,
                    ledger=ledger,
                    error="governance_blocked",
                    store=self.store,
                    plan_hash=digest,
                )
            if governance_status != "provisional_pass":
                ledger.human_approval_required = True
        ledger.record_phase_completed("council_protocol")
        self._persist(ledger, digest)
        snapshot = ledger.record_phase_completed("decision_gate")
        self._persist(ledger, digest)
        return ExecutionOutcome(
            snapshot=snapshot,
            result=result,
            ledger=ledger,
            store=self.store,
            plan_hash=digest,
        )

    @staticmethod
    def decide(outcome: ExecutionOutcome, approved: bool) -> ExecutionSnapshot:
        """Apply and persist an explicit human decision at the decision gate."""
        snapshot = outcome.ledger.record_human_approval(approved)
        if outcome.store is not None and outcome.plan_hash is not None:
            outcome.store.append(snapshot, plan_hash=outcome.plan_hash)
        return snapshot
