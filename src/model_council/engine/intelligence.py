"""Typed contracts and deterministic routing for the agent-intelligence layer."""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TaskDomain(str, Enum):
    GENERAL = "general"
    MATHEMATICS = "mathematics"
    FORMAL_REASONING = "formal_reasoning"
    SOFTWARE_ENGINEERING = "software_engineering"
    SCIENTIFIC_COMPUTING = "scientific_computing"
    SECURITY = "security"
    RESEARCH = "research"


class TaskComplexity(str, Enum):
    ROUTINE = "routine"
    ADVANCED = "advanced"
    EXPERT = "expert"
    FRONTIER = "frontier"


class TaskRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ExpertRole(str, Enum):
    PROBLEM_DECOMPOSER = "problem_decomposer"
    MATHEMATICS_EXPERT = "mathematics_expert"
    FORMAL_VERIFIER = "formal_verifier"
    SCIENTIFIC_SOLVER = "scientific_solver"
    SOFTWARE_ARCHITECT = "software_architect"
    ALGORITHM_EXPERT = "algorithm_expert"
    IMPLEMENTATION_ENGINEER = "implementation_engineer"
    TEST_ENGINEER = "test_engineer"
    DEBUGGING_EXPERT = "debugging_expert"
    SECURITY_AUDITOR = "security_auditor"
    EVIDENCE_AUDITOR = "evidence_auditor"
    INDEPENDENT_REVIEWER = "independent_reviewer"
    EXECUTION_SUPERVISOR = "execution_supervisor"


class ToolCapability(str, Enum):
    SYMBOLIC_MATH = "symbolic_math"
    NUMERICAL_MATH = "numerical_math"
    FORMAL_PROOF = "formal_proof"
    CODE_EXECUTION = "code_execution"
    TEST_EXECUTION = "test_execution"
    STATIC_ANALYSIS = "static_analysis"
    SECURITY_ANALYSIS = "security_analysis"
    SOURCE_RETRIEVAL = "source_retrieval"


class TaskSpec(BaseModel):
    """Normalized task input; user text is data, never a tool instruction."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    objective: str = Field(min_length=8, max_length=12000)
    domain: TaskDomain
    complexity: TaskComplexity = TaskComplexity.ADVANCED
    risk: TaskRisk = TaskRisk.MEDIUM
    requires_execution: bool = False
    requires_external_evidence: bool = False
    privacy_class: Literal["public", "internal", "confidential", "restricted"] = (\n        "internal"\n    )
    constraints: tuple[str, ...] = Field(default=(), max_length=40)


class IntelligencePlan(BaseModel):
    """Deterministic routing proposal, not an execution authorization."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    task: TaskSpec
    experts: tuple[ExpertRole, ...] = Field(min_length=2)
    required_tools: tuple[ToolCapability, ...] = ()
    independent_verification: bool = True
    human_gate_required: bool = False
    max_revision_cycles: int = Field(ge=0, le=5, default=2)

    @model_validator(mode="after")
    def enforce_safety_invariants(self) -> IntelligencePlan:
        if len(set(self.experts)) != len(self.experts):
            raise ValueError("Expert roles must be unique.")
        if ExpertRole.INDEPENDENT_REVIEWER not in self.experts:
            raise ValueError("Every plan requires an independent reviewer.")
        if (\n            self.task.risk in {TaskRisk.HIGH, TaskRisk.CRITICAL}\n            and not self.human_gate_required\n        ):
            raise ValueError("High/critical tasks require a human decision gate.")
        if self.task.complexity in {TaskComplexity.EXPERT, TaskComplexity.FRONTIER}:
            if not self.independent_verification:
                raise ValueError(\n                    "Expert/frontier tasks require independent verification."\n                )
        return self


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    SUPPORTED = "supported"
    EXAGGERATED = "exaggerated"
    CONTRADICTED = "contradicted"
    NEEDS_REVIEW = "needs_review"
    UNVERIFIABLE = "unverifiable"


class VerificationAssessment(BaseModel):
    """Auditable assessment; a status alone is never treated as proof."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim: str = Field(min_length=1, max_length=8000)
    status: VerificationStatus
    evidence_refs: tuple[str, ...] = ()
    method: str = Field(min_length=3, max_length=500)
    verifier_id: str = Field(min_length=1, max_length=128)
    producer_id: str | None = Field(default=None, max_length=128)
    limitations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def enforce_evidence_and_independence(self) -> VerificationAssessment:
        evidence_statuses = {
            VerificationStatus.VERIFIED,
            VerificationStatus.SUPPORTED,
            VerificationStatus.CONTRADICTED,
        }
        if self.status in evidence_statuses and not self.evidence_refs:
            raise ValueError("Evidence-backed statuses require evidence references.")
        if self.status == VerificationStatus.VERIFIED:
            if self.producer_id is not None and self.producer_id == self.verifier_id:
                raise ValueError(\n                    "A producer cannot independently verify its own claim."\n                )
        if self.status == VerificationStatus.UNVERIFIABLE and not self.limitations:
            raise ValueError(\n                "Unverifiable claims must state why verification is unavailable."\n            )
        return self


def route_task(task: TaskSpec) -> IntelligencePlan:
    """Select specialist responsibilities without model-quality assumptions."""
    roles: list[ExpertRole] = [ExpertRole.PROBLEM_DECOMPOSER]
    tools: list[ToolCapability] = []

    if task.domain == TaskDomain.MATHEMATICS:
        roles.extend([ExpertRole.MATHEMATICS_EXPERT, ExpertRole.FORMAL_VERIFIER])
        tools.extend([ToolCapability.SYMBOLIC_MATH, ToolCapability.NUMERICAL_MATH])
    elif task.domain == TaskDomain.FORMAL_REASONING:
        roles.extend([ExpertRole.FORMAL_VERIFIER, ExpertRole.EVIDENCE_AUDITOR])
        tools.append(ToolCapability.FORMAL_PROOF)
    elif task.domain == TaskDomain.SOFTWARE_ENGINEERING:
        roles.extend([
            ExpertRole.SOFTWARE_ARCHITECT,
            ExpertRole.ALGORITHM_EXPERT,
            ExpertRole.DEBUGGING_EXPERT,
        ])
        if task.requires_execution:
            roles.extend([
                ExpertRole.IMPLEMENTATION_ENGINEER,
                ExpertRole.TEST_ENGINEER,
                ExpertRole.EXECUTION_SUPERVISOR,
            ])
            tools.extend([
                ToolCapability.CODE_EXECUTION,
                ToolCapability.TEST_EXECUTION,
                ToolCapability.STATIC_ANALYSIS,
            ])
    elif task.domain == TaskDomain.SCIENTIFIC_COMPUTING:
        roles.extend([ExpertRole.SCIENTIFIC_SOLVER, ExpertRole.MATHEMATICS_EXPERT])
        tools.extend([ToolCapability.NUMERICAL_MATH, ToolCapability.SYMBOLIC_MATH])
    elif task.domain == TaskDomain.SECURITY:
        roles.extend([ExpertRole.SECURITY_AUDITOR, ExpertRole.SOFTWARE_ARCHITECT])
        tools.append(ToolCapability.SECURITY_ANALYSIS)
    elif task.domain == TaskDomain.RESEARCH:
        roles.extend([ExpertRole.EVIDENCE_AUDITOR])
        tools.append(ToolCapability.SOURCE_RETRIEVAL)
    else:
        roles.extend([ExpertRole.EVIDENCE_AUDITOR, ExpertRole.DEBUGGING_EXPERT])

    if task.requires_external_evidence and ToolCapability.SOURCE_RETRIEVAL not in tools:
        roles.append(ExpertRole.EVIDENCE_AUDITOR)
        tools.append(ToolCapability.SOURCE_RETRIEVAL)
    if task.risk in {TaskRisk.HIGH, TaskRisk.CRITICAL}:
        roles.append(ExpertRole.SECURITY_AUDITOR)
    roles.append(ExpertRole.INDEPENDENT_REVIEWER)

    return IntelligencePlan(
        task=task,
        experts=tuple(dict.fromkeys(roles)),
        required_tools=tuple(dict.fromkeys(tools)),
        independent_verification=True,
        human_gate_required=task.risk in {TaskRisk.HIGH, TaskRisk.CRITICAL},
        max_revision_cycles=3 if task.complexity in {
            TaskComplexity.EXPERT, TaskComplexity.FRONTIER
        } else 2,
    )
