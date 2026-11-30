"""Deliberation seats and governance reviewers are separate teams."""
from model_council.engine.orchestration import (
    CandidateMember,
    ManagementPlan,
    PlanPolicy,
    TaskProfile,
    build_council_from_plan,
)


def test_governance_team_is_not_inserted_into_deliberation_council():
    governance_roles = [
        "chair",
        "red_team",
        "evidence_auditor",
        "methodology_auditor",
        "security_cost_auditor",
    ]
    candidates = [
        CandidateMember(
            member_id="delib", provider_family="echo", model_id="optimist"
        ),
        CandidateMember(
            member_id="g-chair", provider_family="echo", model_id="skeptic"
        ),
        CandidateMember(
            member_id="g-red", provider_family="echo", model_id="pragmatist"
        ),
        CandidateMember(
            member_id="g-evidence", provider_family="echo", model_id="optimist"
        ),
        CandidateMember(
            member_id="g-method", provider_family="echo", model_id="skeptic"
        ),
        CandidateMember(
            member_id="g-security", provider_family="echo", model_id="pragmatist"
        ),
    ]
    profile = TaskProfile(
        objective="Audit a proposed engineering change.",
        domain="engineering",
        stakes="low",
        privacy_class="public",
        required_roles=["analyst"],
        required_governance_roles=governance_roles,
    )
    policy = PlanPolicy(
        allowed_members=candidates,
        allowed_roles=["analyst"],
        max_wall_time_seconds=60,
        max_provider_calls=20,
        max_total_tokens=5000,
    )
    plan = ManagementPlan(
        rationale="Keep deliberation and governance responsibilities separate.",
        assignments=[{"role": "analyst", "member_id": "delib"}],
        governance_assignments=[
            {"role": role, "member_id": member}
            for role, member in zip(
                governance_roles,
                ["g-chair", "g-red", "g-evidence", "g-method", "g-security"],
                strict=True,
            )
        ],
        phase_order=["council_protocol", "decision_gate"],
        max_wall_time_seconds=50,
        max_provider_calls=15,
        max_total_tokens=4000,
        stop_conditions=["Stop on a critical governance finding."],
    )

    council = build_council_from_plan(profile, plan, policy)

    assert [member.name for member in council.members] == ["delib"]
    assert set(council.governance.providers) == set(governance_roles)



def test_governance_team_must_be_complete():
    from model_council.engine.orchestration import validate_management_plan

    profile = TaskProfile(
        objective="Audit a proposed engineering change.",
        domain="engineering",
        stakes="low",
        privacy_class="public",
        required_roles=["analyst"],
        required_governance_roles=["chair", "red_team"],
    )
    candidates = [
        CandidateMember(member_id="delib", provider_family="echo", model_id="optimist"),
        CandidateMember(member_id="chair", provider_family="echo", model_id="skeptic"),
        CandidateMember(member_id="red", provider_family="echo", model_id="pragmatist"),
    ]
    policy = PlanPolicy(
        allowed_members=candidates,
        allowed_roles=["analyst"],
        max_wall_time_seconds=60,
        max_provider_calls=20,
        max_total_tokens=5000,
    )
    plan = ManagementPlan(
        rationale="Try an incomplete governance team.",
        assignments=[{"role": "analyst", "member_id": "delib"}],
        governance_assignments=[
            {"role": "chair", "member_id": "chair"},
            {"role": "red_team", "member_id": "red"},
        ],
        phase_order=["council_protocol", "decision_gate"],
        max_wall_time_seconds=50,
        max_provider_calls=15,
        max_total_tokens=4000,
        stop_conditions=["Stop on critical finding."],
    )
    result = validate_management_plan(profile, plan, policy)
    assert not result.accepted
    assert any("all five distinct" in error for error in result.errors)


def test_member_cannot_be_reused_across_teams():
    from model_council.engine.orchestration import validate_management_plan

    profile = TaskProfile(
        objective="Audit a proposed engineering change.",
        domain="engineering",
        stakes="low",
        privacy_class="public",
        required_roles=["analyst"],
        required_governance_roles=[
            "chair", "red_team", "evidence_auditor",
            "methodology_auditor", "security_cost_auditor",
        ],
    )
    roles = profile.required_governance_roles
    candidates = [
        CandidateMember(member_id=f"m{i}", provider_family="echo", model_id="optimist")
        for i in range(6)
    ]
    policy = PlanPolicy(
        allowed_members=candidates,
        allowed_roles=["analyst"],
        max_wall_time_seconds=60,
        max_provider_calls=20,
        max_total_tokens=5000,
    )
    assignments = [
        {"role": role, "member_id": f"m{i + 1}"}
        for i, role in enumerate(roles)
    ]
    assignments[0]["member_id"] = "m0"
    plan = ManagementPlan(
        rationale="Attempt to reuse a deliberation member in governance.",
        assignments=[{"role": "analyst", "member_id": "m0"}],
        governance_assignments=assignments,
        phase_order=["council_protocol", "decision_gate"],
        max_wall_time_seconds=50,
        max_provider_calls=15,
        max_total_tokens=4000,
        stop_conditions=["Stop on critical finding."],
    )
    result = validate_management_plan(profile, plan, policy)
    assert not result.accepted
    assert any("more than one role" in error for error in result.errors)
