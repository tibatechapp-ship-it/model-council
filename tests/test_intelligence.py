"""Tests for deterministic expert routing and verification safeguards."""
import pytest
from pydantic import ValidationError

from model_council.engine.intelligence import (
    ExpertRole,
    IntelligencePlan,
    TaskComplexity,
    TaskDomain,
    TaskRisk,
    TaskSpec,
    ToolCapability,
    VerificationAssessment,
    VerificationStatus,
    route_task,
)


def test_advanced_math_routes_to_symbolic_numeric_and_formal_experts():
    plan = route_task(TaskSpec(
        objective="Solve and verify a nonlinear constrained optimization problem.",
        domain=TaskDomain.MATHEMATICS,
        complexity=TaskComplexity.EXPERT,
    ))
    assert ExpertRole.MATHEMATICS_EXPERT in plan.experts
    assert ExpertRole.FORMAL_VERIFIER in plan.experts
    assert ToolCapability.SYMBOLIC_MATH in plan.required_tools
    assert ToolCapability.NUMERICAL_MATH in plan.required_tools
    assert ExpertRole.INDEPENDENT_REVIEWER in plan.experts
    assert plan.independent_verification is True


def test_complex_software_task_routes_to_execution_and_review_roles():
    plan = route_task(TaskSpec(
        objective="Refactor a distributed scheduler and prove regression safety.",
        domain=TaskDomain.SOFTWARE_ENGINEERING,
        complexity=TaskComplexity.FRONTIER,
        risk=TaskRisk.HIGH,
        requires_execution=True,
    ))
    expected = {
        ExpertRole.SOFTWARE_ARCHITECT, ExpertRole.ALGORITHM_EXPERT,
        ExpertRole.IMPLEMENTATION_ENGINEER, ExpertRole.TEST_ENGINEER,
        ExpertRole.DEBUGGING_EXPERT, ExpertRole.EXECUTION_SUPERVISOR,
        ExpertRole.INDEPENDENT_REVIEWER,
    }
    assert expected.issubset(set(plan.experts))
    assert ToolCapability.TEST_EXECUTION in plan.required_tools
    assert plan.human_gate_required is True
    assert plan.max_revision_cycles == 3


def test_high_risk_plan_cannot_disable_human_gate():
    task = TaskSpec(
        objective="Assess a safety-critical control algorithm.",
        domain=TaskDomain.SCIENTIFIC_COMPUTING,
        risk=TaskRisk.CRITICAL,
    )
    with pytest.raises(ValidationError, match="human decision gate"):
        IntelligencePlan(
            task=task,
            experts=(ExpertRole.MATHEMATICS_EXPERT, ExpertRole.INDEPENDENT_REVIEWER),
            human_gate_required=False,
        )


def test_verified_claim_requires_evidence_references():
    with pytest.raises(ValidationError, match="Evidence-backed statuses"):
        VerificationAssessment(
            claim="The proposed algorithm is correct.",
            status=VerificationStatus.VERIFIED,
            method="independent proof review",
            verifier_id="auditor",
            producer_id="solver",
        )


def test_verification_rejects_self_certification():
    with pytest.raises(ValidationError, match="cannot independently verify"):
        VerificationAssessment(
            claim="The proposed algorithm is correct.",
            status=VerificationStatus.VERIFIED,
            evidence_refs=("proof:sha256:abc",),
            method="proof checker",
            verifier_id="solver",
            producer_id="solver",
        )


def test_unverifiable_assessment_must_explain_limitation():
    with pytest.raises(ValidationError, match="state why verification"):
        VerificationAssessment(
            claim="This conjecture is true.",
            status=VerificationStatus.UNVERIFIABLE,
            method="no formal proof available",
            verifier_id="auditor",
        )


def test_external_evidence_requirement_is_added_to_any_domain():
    plan = route_task(TaskSpec(
        objective="Check a software dependency claim against current advisories.",
        domain=TaskDomain.SOFTWARE_ENGINEERING,
        requires_external_evidence=True,
    ))
    assert ToolCapability.SOURCE_RETRIEVAL in plan.required_tools
    assert ExpertRole.EVIDENCE_AUDITOR in plan.experts


def test_task_contract_rejects_unrecognized_fields():
    with pytest.raises(ValidationError):
        TaskSpec(
            objective="Analyze a difficult proof.",
            domain=TaskDomain.MATHEMATICS,
            hidden_shell_command="rm -rf /",
        )
