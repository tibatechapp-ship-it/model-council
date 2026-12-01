"""Structure-first mathematical reasoning contracts and strategy planner.

This module plans reasoning from an explicit mathematical frame. It does not
solve a theorem, infer missing assumptions, or certify a proof.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strategy(str, Enum):
    DECOMPOSITION = "decomposition"
    REDUCTION = "reduction_to_equivalent_problem"
    INVARIANT = "invariant"
    SYMMETRY = "symmetry"
    INDUCTION = "induction"
    CONTRADICTION = "contradiction"
    CONSTRUCTION = "construction"
    TRANSFORMATION = "change_of_representation"
    EXTREMAL = "extremal_argument"
    COUNTEREXAMPLE = "counterexample_search"
    ANALOGY = "structural_analogy"


class MathematicalFrame(BaseModel):
    """A surface-independent representation supplied by a problem analyst."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    objective: str = Field(min_length=1, max_length=4000)
    domain: str = Field(min_length=1, max_length=80)
    goal_kind: Literal[
        "prove",
        "disprove",
        "compute",
        "construct",
        "optimize",
        "classify",
        "explain",
    ]
    givens: tuple[str, ...] = Field(default=(), max_length=80)
    assumptions: tuple[str, ...] = Field(default=(), max_length=80)
    structural_features: frozenset[str] = Field(default_factory=frozenset)
    representations: tuple[str, ...] = Field(default=(), max_length=12)
    source_surface: str = Field(default="abstract", max_length=80)

    @model_validator(mode="after")
    def validate_tokens(self) -> MathematicalFrame:
        for token in self.structural_features:
            if not token or len(token) > 80 or token.strip() != token:
                raise ValueError(
                    "Structural feature tokens must be short and normalized."
                )
        return self


class StrategyProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy: Strategy
    rationale: str
    triggered_by: tuple[str, ...] = ()
    priority: int = Field(ge=1, le=100)


class TheoremRecord(BaseModel):
    """A theorem catalogue entry; conditions are explicit, never guessed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    theorem_id: str = Field(min_length=1, max_length=120)
    statement: str = Field(min_length=1, max_length=4000)
    domains: frozenset[str] = Field(min_length=1)
    required_conditions: frozenset[str] = Field(default_factory=frozenset)
    conclusion_features: frozenset[str] = Field(default_factory=frozenset)
    proof_reference: str | None = Field(default=None, max_length=500)


class TheoremMatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    theorem_id: str
    status: Literal[
        "candidate_applicable", "conditions_missing", "domain_mismatch"
    ]
    satisfied_conditions: tuple[str, ...] = ()
    missing_conditions: tuple[str, ...] = ()
    warning: str = (
        "Catalogue matching is a retrieval hint, not proof that the theorem applies."
    )


class ReasoningPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategies: tuple[StrategyProposal, ...]
    theorem_matches: tuple[TheoremMatch, ...]
    mandatory_checks: tuple[str, ...]
    assurance: Literal["planning_only_not_a_solution"] = (
        "planning_only_not_a_solution"
    )


def propose_strategies(
    frame: MathematicalFrame,
) -> tuple[StrategyProposal, ...]:
    """Return explainable candidate strategies from declared structural features."""
    features = frame.structural_features
    proposals: list[StrategyProposal] = []

    def add(
        strategy: Strategy,
        rationale: str,
        triggers: tuple[str, ...],
        priority: int,
    ) -> None:
        proposals.append(
            StrategyProposal(
                strategy=strategy,
                rationale=rationale,
                triggered_by=triggers,
                priority=priority,
            )
        )

    add(
        Strategy.DECOMPOSITION,
        "Separate definitions, subclaims, dependencies, and proof obligations.",
        ("always",),
        100,
    )
    if "equivalent_form" in features or "hard_direct_goal" in features:
        triggers = tuple(
            sorted(features & {"equivalent_form", "hard_direct_goal"})
        )
        add(
            Strategy.REDUCTION,
            "Search for a rigorously equivalent formulation with a simpler target.",
            triggers,
            90,
        )
    if "quantity_preserved" in features or "state_transitions" in features:
        triggers = tuple(
            sorted(features & {"quantity_preserved", "state_transitions"})
        )
        add(
            Strategy.INVARIANT,
            "Identify a quantity preserved by every permitted transformation.",
            triggers,
            88,
        )
    if "permutation_invariance" in features or "geometric_symmetry" in features:
        triggers = tuple(
            sorted(features & {"permutation_invariance", "geometric_symmetry"})
        )
        add(
            Strategy.SYMMETRY,
            "Exploit transformations that leave the mathematical object unchanged.",
            triggers,
            86,
        )
    if "natural_inductive_parameter" in features:
        add(
            Strategy.INDUCTION,
            "Check a base case and a valid step over the declared parameter.",
            ("natural_inductive_parameter",),
            84,
        )
    if frame.goal_kind in {"prove", "disprove"}:
        add(
            Strategy.CONTRADICTION,
            "Test whether the negated goal conflicts with the assumptions.",
            ("goal_kind:" + frame.goal_kind,),
            70,
        )
        add(
            Strategy.COUNTEREXAMPLE,
            "Attempt to falsify the claim with boundary and minimal cases.",
            ("goal_kind:" + frame.goal_kind,),
            95 if frame.goal_kind == "disprove" else 75,
        )
    if frame.goal_kind == "construct" or "existence_required" in features:
        triggers = tuple(sorted(features & {"existence_required"}))
        add(
            Strategy.CONSTRUCTION,
            "Seek an explicit witness and verify every required property.",
            triggers or ("goal_kind:construct",),
            90,
        )
    if "multiple_representations" in features or len(frame.representations) > 1:
        add(
            Strategy.TRANSFORMATION,
            "Move to a representation where the relevant structure is explicit.",
            ("multiple_representations",),
            82,
        )
    if "bounded_feasible_set" in features or "attainment_question" in features:
        triggers = tuple(
            sorted(features & {"bounded_feasible_set", "attainment_question"})
        )
        add(
            Strategy.EXTREMAL,
            "Check existence of an extremum before reasoning about an optimizer.",
            triggers,
            80,
        )
    if "cross_domain_structure" in features:
        add(
            Strategy.ANALOGY,
            "Search for a structure-preserving correspondence, then prove transfer.",
            ("cross_domain_structure",),
            60,
        )
    return tuple(
        sorted(
            proposals,
            key=lambda item: (-item.priority, item.strategy.value),
        )
    )


def match_theorems(
    frame: MathematicalFrame,
    catalogue: tuple[TheoremRecord, ...],
) -> tuple[TheoremMatch, ...]:
    """Match only declared conditions; unknown conditions remain unsatisfied."""
    available = (
        set(frame.givens)
        | set(frame.assumptions)
        | set(frame.structural_features)
    )
    matches: list[TheoremMatch] = []
    for theorem in catalogue:
        if frame.domain not in theorem.domains:
            matches.append(
                TheoremMatch(
                    theorem_id=theorem.theorem_id,
                    status="domain_mismatch",
                )
            )
            continue
        satisfied = theorem.required_conditions & available
        missing = theorem.required_conditions - available
        matches.append(
            TheoremMatch(
                theorem_id=theorem.theorem_id,
                status=(
                    "candidate_applicable" if not missing else "conditions_missing"
                ),
                satisfied_conditions=tuple(sorted(satisfied)),
                missing_conditions=tuple(sorted(missing)),
            )
        )
    return tuple(matches)


def build_reasoning_plan(
    frame: MathematicalFrame,
    catalogue: tuple[TheoremRecord, ...] = (),
) -> ReasoningPlan:
    """Build a transparent plan; never label a plan as a solved result."""
    return ReasoningPlan(
        strategies=propose_strategies(frame),
        theorem_matches=match_theorems(frame, catalogue),
        mandatory_checks=(
            "Restate the goal independently of the original wording.",
            "List every assumption and verify theorem preconditions explicitly.",
            "Separate symbolic or numerical computation from deductive proof.",
            "Search for boundary cases and counterexamples.",
            "Audit every inference; do not infer truth from model agreement.",
            "Record unresolved obligations and abstain when evidence is insufficient.",
        ),
    )


class ProofObligation(BaseModel):
    """One explicit claim with submitted evidence, not verified-proof state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    obligation_id: str = Field(min_length=1, max_length=120)
    claim: str = Field(min_length=1, max_length=4000)
    depends_on: tuple[str, ...] = ()
    status: Literal["open", "evidence_submitted", "rejected"] = "open"
    evidence_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_evidence(self) -> ProofObligation:
        if self.status == "evidence_submitted" and not self.evidence_ref:
            raise ValueError("Submitted evidence requires a reference.")
        if self.status != "evidence_submitted" and self.evidence_ref is not None:
            raise ValueError("Only evidence-submitted obligations may carry evidence.")
        if self.obligation_id in self.depends_on:
            raise ValueError("An obligation cannot depend on itself.")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("Duplicate obligation dependencies are not allowed.")
        return self


class ProofObligationGraph(BaseModel):
    """Validated DAG; evidence references are not verified proof certificates."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    obligations: tuple[ProofObligation, ...] = ()
    topological_order: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_graph(self) -> ProofObligationGraph:
        by_id = {item.obligation_id: item for item in self.obligations}
        if len(by_id) != len(self.obligations):
            raise ValueError("Obligation identifiers must be unique.")
        for item in self.obligations:
            missing = set(item.depends_on) - by_id.keys()
            if missing:
                raise ValueError(
                    f"Unknown dependencies for {item.obligation_id}: {sorted(missing)}"
                )
            if item.status == "evidence_submitted":
                unresolved = [
                    dependency
                    for dependency in item.depends_on
                    if by_id[dependency].status != "evidence_submitted"
                ]
                if unresolved:
                    raise ValueError(
                        "An evidence-submitted obligation cannot depend on unresolved "
                        f"obligations: {sorted(unresolved)}"
                    )

        indegree = {key: 0 for key in by_id}
        dependents = {key: [] for key in by_id}
        for item in self.obligations:
            indegree[item.obligation_id] = len(item.depends_on)
            for dependency in item.depends_on:
                dependents[dependency].append(item.obligation_id)

        ready = sorted(key for key, degree in indegree.items() if degree == 0)
        order: list[str] = []
        while ready:
            current = ready.pop(0)
            order.append(current)
            for dependent in sorted(dependents[current]):
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    ready.append(dependent)
                    ready.sort()
        if len(order) != len(by_id):
            raise ValueError("Proof obligation dependencies must be acyclic.")
        if self.topological_order and self.topological_order != tuple(order):
            raise ValueError("topological_order does not match the validated graph.")
        object.__setattr__(self, "topological_order", tuple(order))
        return self


def build_proof_obligation_graph(
    obligations: tuple[ProofObligation, ...],
) -> ProofObligationGraph:
    """Validate proof dependencies and derive a deterministic execution order."""
    return ProofObligationGraph(obligations=obligations)
