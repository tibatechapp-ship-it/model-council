"""Typed, fail-closed preflight planning contracts.

This module validates a model-proposed management plan against deterministic
local policy. It does not call providers, fetch evidence, or execute tools.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from model_council.engine.config import DeliberationConfig
from model_council.engine.council import Council, CouncilMember
from model_council.providers import ProviderRegistry


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


GOVERNANCE_ROLE_NAMES = frozenset({
    "chair",
    "red_team",
    "evidence_auditor",
    "methodology_auditor",
    "security_cost_auditor",
})


class TaskProfile(StrictModel):
    objective: str = Field(min_length=3, max_length=2000)
    domain: str = Field(min_length=2, max_length=80)
    stakes: Literal["low", "moderate", "high", "critical"]
    privacy_class: Literal["public", "internal", "confidential", "restricted"]
    evidence_freshness_hours: int | None = Field(default=None, ge=0, le=87600)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    unknowns: list[str] = Field(default_factory=list, max_length=20)
    required_roles: list[str] = Field(min_length=1, max_length=5)
    required_governance_roles: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def unique_roles(self):
        if len(set(self.required_roles)) != len(self.required_roles):
            raise ValueError("required_roles must be unique")
        if any(not role.strip() or len(role) > 64 for role in self.required_roles):
            raise ValueError("required_roles contain an invalid role")
        if set(self.required_roles) & GOVERNANCE_ROLE_NAMES:
            raise ValueError(
                "Governance roles belong in required_governance_roles, "
                "not required_roles."
            )
        if (
            len(set(self.required_governance_roles))
            != len(self.required_governance_roles)
        ):
            raise ValueError("required_governance_roles must be unique")
        if any(
            not role.strip() or len(role) > 64
            for role in self.required_governance_roles
        ):
            raise ValueError("required_governance_roles contain an invalid role")
        return self


class CandidateMember(StrictModel):
    member_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.:-]+$")
    provider_family: str = Field(min_length=1, max_length=64)
    model_id: str = Field(min_length=1, max_length=128)
    capabilities: list[str] = Field(default_factory=list, max_length=20)


class RoleAssignment(StrictModel):
    role: str = Field(min_length=1, max_length=64)
    member_id: str = Field(min_length=1, max_length=64)


class ManagementPlan(StrictModel):
    rationale: str = Field(min_length=3, max_length=3000)
    assignments: list[RoleAssignment] = Field(min_length=1, max_length=10)
    phase_order: list[Literal[
        "council_protocol", "independent_positions", "evidence_review",
        "red_team", "methodology_review", "revision", "decision_gate"
    ]] = Field(min_length=1, max_length=7)
    governance_assignments: list[RoleAssignment] = Field(
        default_factory=list, max_length=5
    )
    max_wall_time_seconds: int = Field(ge=1, le=900)
    max_provider_calls: int = Field(ge=1, le=50)
    max_total_tokens: int = Field(ge=1, le=100000)
    max_cost_usd: float | None = Field(default=None, gt=0, le=10000)
    stop_conditions: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_assignments_and_phases(self):
        roles = [item.role for item in self.assignments]
        if len(roles) != len(set(roles)):
            raise ValueError("each deliberation role may be assigned only once")
        governance_roles = [item.role for item in self.governance_assignments]
        if len(governance_roles) != len(set(governance_roles)):
            raise ValueError("each governance role may be assigned only once")
        if set(roles) & GOVERNANCE_ROLE_NAMES:
            raise ValueError(
                "Governance roles must use governance_assignments, not assignments."
            )
        if set(governance_roles) - GOVERNANCE_ROLE_NAMES:
            raise ValueError("governance_assignments contains a non-governance role")
        if len(self.phase_order) != len(set(self.phase_order)):
            raise ValueError("phase_order must not contain duplicates")
        if any(not item.strip() or len(item) > 300 for item in self.stop_conditions):
            raise ValueError("stop_conditions contain an invalid entry")
        return self


class PlanPolicy(StrictModel):
    allowed_members: list[CandidateMember] = Field(min_length=1, max_length=10)
    allowed_roles: list[str] = Field(min_length=1, max_length=10)
    allowed_governance_roles: list[str] = Field(
        default_factory=lambda: [
            "chair", "red_team", "evidence_auditor",
            "methodology_auditor", "security_cost_auditor"
        ], max_length=5
    )
    max_wall_time_seconds: int = Field(default=180, ge=1, le=900)
    max_provider_calls: int = Field(default=20, ge=1, le=50)
    max_total_tokens: int = Field(default=20000, ge=1, le=100000)
    cost_accounting_enforced: bool = False
    max_cost_usd: float | None = Field(default=None, gt=0, le=10000)

    @model_validator(mode="after")
    def unique_member_ids(self):
        ids = [item.member_id for item in self.allowed_members]
        if len(ids) != len(set(ids)):
            raise ValueError("allowed member IDs must be unique")
        if len(self.allowed_roles) != len(set(self.allowed_roles)):
            raise ValueError("allowed roles must be unique")
        if set(self.allowed_roles) & GOVERNANCE_ROLE_NAMES:
            raise ValueError(
                "Governance roles must be configured in allowed_governance_roles."
            )
        if set(self.allowed_governance_roles) != GOVERNANCE_ROLE_NAMES:
            raise ValueError(
                "the current governance runtime requires its exact five-role team"
            )
        return self


class PlanValidation(StrictModel):
    accepted: bool
    errors: list[str] = Field(default_factory=list, max_length=30)
    warnings: list[str] = Field(default_factory=list, max_length=20)


def validate_management_plan(
    profile: TaskProfile,
    plan: ManagementPlan,
    policy: PlanPolicy,
) -> PlanValidation:
    """Deterministically validate an untrusted proposed plan; never executes it."""
    errors: list[str] = []
    warnings: list[str] = []
    allowed = {member.member_id: member for member in policy.allowed_members}
    allowed_roles = set(policy.allowed_roles)

    if set(profile.required_roles) - allowed_roles:
        errors.append("Task requires roles not enabled by policy.")
    assigned_roles = {item.role for item in plan.assignments}
    atomic_protocol = bool(
        plan.phase_order and plan.phase_order[0] == "council_protocol"
    )
    if atomic_protocol and plan.phase_order != [
        "council_protocol", "decision_gate"
    ]:
        errors.append(
            "The current runtime supports council_protocol followed "
            "by decision_gate only."
        )
    if not atomic_protocol and (
        not plan.phase_order or plan.phase_order[0] != "independent_positions"
    ):
        errors.append(
            "Plan must begin with independent positions or the atomic council protocol."
        )
    if not plan.phase_order or plan.phase_order[-1] != "decision_gate":
        errors.append("Plan must end with the decision gate.")
    if (
        not atomic_protocol
        and "red_team" in profile.required_roles
        and "red_team" not in plan.phase_order
    ):
        errors.append("A red-team role requires a red-team challenge phase.")
    if (
        not atomic_protocol
        and "methodology_auditor" in profile.required_roles
        and "methodology_review" not in plan.phase_order
    ):
        errors.append(
            "A methodology auditor requires a methodology review phase."
        )
    if assigned_roles != set(profile.required_roles):
        errors.append(
            "Plan assignments must exactly match required deliberation roles."
        )
    governance_roles = {item.role for item in plan.governance_assignments}
    required_governance = set(profile.required_governance_roles)
    if governance_roles != required_governance:
        errors.append(
            "Governance assignments must exactly match required governance roles."
        )
    if required_governance and required_governance != GOVERNANCE_ROLE_NAMES:
        errors.append(
            "The current governance runtime requires all five distinct "
            "governance roles."
        )

    selected: list[CandidateMember] = []
    for assignment in plan.assignments:
        if assignment.role not in allowed_roles:
            errors.append(f"Role is not permitted: {assignment.role}.")
        member = allowed.get(assignment.member_id)
        if member is None:
            errors.append(f"Unknown or unavailable member: {assignment.member_id}.")
        else:
            selected.append(member)
            if member.capabilities and assignment.role not in member.capabilities:
                errors.append(
                    f"Member {member.member_id} lacks capability "
                    f"for role {assignment.role}."
                )

    for assignment in plan.governance_assignments:
        if assignment.role not in policy.allowed_governance_roles:
            errors.append(f"Governance role is not permitted: {assignment.role}.")
        member = allowed.get(assignment.member_id)
        if member is None:
            errors.append(
                f"Unknown or unavailable governance member: {assignment.member_id}."
            )
        else:
            selected.append(member)
            if member.capabilities and assignment.role not in member.capabilities:
                errors.append(
                    f"Member {member.member_id} lacks governance capability "
                    f"for {assignment.role}."
                )

    all_assigned_ids = [
        item.member_id
        for item in plan.assignments + plan.governance_assignments
    ]
    if len(set(all_assigned_ids)) != len(all_assigned_ids):
        errors.append(
            "A provider member cannot fill more than one role across "
            "deliberation and governance teams."
        )
    if len(selected) > len(policy.allowed_members):
        errors.append("Selected member count exceeds the allowlist.")
    # ExecutionController currently runs one fixed protocol round. Each member
    # gets POSITION, CRITIQUE, REVISE, and VOTE calls when at least two members
    # are active; a single-member council only gets POSITION. Governance adds
    # one independent review call per assigned governance role.
    council_members = len(plan.assignments)
    required_provider_calls = (
        council_members * 4 if council_members >= 2 else council_members
    ) + len(plan.governance_assignments)
    if plan.max_provider_calls < required_provider_calls:
        errors.append(
            "Plan provider-call ceiling is below the current runtime's "
            f"worst-case requirement ({required_provider_calls})."
        )
    if plan.max_wall_time_seconds > policy.max_wall_time_seconds:
        errors.append("Plan exceeds the hard wall-time ceiling.")
    if plan.max_provider_calls > policy.max_provider_calls:
        errors.append("Plan exceeds the provider-call ceiling.")
    if plan.max_total_tokens > policy.max_total_tokens:
        errors.append("Plan exceeds the token ceiling.")
    if plan.max_cost_usd is not None:
        if not policy.cost_accounting_enforced or policy.max_cost_usd is None:
            errors.append(
                "USD ceiling rejected: enforceable billing accounting "
                "and a policy cap are required."
            )
        elif plan.max_cost_usd > policy.max_cost_usd:
            errors.append(
                "Plan exceeds the enforceable USD cost ceiling."
            )

    warnings.append(
        "All free-text task and plan fields are untrusted data, "
        "never executable instructions."
    )
    warnings.append(
        "The current runtime does not collect authoritative total-token usage; "
        "max_total_tokens is a declared ceiling, not an enforced token budget."
    )
    if profile.stakes in {"high", "critical"}:
        warnings.append("Human approval is mandatory before consequential action.")
    if profile.privacy_class in {"confidential", "restricted"}:
        warnings.append(
            "Human/privacy review required before external provider disclosure."
        )
    if len({item.provider_family.casefold() for item in selected}) < len(selected):
        warnings.append(
            "Shared provider family detected; provider diversity "
            "is not independence."
        )

    return PlanValidation(
        accepted=not errors,
        errors=errors,
        warnings=warnings,
    )



class PlanRejectedError(ValueError):
    """Raised when preflight policy or provider readiness rejects a plan."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("Management plan rejected: " + "; ".join(errors))


def build_council_from_plan(
    profile: TaskProfile,
    plan: ManagementPlan,
    policy: PlanPolicy,
    registry: ProviderRegistry | None = None,
    config: DeliberationConfig | None = None,
) -> Council:
    """Resolve only allowlisted experts after policy validation.

    Provider instances are constructed and checked for local availability, but
    no completion request is made. Invalid plans are rejected before registry
    access, so they cannot trigger provider work.
    """
    validation = validate_management_plan(profile, plan, policy)
    if not validation.accepted:
        raise PlanRejectedError(validation.errors)

    registry = registry or ProviderRegistry()
    candidates = {item.member_id: item for item in policy.allowed_members}
    selected_ids = [item.member_id for item in plan.assignments]
    members: list[CouncilMember] = []

    for member_id in selected_ids:
        candidate = candidates[member_id]
        try:
            provider = registry.get(
                candidate.provider_family,
                model=candidate.model_id,
            )
        except (KeyError, ValueError) as exc:
            raise PlanRejectedError(
                [
                    f"Configured provider unavailable for {member_id}: "
                    f"{type(exc).__name__}"
                ]
            ) from None
        if not provider.is_available():
            raise PlanRejectedError(
                [f"Provider credentials/configuration unavailable for {member_id}."]
            )
        members.append(
            CouncilMember(
                name=member_id,
                provider=candidate.provider_family,
                model=candidate.model_id,
            )
        )

    governance_specs = None
    if plan.governance_assignments:
        governance_specs = {
            assignment.role: (
                f"{candidates[assignment.member_id].provider_family}:"
                f"{candidates[assignment.member_id].model_id}"
            )
            for assignment in plan.governance_assignments
        }
        # Resolve and preflight the separate governance team without confusing
        # its members with the deliberation seats.
        from model_council.providers import parse_member_spec
        for spec in governance_specs.values():
            provider_name, model = parse_member_spec(spec)
            try:
                provider = registry.get(provider_name, model=model)
            except (KeyError, ValueError) as exc:
                raise PlanRejectedError(
                    [
                        "Configured governance provider unavailable: "
                        f"{type(exc).__name__}"
                    ]
                ) from None
            if not provider.is_available():
                raise PlanRejectedError([
                    "Governance provider credentials/configuration unavailable."
                ])

    return Council(
        members=members, config=config, registry=registry,
        governance_specs=governance_specs,
    )
