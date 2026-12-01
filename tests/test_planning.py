"""Tests for the constrained chair-plan proposal boundary."""
import json

import pytest

from model_council.engine.orchestration import (
    CandidateMember,
    PlanPolicy,
    PlanRejectedError,
    TaskProfile,
)
from model_council.engine.planning import propose_management_plan
from model_council.providers.base import ModelProvider


class StubChair(ModelProvider):
    name = "stub-chair"
    offline = True

    def __init__(self, response, calls, **kwargs):
        super().__init__(**kwargs)
        self.response = response
        self.calls = calls

    def complete(self, request):
        self.calls.append(request)
        return self.response


class StubRegistry:
    def __init__(self, response):
        self.calls = []
        self.response = response

    def classes(self):
        return {"stub-chair": StubChair}

    def get(self, name, **kwargs):
        assert name == "stub-chair"
        return StubChair(self.response, self.calls, **kwargs)


@pytest.fixture
def profile():
    return TaskProfile(
        objective="Assess deployment safety.",
        domain="software_security",
        stakes="high",
        privacy_class="internal",
        required_roles=["analyst", "domain_expert"],
    )


@pytest.fixture
def policy():
    return PlanPolicy(
        allowed_members=[
            CandidateMember(
                member_id="chair-1", provider_family="stub-chair",
                model_id="planner", capabilities=["chair"],
            ),
            CandidateMember(
                member_id="analyst-1", provider_family="stub-chair",
                model_id="analyst", capabilities=["analyst"],
            ),
            CandidateMember(
                member_id="expert-1", provider_family="stub-chair",
                model_id="expert", capabilities=["domain_expert"],
            ),
        ],
        allowed_roles=["analyst", "domain_expert"],
        max_wall_time_seconds=120,
        max_provider_calls=10,
        max_total_tokens=8000,
    )


def valid_payload():
    return {
        "rationale": "Independent analysis followed by the supported council protocol.",
        "assignments": [
            {"role": "analyst", "member_id": "analyst-1"},
            {"role": "domain_expert", "member_id": "expert-1"},
        ],
        "governance_assignments": [],
        "phase_order": ["council_protocol", "decision_gate"],
        "max_wall_time_seconds": 90,
        "max_provider_calls": 8,
        "max_total_tokens": 6000,
        "max_cost_usd": None,
        "stop_conditions": ["Stop on a critical security finding."],
    }


def test_chair_proposal_is_single_call_then_locally_validated(profile, policy):
    registry = StubRegistry(json.dumps(valid_payload()))
    plan = propose_management_plan(
        profile, policy, chair_member_id="chair-1", registry=registry
    )
    assert plan.assignments[0].member_id == "analyst-1"
    assert len(registry.calls) == 1
    assert registry.calls[0].task.value == "GOVERNANCE"
    assert registry.calls[0].temperature == 0.0
    assert "no tools" in registry.calls[0].system.lower()


def test_unknown_chair_is_rejected_before_provider_resolution(profile, policy):
    registry = StubRegistry(json.dumps(valid_payload()))
    with pytest.raises(PlanRejectedError, match="not allowlisted"):
        propose_management_plan(
            profile, policy, chair_member_id="attacker", registry=registry
        )
    assert registry.calls == []


def test_malformed_chair_output_fails_closed(profile, policy):
    registry = StubRegistry("not json")
    with pytest.raises(PlanRejectedError, match="strict JSON"):
        propose_management_plan(
            profile, policy, chair_member_id="chair-1", registry=registry
        )


def test_policy_violating_chair_output_fails_closed(profile, policy):
    payload = valid_payload()
    payload["assignments"][1]["member_id"] = "not-allowlisted"
    registry = StubRegistry(json.dumps(payload))
    with pytest.raises(PlanRejectedError, match="Unknown or unavailable"):
        propose_management_plan(
            profile, policy, chair_member_id="chair-1", registry=registry
        )


def test_extra_tool_field_is_rejected(profile, policy):
    payload = valid_payload()
    payload["tools"] = ["shell"]
    registry = StubRegistry(json.dumps(payload))
    with pytest.raises(PlanRejectedError, match="strict JSON"):
        propose_management_plan(
            profile, policy, chair_member_id="chair-1", registry=registry
        )


def test_confidential_task_refuses_external_provider_before_resolution(policy):
    confidential = TaskProfile(
        objective="Review confidential material.",
        domain="engineering",
        stakes="critical",
        privacy_class="confidential",
        required_roles=["analyst", "domain_expert"],
    )

    class ExternalProvider(StubChair):
        offline = False

    class ExternalRegistry(StubRegistry):
        def classes(self):
            return {"stub-chair": ExternalProvider}

        def get(self, name, **kwargs):
            raise AssertionError("provider must not be resolved")

    registry = ExternalRegistry(json.dumps(valid_payload()))
    with pytest.raises(PlanRejectedError, match="cannot be disclosed"):
        propose_management_plan(
            confidential, policy, chair_member_id="chair-1", registry=registry
        )
    assert registry.calls == []


@pytest.mark.parametrize("timeout", [0, 61, 100])
def test_invalid_timeout_rejected_before_provider_call(profile, policy, timeout):
    registry = StubRegistry(json.dumps(valid_payload()))
    with pytest.raises(ValueError, match="timeout"):
        propose_management_plan(
            profile, policy, chair_member_id="chair-1",
            registry=registry, timeout_seconds=timeout,
        )
    assert registry.calls == []


def test_oversized_chair_output_is_rejected(profile, policy):
    registry = StubRegistry("x" * 20001)
    with pytest.raises(PlanRejectedError, match="strict JSON"):
        propose_management_plan(
            profile, policy, chair_member_id="chair-1", registry=registry
        )


def test_unimplemented_management_phases_are_rejected(profile, policy):
    payload = valid_payload()
    payload["phase_order"] = [
        "independent_positions", "evidence_review", "decision_gate"
    ]
    registry = StubRegistry(json.dumps(payload))
    with pytest.raises(PlanRejectedError, match="only currently executable"):
        propose_management_plan(
            profile, policy, chair_member_id="chair-1", registry=registry
        )
