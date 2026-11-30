"""Governed research and experiment lifecycle for creative agent work.

This module records proposals and evidence; it does not execute code, grant
permissions, modify the host, or promote a playbook automatically.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SandboxProfile(str, Enum):
    PURE = "pure"
    CONTAINER_NO_NETWORK = "container_no_network"
    CONTAINER_RESTRICTED_NETWORK = "container_restricted_network"


class MetricDirection(str, Enum):
    MAXIMIZE = "maximize"
    MINIMIZE = "minimize"


class ExperimentDecision(str, Enum):
    ACCEPTED_FOR_REVIEW = "accepted_for_review"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"


class ExperimentProposal(BaseModel):
    """A bounded, reviewable research proposal, never an execution grant."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=4000)
    hypothesis: str = Field(min_length=1, max_length=4000)
    success_criteria: tuple[str, ...] = Field(min_length=1, max_length=20)
    sandbox: SandboxProfile = SandboxProfile.PURE
    allowed_capabilities: tuple[
        Literal[
            "read_project_snapshot",
            "run_tests",
            "run_benchmarks",
            "write_sandbox",
        ],
        ...,
    ] = ()
    network_access: bool = False
    secret_access: bool = False
    host_execution: bool = False
    requires_human_approval: bool = True

    @model_validator(mode="after")
    def enforce_safety_boundary(self) -> ExperimentProposal:
        if self.secret_access or self.host_execution:
            raise ValueError(
                "Research proposals cannot request secrets or host execution."
            )
        if (
            self.network_access
            and self.sandbox != SandboxProfile.CONTAINER_RESTRICTED_NETWORK
        ):
            raise ValueError("Network access requires the restricted-network sandbox.")
        if not self.requires_human_approval:
            raise ValueError("Human approval is mandatory for research promotion.")
        return self


class MetricComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=120)
    baseline: float = Field(allow_inf_nan=False)
    candidate: float = Field(allow_inf_nan=False)
    direction: MetricDirection
    minimum_improvement: float = Field(default=0.0, ge=0.0)

    @property
    def improved(self) -> bool:
        delta = (
            self.candidate - self.baseline
            if self.direction == MetricDirection.MAXIMIZE
            else self.baseline - self.candidate
        )
        return delta > self.minimum_improvement


class ExperimentEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str = Field(min_length=1, max_length=100)
    proposal_id: str = Field(min_length=1, max_length=100)
    code_revision: str = Field(min_length=7, max_length=64)
    benchmark_suite: str = Field(min_length=1, max_length=200)
    metrics: tuple[MetricComparison, ...] = Field(min_length=1, max_length=100)
    sample_count: int = Field(ge=1, le=1_000_000)
    reproducible: bool
    independent_verification_passed: bool
    verifier_revision: str | None = Field(default=None, max_length=64)
    failure_notes: tuple[str, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def validate_verifier_provenance(self) -> ExperimentEvidence:
        if self.independent_verification_passed and not self.verifier_revision:
            raise ValueError("A passing independent verifier requires its revision.")
        metric_names = [metric.name for metric in self.metrics]
        if len(metric_names) != len(set(metric_names)):
            raise ValueError("Metric names must be unique within an evidence record.")
        return self


class ExperimentAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_run_id: str = Field(min_length=1, max_length=100)
    decision: ExperimentDecision
    reasons: tuple[str, ...]
    eligible_for_human_review: bool


def assess_experiment(evidence: ExperimentEvidence) -> ExperimentAssessment:
    """Assess evidence conservatively; never auto-promote experimental work."""
    reasons: list[str] = []
    if not evidence.reproducible:
        reasons.append("The experiment is not reproducible.")
    if not evidence.independent_verification_passed:
        reasons.append("Independent verification did not pass.")
    if evidence.failure_notes:
        reasons.append("The run contains recorded failures requiring review.")
    failed_metrics = [metric.name for metric in evidence.metrics if not metric.improved]
    if failed_metrics:
        reasons.append(
            "Metrics did not meet improvement criteria: " + ", ".join(failed_metrics)
        )
    if reasons:
        decision = (
            ExperimentDecision.INCONCLUSIVE
            if not evidence.reproducible or not evidence.independent_verification_passed
            else ExperimentDecision.REJECTED
        )
        return ExperimentAssessment(
            evidence_run_id=evidence.run_id,
            decision=decision,
            reasons=tuple(reasons),
            eligible_for_human_review=False
        )
    return ExperimentAssessment(
        evidence_run_id=evidence.run_id,
        decision=ExperimentDecision.ACCEPTED_FOR_REVIEW,
        reasons=("All declared metrics improved and independent evidence passed.",),
        eligible_for_human_review=True,
    )


class PlaybookVersion(BaseModel):
    """Immutable, evidence-linked strategy version awaiting human approval."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    playbook_id: str = Field(min_length=1, max_length=100)
    version: int = Field(ge=1)
    task_profile: str = Field(min_length=1, max_length=200)
    strategy: str = Field(min_length=1, max_length=8000)
    source_run_ids: tuple[str, ...] = Field(min_length=1, max_length=100)
    assessment: ExperimentAssessment
    human_approved: bool = False
    approved_by: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def require_evidence_gate(self) -> PlaybookVersion:
        if not self.assessment.eligible_for_human_review:
            raise ValueError(
                "Playbook versions require an accepted evidence assessment."
            )
        if self.assessment.evidence_run_id not in self.source_run_ids:
            raise ValueError("Playbook source runs must include its assessed evidence run.")
        if self.human_approved != bool(self.approved_by):
            raise ValueError("Approval state and reviewer identity must agree.")
        return self


def approve_playbook(version: PlaybookVersion, *, reviewer_id: str) -> PlaybookVersion:
    """Record explicit human approval; caller must authenticate the reviewer."""
    if not reviewer_id.strip():
        raise ValueError("A non-empty authenticated reviewer identifier is required.")
    if version.human_approved:
        return version
    return version.model_copy(
        update={"human_approved": True, "approved_by": reviewer_id.strip()}
    )
