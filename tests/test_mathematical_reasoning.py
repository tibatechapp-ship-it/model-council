"""Tests for structure-first mathematical reasoning plans."""

import pytest

from model_council.engine.mathematical_reasoning import (
    MathematicalFrame,
    ProofObligation,
    Strategy,
    TheoremRecord,
    build_proof_obligation_graph,
    build_reasoning_plan,
    match_theorems,
)


def test_same_structure_different_surface_selects_same_core_strategies():
    features = frozenset({"quantity_preserved", "permutation_invariance"})
    algebra = MathematicalFrame(
        objective="Prove the expression is unchanged.",
        domain="algebra",
        goal_kind="prove",
        structural_features=features,
        source_surface="symbolic_expression",
    )
    geometry = MathematicalFrame(
        objective="Prove the measured quantity is unchanged.",
        domain="geometry",
        goal_kind="prove",
        structural_features=features,
        source_surface="geometric_story",
    )
    algebra_strategies = {
        item.strategy for item in build_reasoning_plan(algebra).strategies
    }
    geometry_strategies = {
        item.strategy for item in build_reasoning_plan(geometry).strategies
    }
    expected = {Strategy.INVARIANT, Strategy.SYMMETRY}
    assert expected <= algebra_strategies
    assert expected <= geometry_strategies


def test_theorem_match_fails_closed_when_precondition_is_missing():
    frame = MathematicalFrame(
        objective="Determine whether a continuous function attains a maximum.",
        domain="analysis",
        goal_kind="prove",
        assumptions=("continuous",),
    )
    theorem = TheoremRecord(
        theorem_id="extreme_value_theorem",
        statement=(
            "A continuous real-valued function on a compact set attains extrema."
        ),
        domains=frozenset({"analysis"}),
        required_conditions=frozenset({"continuous", "compact_domain"}),
        proof_reference="standard-analysis-text",
    )
    match = match_theorems(frame, (theorem,))[0]
    assert match.status == "conditions_missing"
    assert match.missing_conditions == ("compact_domain",)


def test_theorem_match_does_not_ignore_domain_mismatch():
    frame = MathematicalFrame(
        objective="Use a theorem.",
        domain="number_theory",
        goal_kind="prove",
    )
    theorem = TheoremRecord(
        theorem_id="compactness",
        statement="A theorem in analysis.",
        domains=frozenset({"analysis"}),
    )
    assert match_theorems(frame, (theorem,))[0].status == "domain_mismatch"


def test_plan_is_explicitly_not_a_solution():
    frame = MathematicalFrame(
        objective="Find a minimizer.",
        domain="optimization",
        goal_kind="optimize",
        structural_features=frozenset(
            {"bounded_feasible_set", "attainment_question"}
        ),
    )
    plan = build_reasoning_plan(frame)
    assert plan.assurance == "planning_only_not_a_solution"
    assert any(item.strategy == Strategy.EXTREMAL for item in plan.strategies)
    assert any("theorem preconditions" in item for item in plan.mandatory_checks)


def test_unknown_or_empty_features_do_not_create_specialized_theorem_claims():
    frame = MathematicalFrame(
        objective="Prove an arbitrary claim.",
        domain="logic",
        goal_kind="prove",
    )
    plan = build_reasoning_plan(frame)
    assert plan.theorem_matches == ()
    assert all(item.triggered_by for item in plan.strategies)
    with pytest.raises(ValueError):
        MathematicalFrame(objective="", domain="logic", goal_kind="prove")



def test_proof_obligation_graph_builds_dependency_order():
    graph = build_proof_obligation_graph(
        (
            ProofObligation(
                obligation_id="conclusion",
                claim="Derive the target.",
                depends_on=("lemma",),
            ),
            ProofObligation(obligation_id="lemma", claim="Establish the lemma."),
            ProofObligation(obligation_id="definition", claim="Unpack the definition."),
        )
    )
    assert graph.topological_order == ("definition", "lemma", "conclusion")


def test_proof_obligation_graph_rejects_cycles():
    with pytest.raises(ValueError, match="acyclic"):
        build_proof_obligation_graph(
            (
                ProofObligation(obligation_id="a", claim="A", depends_on=("b",)),
                ProofObligation(obligation_id="b", claim="B", depends_on=("a",)),
            )
        )


def test_proof_obligation_graph_rejects_unknown_dependencies():
    with pytest.raises(ValueError, match="Unknown dependencies"):
        build_proof_obligation_graph(
            (ProofObligation(obligation_id="a", claim="A", depends_on=("missing",)),)
        )


def test_evidence_submission_requires_a_reference():
    with pytest.raises(ValueError, match="Submitted evidence"):
        ProofObligation(
            obligation_id="a", claim="A", status="evidence_submitted"
        )


def test_evidence_submission_cannot_skip_unresolved_dependency():
    with pytest.raises(ValueError, match="without submitted evidence"):
        build_proof_obligation_graph(
            (
                ProofObligation(obligation_id="a", claim="A", status="open"),
                ProofObligation(
                    obligation_id="b",
                    claim="B",
                    depends_on=("a",),
                    status="evidence_submitted",
                    evidence_ref="proof-check:case-17",
                ),
            )
        )


def test_evidence_reference_is_not_a_verified_discharge():
    graph = build_proof_obligation_graph(
        (
            ProofObligation(
                obligation_id="a",
                claim="A",
                status="evidence_submitted",
                evidence_ref="untrusted://claimed-proof",
            ),
        )
    )
    assert graph.obligations[0].status == "evidence_submitted"
    assert graph.obligations[0].status != "discharged"


def test_duplicate_obligation_ids_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        build_proof_obligation_graph(
            (
                ProofObligation(obligation_id="a", claim="first"),
                ProofObligation(obligation_id="a", claim="second"),
            )
        )
