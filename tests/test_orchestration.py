"""Fail-closed management-plan validation tests."""
import pytest
from pydantic import ValidationError

from model_council.engine.orchestration import (
    CandidateMember,
    ManagementPlan,
    PlanPolicy,
    TaskProfile,
    validate_management_plan,
)


@pytest.fixture
def profile():
    return TaskProfile(
        objective="Assess whether this change is safe to deploy.",
        domain="software_security",
        stakes="high",
        privacy_class="internal",
        required_roles=["chair", "red_team"],
    )


@pytest.fixture
def policy():
    return PlanPolicy(
        allowed_members=[
            CandidateMember(member_id="m1", provider_family="alpha", model_id="a1"),
            CandidateMember(member_id="m2", provider_family="beta", model_id="b1"),
        ],
        allowed_roles=["chair", "red_team"],
        max_wall_time_seconds=120,
        max_provider_calls=10,
        max_total_tokens=8000,
    )


@pytest.fixture
def plan():
    return ManagementPlan(
        rationale="Use independent review and an adversarial challenge.",
        assignments=[
            {"role": "chair", "member_id": "m1"},
            {"role": "red_team", "member_id": "m2"},
        ],
        phase_order=["independent_positions", "red_team", "decision_gate"],
        max_wall_time_seconds=90,
        max_provider_calls=8,
        max_total_tokens=6000,
        stop_conditions=["Stop on a critical security finding."],
    )


def test_valid_plan_is_accepted_with_human_gate(profile, policy, plan):
    result = validate_management_plan(profile, plan, policy)
    assert result.accepted
    assert not result.errors
    assert any("Human approval" in warning for warning in result.warnings)


def _replace_plan(plan, **changes):
    return ManagementPlan.model_validate({**plan.model_dump(), **changes})


def test_unknown_member_fails_closed(profile, policy, plan):
    bad = _replace_plan(plan, assignments=[
        {"role": "chair", "member_id": "m1"},
        {"role": "red_team", "member_id": "not-allowlisted"},
    ])
    result = validate_management_plan(profile, bad, policy)
    assert not result.accepted
    assert any("Unknown or unavailable" in item for item in result.errors)


def test_unknown_role_and_missing_role_fail_closed(policy, plan):
    p = TaskProfile(
        objective="Review this change.",
        domain="engineering",
        stakes="low",
        privacy_class="public",
        required_roles=["chair", "secret_superuser"],
    )
    result = validate_management_plan(p, plan, policy)
    assert not result.accepted
    assert any("not enabled" in item for item in result.errors)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("max_wall_time_seconds", 121, "wall-time"),
        ("max_provider_calls", 11, "provider-call"),
        ("max_total_tokens", 8001, "token ceiling"),
    ],
)
def test_hard_resource_limits_fail_closed(profile, policy, plan, field, value, message):
    bad = _replace_plan(plan, **{field: value})
    result = validate_management_plan(profile, bad, policy)
    assert not result.accepted
    assert any(message in item for item in result.errors)


def test_duplicate_member_cannot_fill_multiple_roles(profile, policy, plan):
    bad = _replace_plan(plan, assignments=[
        {"role": "chair", "member_id": "m1"},
        {"role": "red_team", "member_id": "m1"},
    ])
    result = validate_management_plan(profile, bad, policy)
    assert not result.accepted
    assert any("more than one role" in item for item in result.errors)


def test_no_tools_is_the_only_supported_plan(profile, policy, plan):
    result = validate_management_plan(profile, plan, policy)
    assert result.accepted


def test_external_tool_names_are_rejected_by_schema(plan):
    payload = plan.model_dump()
    payload["permitted_tools"] = ["browser"]
    with pytest.raises(ValidationError):
        ManagementPlan.model_validate(payload)


def test_usd_ceiling_requires_enforceable_accounting(profile, policy, plan):
    bad = _replace_plan(plan, max_cost_usd=5.0)
    result = validate_management_plan(profile, bad, policy)
    assert not result.accepted
    assert any("billing accounting" in item for item in result.errors)


def test_extra_fields_and_wrong_types_are_rejected():
    with pytest.raises(ValidationError):
        ManagementPlan.model_validate({
            "rationale": "A valid rationale.",
            "assignments": [{"role": "chair", "member_id": "m1"}],
            "phase_order": ["decision_gate"],
            "max_wall_time_seconds": True,
            "max_provider_calls": 1,
            "max_total_tokens": 100,
            "stop_conditions": ["stop"],
            "execute_shell": True,
        })


def test_duplicate_roles_in_task_profile_are_rejected():
    with pytest.raises(ValidationError):
        TaskProfile(
            objective="Review this.",
            domain="engineering",
            stakes="low",
            privacy_class="public",
            required_roles=["chair", "chair"],
        )


def test_same_provider_family_warns_but_does_not_claim_independence(profile, policy, plan):
    same_family = PlanPolicy.model_validate({**policy.model_dump(), "allowed_members": [
        policy.allowed_members[0],
        policy.allowed_members[1].model_copy(update={"provider_family": "alpha"}),
    ]})
    result = validate_management_plan(profile, plan, same_family)
    assert result.accepted
    assert any("not independence" in item for item in result.warnings)
