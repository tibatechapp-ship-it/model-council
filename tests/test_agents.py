"""Tests for the independent governance-agent layer."""
from __future__ import annotations

import json

import pytest

from model_council.engine import Council
from model_council.engine.agents import GOVERNANCE_ROLES, AgentManager
from model_council.providers import (
    PROVIDER_CLASSES,
    ProviderRegistry,
    register_provider,
)
from model_council.providers.base import CompletionRequest, ModelProvider


class _GovernanceStub(ModelProvider):
    name = "governance_stub"
    label = "deterministic governance test provider"
    default_model = "reviewer"
    severity = "low"
    malformed_role: str | None = None

    def complete(self, request: CompletionRequest) -> str:
        role = request.user.splitlines()[0].removeprefix("ROLE: ")
        if role == self.malformed_role:
            return "not-json"
        severity = self.severity if role == "red_team" else "low"
        finding = {
            "category": "test",
            "severity": severity,
            "claim": "A deterministic test finding.",
            "evidence_quote": "test fixture",
            "recommendation": "Keep the review result auditable.",
            "confidence": 0.99,
        }
        return json.dumps({
            "role": role,
            "status": "blocked" if severity == "critical" else "ok",
            "summary": f"{role} completed its independent review.",
            "findings": [finding],
            "evidence_gaps": [],
            "confidence": 0.99,
        })

@pytest.fixture()
def governance_registry():
    register_provider(_GovernanceStub)
    yield ProviderRegistry()
    PROVIDER_CLASSES.pop("governance_stub", None)

def _specs() -> dict[str, str]:
    return {role: f"governance_stub:{role}" for role in GOVERNANCE_ROLES}

def test_manager_requires_exact_governance_roles(governance_registry):
    with pytest.raises(ValueError, match="requires exactly"):
        AgentManager({"chair": "governance_stub:chair"}, registry=governance_registry)

def test_same_provider_family_never_counts_as_independent(governance_registry):
    _GovernanceStub.severity = "low"
    _GovernanceStub.malformed_role = None
    council = Council.from_specs(
        ["echo:optimist", "echo:skeptic", "echo:pragmatist"],
        governance_specs=_specs(),
    )
    result = council.deliberate("Should the team ship this feature?")
    assert result.governance is not None
    assert result.governance["status"] == "review_required"
    assert result.governance["independence_warnings"]
    assert {item["role"] for item in result.governance["assessments"]} == set(
        GOVERNANCE_ROLES
    )
    assert result.governance["errors"] == []

def test_critical_red_team_finding_blocks_governance(governance_registry):
    _GovernanceStub.severity = "critical"
    _GovernanceStub.malformed_role = None
    manager = AgentManager(_specs(), registry=governance_registry)
    council_result = Council.from_specs(
        ["echo:optimist", "echo:skeptic", "echo:pragmatist"]
    ).deliberate("Should the team ship this feature?")
    report = manager.review(council_result.question, council_result)
    assert report.status == "blocked"
    assert any(
        finding.severity == "critical"
        for assessment in report.assessments
        for finding in assessment.findings
    )

def test_missing_or_invalid_agent_output_requires_review(governance_registry):
    _GovernanceStub.severity = "low"
    _GovernanceStub.malformed_role = "evidence_auditor"
    manager = AgentManager(_specs(), registry=governance_registry)
    council_result = Council.from_specs(
        ["echo:optimist", "echo:skeptic", "echo:pragmatist"]
    ).deliberate("Should the team ship this feature?")
    report = manager.review(council_result.question, council_result)
    assert report.status == "review_required"
    assert any("evidence_auditor" in error for error in report.errors)
