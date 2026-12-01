"""Tests for verified premise-support minimization."""

import pytest

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)
from model_council.engine.first_order_support_minimization import (
    minimize_entailment_support,
)


def _unary_implication(left: str, right: str) -> FirstOrderFormula:
    x = variable("x")
    return forall(
        "x",
        FirstOrderFormula(
            operator="implies",
            operands=(predicate(left, x), predicate(right, x)),
        ),
    )


def test_finds_sufficient_support_and_certifies_each_retained_premise():
    premises = (
        _unary_implication("P", "Q"),
        _unary_implication("Q", "R"),
        _unary_implication("S", "T"),
    )
    conclusion = _unary_implication("P", "R")

    report = minimize_entailment_support(
        premises,
        conclusion,
        max_entailment_checks=16,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=5_000,
    )

    assert report.status == "sufficient_verified"
    assert report.support_premise_indices == (0, 1)
    assert report.minimality_status == "deletion_minimal_verified"
    assert report.proof_certificate_digest is not None
    assert tuple(item.premise_index for item in report.removal_witnesses) == (
        0,
        1,
    )
    assert report.unresolved_removal_indices == ()
    assert report.entailment_checks == 4
    assert report.resolution_steps > 0
    assert report.model_search_interpretations > 0
    assert report.model_search_assignment_checks > 0
    assert report.model_verification_assignment_checks > 0
    assert report.clausification_expression_nodes > 0
    assert report.clausification_recursive_calls > 0
    assert report.clausification_output_clauses > 0
    assert report.clausification_output_literals > 0
    assert report.binary_resolution_unification_attempts > 0
    assert report.subsumption_calls > 0
    assert report.subsumption_literal_match_attempts > 0


def test_does_not_claim_support_when_original_entailment_is_unproved():
    premises = (_unary_implication("P", "Q"),)
    conclusion = _unary_implication("P", "R")

    report = minimize_entailment_support(
        premises,
        conclusion,
        max_entailment_checks=4,
        max_model_domain_size=2,
        max_model_interpretations=100,
        max_model_assignment_checks=2_000,
    )

    assert report.status == "not_established"
    assert report.proof_certificate_digest is None
    assert report.minimality_status == "not_assessed"


def test_enforces_recheck_budget():
    with pytest.raises(ValueError, match="max_entailment_checks"):
        minimize_entailment_support(
            (_unary_implication("P", "Q"),),
            _unary_implication("P", "Q"),
            max_entailment_checks=0,
        )


def test_rejects_non_formula_inputs():
    with pytest.raises(TypeError, match="Every premise"):
        minimize_entailment_support(
            ("not-a-formula",),
            _unary_implication("P", "Q"),
        )
