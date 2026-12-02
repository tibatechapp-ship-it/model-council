"""Tests for deterministic execution lifecycle and resource ledger."""
import pytest

from model_council.engine.execution import ExecutionLedger, ExecutionStatus
from model_council.engine.orchestration import (
    CandidateMember,
    ManagementPlan,
    PlanPolicy,
    TaskProfile,
)


@pytest.fixture
def inputs():
    profile = TaskProfile(
        objective="Assess deployment safety.",
        domain="software_security",
        stakes="high",
        privacy_class="internal",
        required_roles=["analyst", "reviewer"],
    )
    policy = PlanPolicy(
        allowed_members=[
            CandidateMember(member_id="c", provider_family="echo", model_id="a"),
            CandidateMember(member_id="r", provider_family="echo", model_id="b"),
        ],
        allowed_roles=["analyst", "reviewer"],
        max_wall_time_seconds=100,
        max_provider_calls=10,
        max_total_tokens=1000,
    )
    plan = ManagementPlan(
        rationale="Independent review and challenge.",
        assignments=[
            {"role": "analyst", "member_id": "c"},
            {"role": "reviewer", "member_id": "r"},
        ],
        phase_order=["independent_positions", "red_team", "decision_gate"],
        max_wall_time_seconds=90,
        max_provider_calls=8,
        max_total_tokens=800,
        stop_conditions=["Stop on critical finding."],
    )
    return profile, plan, policy


def test_phase_order_and_human_gate(inputs):
    ledger = ExecutionLedger(*inputs, execution_id="test-run")
    assert ledger.snapshot().status is ExecutionStatus.CREATED
    ledger.start()
    with pytest.raises(ValueError, match="Out-of-order"):
        ledger.record_phase_completed("red_team")
    ledger.record_phase_completed("independent_positions")
    ledger.record_phase_completed("red_team")
    result = ledger.record_phase_completed("decision_gate")
    assert result.status is ExecutionStatus.AWAITING_HUMAN
    assert not result.human_approved
    assert ledger.record_human_approval(True).status is ExecutionStatus.COMPLETED


def test_human_denial_blocks_high_stakes_execution(inputs):
    ledger = ExecutionLedger(*inputs)
    ledger.start()
    for phase in ledger.plan.phase_order:
        result = ledger.record_phase_completed(phase)
    assert result.status is ExecutionStatus.AWAITING_HUMAN
    assert ledger.record_human_approval(False).status is ExecutionStatus.BLOCKED


@pytest.mark.parametrize(
    ("delta", "expected"),
    [
        ({"provider_calls": 9}, "provider-call"),
        ({"total_tokens": 801}, "token"),
        ({"elapsed_seconds": 91}, "wall-time"),
    ],
)
def test_resource_overrun_blocks_without_accepting_delta(inputs, delta, expected):
    ledger = ExecutionLedger(*inputs)
    ledger.start()
    result = ledger.record_usage(**delta)
    assert result.status is ExecutionStatus.BLOCKED
    assert expected in result.events[-1].detail
    assert result.usage.provider_calls is None
    assert result.usage.total_tokens is None


def test_usage_is_accumulated_and_audited(inputs):
    ledger = ExecutionLedger(*inputs)
    ledger.start()
    ledger.record_usage(provider_calls=2, total_tokens=100, elapsed_seconds=3)
    result = ledger.record_usage(provider_calls=1, total_tokens=50, elapsed_seconds=4)
    assert result.usage.provider_calls == 3
    assert result.usage.total_tokens == 150
    assert [e.sequence for e in result.events] == list(range(1, len(result.events) + 1))


def test_negative_usage_rejected(inputs):
    ledger = ExecutionLedger(*inputs)
    ledger.start()
    with pytest.raises(ValueError, match="negative"):
        ledger.record_usage(total_tokens=-1)


def test_cannot_approve_before_decision_gate(inputs):
    ledger = ExecutionLedger(*inputs)
    with pytest.raises(ValueError, match="decision gate"):
        ledger.record_human_approval(True)


def test_invalid_plan_rejected_before_ledger_creation(inputs):
    profile, plan, policy = inputs
    bounded_policy = policy.model_copy(update={"max_total_tokens": 850})
    bad = plan.model_copy(update={"max_total_tokens": 900})
    with pytest.raises(ValueError, match="rejected"):
        ExecutionLedger(profile, bad, bounded_policy)



def test_unobserved_usage_is_unknown_not_zero(inputs):
    ledger = ExecutionLedger(*inputs)
    usage = ledger.snapshot().usage
    assert usage.provider_calls is None
    assert usage.total_tokens is None
    assert usage.cost_usd is None
    assert usage.elapsed_seconds is None


def test_usd_budget_blocks_at_decision_gate_without_cost_telemetry(inputs):
    profile, plan, policy = inputs
    bounded_policy = policy.model_copy(update={
        "cost_accounting_enforced": True,
        "max_cost_usd": 3.0,
    })
    bounded_plan = plan.model_copy(update={"max_cost_usd": 2.0})
    ledger = ExecutionLedger(profile, bounded_plan, bounded_policy)
    ledger.start()
    ledger.record_phase_completed("independent_positions")
    ledger.record_phase_completed("red_team")
    result = ledger.record_phase_completed("decision_gate")
    assert result.status is ExecutionStatus.BLOCKED
    assert "authoritative cost telemetry is unknown" in result.events[-1].detail



@pytest.mark.parametrize("privacy_class", ["confidential", "restricted"])
def test_sensitive_privacy_classes_require_human_decision(inputs, privacy_class):
    profile, plan, policy = inputs
    profile = profile.model_copy(update={"stakes": "low", "privacy_class": privacy_class})
    ledger = ExecutionLedger(profile, plan, policy)
    assert ledger.human_approval_required is True
