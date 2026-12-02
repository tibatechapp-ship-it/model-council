"""Tests for the observed atomic execution controller."""
from types import SimpleNamespace

import pytest

from model_council.engine.execution import ExecutionStatus
from model_council.engine.execution_controller import ExecutionController
from model_council.engine.execution_store import SQLiteExecutionStore
from model_council.engine.orchestration import (
    CandidateMember,
    ManagementPlan,
    PlanPolicy,
    PlanRejectedError,
    RoleAssignment,
    TaskProfile,
)


def make_inputs(stakes="low"):
    profile = TaskProfile(
        objective="Assess a bounded software change.",
        domain="engineering",
        stakes=stakes,
        privacy_class="public",
        required_roles=["reviewer"],
    )
    policy = PlanPolicy(
        allowed_members=[
            CandidateMember(member_id="m1", provider_family="echo", model_id="optimist")
        ],
        allowed_roles=["reviewer"],
        max_wall_time_seconds=30,
        max_provider_calls=10,
        max_total_tokens=1000,
    )
    plan = ManagementPlan(
        rationale="Run the currently supported council protocol.",
        assignments=[{"role": "reviewer", "member_id": "m1"}],
        phase_order=["council_protocol", "decision_gate"],
        max_wall_time_seconds=20,
        max_provider_calls=8,
        max_total_tokens=800,
        stop_conditions=["Stop if the runtime fails."],
    )
    return profile, plan, policy


def fake_completed_council(monkeypatch, status="completed", governance=None):
    class FakeCouncil:
        def deliberate(self, question):
            return SimpleNamespace(
                status=SimpleNamespace(value=status),
                question=question,
                governance=governance,
            )
    monkeypatch.setattr(
        "model_council.engine.execution_controller.build_council_from_plan",
        lambda *args, **kwargs: FakeCouncil(),
    )


def test_controller_records_only_observed_atomic_protocol(monkeypatch):
    profile, plan, policy = make_inputs()
    fake_completed_council(monkeypatch)
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.result.question == "Review this change."
    assert outcome.snapshot.status is ExecutionStatus.COMPLETED
    completed = [
        e.phase for e in outcome.snapshot.events
        if e.event_type == "phase_completed"
    ]
    assert completed == ["council_protocol", "decision_gate"]
    usage = [
        e for e in outcome.snapshot.events if e.event_type == "usage_recorded"
    ]
    assert len(usage) == 1
    assert outcome.snapshot.usage.provider_calls is None
    assert outcome.snapshot.usage.total_tokens is None



def test_confidential_data_requires_approval_before_provider_resolution():
    profile, plan, policy = make_inputs()
    profile = profile.model_copy(update={"privacy_class": "confidential"})

    class CountingRegistry:
        resolutions = 0

        def get(self, *args, **kwargs):
            self.resolutions += 1
            raise AssertionError("provider must not be resolved")

    registry = CountingRegistry()
    with pytest.raises(PlanRejectedError, match="before any provider"):
        ExecutionController(registry).execute(
            "Review this change.", profile, plan, policy
        )
    assert registry.resolutions == 0


def test_restricted_data_approval_is_audited_before_execution(monkeypatch):
    profile, plan, policy = make_inputs()
    profile = profile.model_copy(update={"privacy_class": "restricted"})
    fake_completed_council(monkeypatch)

    outcome = ExecutionController().execute(
        "Review this change.",
        profile,
        plan,
        policy,
        human_privacy_approved=True,
    )

    event_types = [event.event_type for event in outcome.snapshot.events]
    assert event_types[:3] == [
        "created",
        "human_privacy_approval_granted",
        "started",
    ]
    assert outcome.snapshot.status is ExecutionStatus.COMPLETED


def test_privacy_approval_flag_is_rejected_for_public_data():
    profile, plan, policy = make_inputs()
    with pytest.raises(ValueError, match="only accepted for confidential"):
        ExecutionController().execute(
            "Review this change.",
            profile,
            plan,
            policy,
            human_privacy_approved=True,
        )


def test_high_stakes_waits_for_explicit_human_decision(monkeypatch):
    profile, plan, policy = make_inputs("high")
    fake_completed_council(monkeypatch)
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.AWAITING_HUMAN
    assert ExecutionController.decide(outcome, True).status is ExecutionStatus.COMPLETED


def test_human_denial_blocks_execution(monkeypatch):
    profile, plan, policy = make_inputs("critical")
    fake_completed_council(monkeypatch)
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert ExecutionController.decide(outcome, False).status is ExecutionStatus.BLOCKED


def test_unsupported_phase_graph_rejected_before_provider_resolution():
    profile, plan, policy = make_inputs()
    bad = plan.model_copy(update={
        "phase_order": ["independent_positions", "red_team", "decision_gate"]
    })
    class CountingRegistry:
        calls = 0
        def get(self, *args, **kwargs):
            self.calls += 1
            raise AssertionError("must not resolve providers")
    registry = CountingRegistry()
    with pytest.raises(PlanRejectedError, match="Unsupported execution graph"):
        ExecutionController(registry).execute(
            "Review this change.", profile, bad, policy
        )
    assert registry.calls == 0


def test_runtime_failure_is_not_recorded_as_completed(monkeypatch):
    profile, plan, policy = make_inputs()
    class FakeCouncil:
        def deliberate(self, question):
            raise TimeoutError("sensitive provider details")
    monkeypatch.setattr(
        "model_council.engine.execution_controller.build_council_from_plan",
        lambda *args, **kwargs: FakeCouncil(),
    )
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.FAILED
    assert outcome.snapshot.events[-1].event_type == "failed"
    assert outcome.result is None
    assert "sensitive" not in (outcome.error or "")


def test_partial_protocol_result_is_not_marked_completed(monkeypatch):
    profile, plan, policy = make_inputs()
    fake_completed_council(monkeypatch, status="partial")
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.FAILED
    assert outcome.error == "protocol_not_completed"

def test_usd_cap_is_rejected_until_authoritative_billing_is_available():
    profile, plan, policy = make_inputs()
    plan = plan.model_copy(update={"max_cost_usd": 2.0})
    policy = policy.model_copy(update={
        "cost_accounting_enforced": True,
        "max_cost_usd": 3.0,
    })
    with pytest.raises(PlanRejectedError, match="authoritative billing telemetry"):
        ExecutionController().execute(
            "Review this change.", profile, plan, policy
        )



def test_governance_blocked_prevents_execution_completion(monkeypatch):
    profile, plan, policy = make_inputs()
    fake_completed_council(
        monkeypatch, governance={"status": "blocked"}
    )
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.BLOCKED
    assert outcome.error == "governance_blocked"


def test_governance_review_required_forces_human_gate(monkeypatch):
    profile, plan, policy = make_inputs("low")
    fake_completed_council(
        monkeypatch, governance={"status": "review_required"}
    )
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.AWAITING_HUMAN
    assert ExecutionController.decide(outcome, True).status is ExecutionStatus.COMPLETED


def test_missing_governance_status_fails_closed_to_human_gate(monkeypatch):
    profile, plan, policy = make_inputs("low")
    fake_completed_council(monkeypatch, governance={})
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.AWAITING_HUMAN



def test_missing_required_governance_report_forces_human_gate(monkeypatch):
    profile, plan, policy = make_inputs("low")
    governance_roles = [
        "chair", "red_team", "evidence_auditor",
        "methodology_auditor", "security_cost_auditor",
    ]
    governance_members = [
        CandidateMember(
            member_id=f"governance-{index}",
            provider_family="echo",
            model_id="optimist",
        )
        for index, _ in enumerate(governance_roles)
    ]
    policy = policy.model_copy(update={
        "allowed_members": list(policy.allowed_members) + governance_members
    })
    profile = profile.model_copy(update={
        "required_governance_roles": governance_roles
    })
    plan = plan.model_copy(update={
        "governance_assignments": [
            RoleAssignment(role=role, member_id=f"governance-{index}")
            for index, role in enumerate(governance_roles)
        ]
    })
    fake_completed_council(monkeypatch, governance=None)
    outcome = ExecutionController().execute(
        "Review this change.", profile, plan, policy
    )
    assert outcome.snapshot.status is ExecutionStatus.AWAITING_HUMAN



def test_invalid_question_is_rejected_before_provider_resolution():
    profile, plan, policy = make_inputs()

    class CountingRegistry:
        calls = 0
        def get(self, *args, **kwargs):
            self.calls += 1
            raise AssertionError("invalid question must not resolve providers")

    registry = CountingRegistry()
    with pytest.raises(ValueError, match="between 3 and 20000"):
        ExecutionController(registry).execute("  ", profile, plan, policy)
    assert registry.calls == 0



def test_controller_runs_the_real_offline_echo_protocol():
    profile = TaskProfile(
        objective="Assess whether the feature is ready for release.",
        domain="software_engineering",
        stakes="low",
        privacy_class="public",
        required_roles=["analyst", "critic", "reviewer"],
    )
    members = [
        CandidateMember(
            member_id="optimist",
            provider_family="echo",
            model_id="optimist",
        ),
        CandidateMember(
            member_id="skeptic",
            provider_family="echo",
            model_id="skeptic",
        ),
        CandidateMember(
            member_id="pragmatist",
            provider_family="echo",
            model_id="pragmatist",
        ),
    ]
    policy = PlanPolicy(
        allowed_members=members,
        allowed_roles=["analyst", "critic", "reviewer"],
        max_wall_time_seconds=60,
        max_provider_calls=30,
        max_total_tokens=10000,
    )
    plan = ManagementPlan(
        rationale="Run the actual offline council protocol.",
        assignments=[
            {"role": "analyst", "member_id": "optimist"},
            {"role": "critic", "member_id": "skeptic"},
            {"role": "reviewer", "member_id": "pragmatist"},
        ],
        phase_order=["council_protocol", "decision_gate"],
        max_wall_time_seconds=50,
        max_provider_calls=25,
        max_total_tokens=9000,
        stop_conditions=["Stop if the protocol fails."],
    )

    outcome = ExecutionController().execute(
        "Assess this release candidate.", profile, plan, policy
    )

    assert outcome.result.status.value == "completed"
    assert len(outcome.result.positions) == 3
    assert len(outcome.result.ballots) == 3
    assert outcome.snapshot.status is ExecutionStatus.COMPLETED
    assert outcome.snapshot.usage.elapsed_seconds is not None
    assert outcome.snapshot.usage.provider_calls is None
    assert outcome.snapshot.usage.total_tokens is None



def test_controller_persists_all_successful_transitions(monkeypatch, tmp_path):
    profile, plan, policy = make_inputs()
    fake_completed_council(monkeypatch)
    store = SQLiteExecutionStore(tmp_path / "controller.sqlite3")

    outcome = ExecutionController(store=store).execute(
        "Review this change.", profile, plan, policy
    )

    restored = store.get(outcome.snapshot.execution_id)
    assert restored == outcome.snapshot
    assert [event.event_type for event in restored.events] == [
        "created",
        "started",
        "usage_recorded",
        "phase_completed",
        "phase_completed",
        "completed",
    ]


def test_controller_persists_human_decision(monkeypatch, tmp_path):
    profile, plan, policy = make_inputs("high")
    fake_completed_council(monkeypatch)
    store = SQLiteExecutionStore(tmp_path / "controller.sqlite3")
    controller = ExecutionController(store=store)

    outcome = controller.execute(
        "Review this change.", profile, plan, policy
    )
    assert store.get(outcome.snapshot.execution_id).status is (
        ExecutionStatus.AWAITING_HUMAN
    )

    decided = controller.decide(outcome, True)

    assert decided.status is ExecutionStatus.COMPLETED
    assert store.get(outcome.snapshot.execution_id) == decided


def test_controller_persists_runtime_failure(monkeypatch, tmp_path):
    profile, plan, policy = make_inputs()

    class FakeCouncil:
        def deliberate(self, question):
            raise TimeoutError("private provider response")

    monkeypatch.setattr(
        "model_council.engine.execution_controller.build_council_from_plan",
        lambda *args, **kwargs: FakeCouncil(),
    )
    store = SQLiteExecutionStore(tmp_path / "controller.sqlite3")

    outcome = ExecutionController(store=store).execute(
        "Review this change.", profile, plan, policy
    )

    assert outcome.snapshot.status is ExecutionStatus.FAILED
    assert store.get(outcome.snapshot.execution_id) == outcome.snapshot
    assert "private" not in (outcome.error or "")


def test_sensitive_approval_is_persisted_before_provider_resolution(monkeypatch):
    profile, plan, policy = make_inputs()
    profile = profile.model_copy(update={"privacy_class": "confidential"})

    class RecordingStore:
        snapshots = []

        def create(self, snapshot, *, plan_hash):
            self.snapshots.append(snapshot)

        def append(self, snapshot, *, plan_hash):
            self.snapshots.append(snapshot)

    store = RecordingStore()

    class FakeCouncil:
        def deliberate(self, question):
            return SimpleNamespace(
                status=SimpleNamespace(value="completed"),
                question=question,
                governance=None,
            )

    def build_after_audit(*args, **kwargs):
        assert store.snapshots
        assert store.snapshots[0].events[-1].event_type == (
            "human_privacy_approval_granted"
        )
        return FakeCouncil()

    monkeypatch.setattr(
        "model_council.engine.execution_controller.build_council_from_plan",
        build_after_audit,
    )
    outcome = ExecutionController(store=store).execute(
        "Review this change.",
        profile,
        plan,
        policy,
        human_privacy_approved=True,
    )
    assert outcome.snapshot.status is ExecutionStatus.COMPLETED


def test_provider_resolution_failure_is_persisted_after_privacy_approval(
    monkeypatch,
):
    profile, plan, policy = make_inputs()
    profile = profile.model_copy(update={"privacy_class": "restricted"})

    class RecordingStore:
        snapshots = []

        def create(self, snapshot, *, plan_hash):
            self.snapshots.append(snapshot)

        def append(self, snapshot, *, plan_hash):
            self.snapshots.append(snapshot)

    store = RecordingStore()

    def fail_resolution(*args, **kwargs):
        assert store.snapshots[0].events[-1].event_type == (
            "human_privacy_approval_granted"
        )
        raise RuntimeError("sensitive provider configuration")

    monkeypatch.setattr(
        "model_council.engine.execution_controller.build_council_from_plan",
        fail_resolution,
    )
    with pytest.raises(RuntimeError, match="sensitive provider configuration"):
        ExecutionController(store=store).execute(
            "Review this change.",
            profile,
            plan,
            policy,
            human_privacy_approved=True,
        )

    assert store.snapshots[-1].status is ExecutionStatus.FAILED
    assert store.snapshots[-1].events[-1].event_type == "failed"
    assert "sensitive provider configuration" not in (
        store.snapshots[-1].events[-1].detail
    )
