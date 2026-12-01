"""Tests for binary relation composition conjecture discovery."""

import pytest

from model_council.engine.first_order_binary_composition_discovery import (
    _candidate_id,
    discover_binary_relation_compositions,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)


def _composition(left: str, right: str, result: str) -> FirstOrderFormula:
    x, y, z = variable("x"), variable("y"), variable("z")
    antecedent = FirstOrderFormula(
        operator="and",
        operands=(
            predicate(left, x, y),
            predicate(right, y, z),
        ),
    )
    return forall(
        "x",
        forall(
            "y",
            forall(
                "z",
                FirstOrderFormula(
                    operator="implies",
                    operands=(antecedent, predicate(result, x, z)),
                ),
            ),
        ),
    )


def _binary_implication(left: str, right: str) -> FirstOrderFormula:
    x, y = variable("x"), variable("y")
    return forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(
                    predicate(left, x, y),
                    predicate(right, x, y),
                ),
            ),
        ),
    )


def _candidate(report, left: str, right: str, result: str):
    return next(
        item
        for item in report.candidates
        if (item.left_relation, item.right_relation, item.result_relation)
        == (left, right, result)
    )


def test_discovery_proves_composition_and_finds_counterexample():
    premises = (
        _binary_implication("R", "U"),
        _composition("U", "S", "T"),
    )
    report = discover_binary_relation_compositions(
        premises,
        max_candidates=64,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=300,
        max_model_assignment_checks=5_000,
    )

    target = _candidate(report, "R", "S", "T")
    assert target.status == "proved"
    assert target.proof_certificate_digest is not None
    assert target.countermodel_digest is None

    unsupported = _candidate(report, "R", "R", "T")
    assert unsupported.status == "refuted_by_finite_model"
    assert unsupported.countermodel_digest is not None
    assert unsupported.countermodel_domain_size is not None
    assert report.generated_candidates == 64
    assert report.proved_count >= 1
    assert report.refuted_count >= 1
    assert (
        report.proved_count + report.refuted_count + report.unknown_count
        == report.generated_candidates
    )


def test_discovery_ignores_non_binary_or_mixed_arity_predicates():
    x = variable("x")
    premises = (
        predicate("Unary", x),
        predicate("Binary", x, x),
        predicate("Binary", x),
    )
    report = discover_binary_relation_compositions(premises)

    assert report.eligible_binary_relations == ()
    assert report.ignored_non_binary_relations == ("Binary", "Unary")
    assert report.generated_candidates == 0


def test_discovery_enforces_candidate_space_limit():
    x, y = variable("x"), variable("y")
    premises = tuple(
        predicate(name, x, y) for name in ("R", "S", "T")
    )
    with pytest.raises(ValueError, match="Candidate space"):
        discover_binary_relation_compositions(premises, max_candidates=8)


def test_candidate_ids_do_not_collide_when_relation_names_contain_punctuation():
    first = _candidate_id("A,B", "C", "T")
    second = _candidate_id("A", "B,C", "T")
    assert first != second
    assert len(first) == len("binary-composition:") + 64


def test_discovery_rejects_empty_premise_context():
    with pytest.raises(ValueError, match="At least one typed premise"):
        discover_binary_relation_compositions(())
