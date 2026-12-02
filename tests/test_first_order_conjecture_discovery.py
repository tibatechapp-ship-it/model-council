"""Tests for counterexample-first typed conjecture generation."""

import pytest

from model_council.engine.first_order_conjecture_discovery import (
    discover_unary_implications,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    function,
    predicate,
    variable,
)


def test_discovery_proves_supported_implication_and_finds_reverse_countermodel():
    x = variable("x")
    rule = forall(
        "x",
        FirstOrderFormula(
            operator="implies",
            operands=(predicate("P", x), predicate("Q", x)),
        ),
    )
    report = discover_unary_implications(
        (rule,),
        max_model_domain_size=2,
        max_model_interpretations=200,
        max_model_assignment_checks=2_000,
    )

    by_id = {item.conjecture_id: item for item in report.candidates}
    assert report.generated_candidates == 2
    assert by_id["unary-implication:P->Q"].status == "proved"
    assert by_id["unary-implication:P->Q"].proof_certificate_digest is not None
    assert by_id["unary-implication:Q->P"].status == "refuted_by_finite_model"
    assert by_id["unary-implication:Q->P"].countermodel_digest is not None
    assert by_id["unary-implication:Q->P"].countermodel_domain_size is not None
    assert report.proved_count == 1
    assert report.refuted_count == 1
    assert report.unknown_count == 0


def test_discovery_ignores_non_unary_and_ambiguous_predicate_signatures():
    premises = (
        predicate("Unary", function("a")),
        predicate("Binary", function("a"), function("b")),
        predicate("Unary", function("a"), function("b")),
    )
    report = discover_unary_implications(premises)

    assert report.eligible_unary_predicates == ()
    assert report.ignored_non_unary_predicates == ("Binary", "Unary")
    assert report.generated_candidates == 0


def test_discovery_refuses_unbounded_candidate_explosion():
    premises = tuple(predicate(name, function("a")) for name in ("A", "B", "C", "D"))
    with pytest.raises(ValueError, match="Candidate space"):
        discover_unary_implications(premises, max_candidates=4)


def test_discovery_rejects_empty_premise_context():
    with pytest.raises(ValueError, match="At least one typed premise"):
        discover_unary_implications(())
