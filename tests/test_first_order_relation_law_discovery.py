"""Tests for bounded binary-relation law induction."""

import pytest

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)
from model_council.engine.first_order_relation_law_discovery import (
    _make_law,
    discover_binary_relation_laws,
)


def _candidate(report, relation: str, law: str):
    return next(
        item for item in report.candidates
        if item.relation == relation and item.law == law
    )


def test_discovers_and_independently_proves_supplied_relation_laws():
    x, y = variable("x"), variable("y")
    premises = (
        _make_law("R", "reflexive"),
        _make_law("R", "symmetric"),
        _make_law("R", "transitive"),
    )
    report = discover_binary_relation_laws(
        premises,
        max_candidates=8,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=300,
        max_model_assignment_checks=5_000,
    )

    assert report.eligible_binary_relations == ("R",)
    assert report.generated_candidates == 3
    for law in ("reflexive", "symmetric", "transitive"):
        result = _candidate(report, "R", law)
        assert result.status == "proved"
        assert result.proof_certificate_digest is not None
        assert result.countermodel_digest is None


def test_signature_excludes_mixed_and_non_binary_predicates():
    x = variable("x")
    premises = (
        predicate("Unary", x),
        predicate("Mixed", x),
        predicate("Mixed", x, x),
        predicate("Binary", x, x),
    )
    report = discover_binary_relation_laws(premises)

    assert report.eligible_binary_relations == ("Binary",)
    assert report.ignored_non_binary_relations == ("Mixed", "Unary")
    assert report.generated_candidates == 3


def test_law_subset_and_candidate_budget_are_validated():
    x, y = variable("x"), variable("y")
    premises = (predicate("R", x, y),)
    with pytest.raises(ValueError, match="laws"):
        discover_binary_relation_laws(premises, laws=())
    with pytest.raises(ValueError, match="Candidate space"):
        discover_binary_relation_laws(premises, max_candidates=2)


def test_rejects_empty_or_untyped_premises():
    with pytest.raises(ValueError, match="At least one"):
        discover_binary_relation_laws(())
    with pytest.raises(TypeError, match="Every premise"):
        discover_binary_relation_laws(("not-a-formula",))
