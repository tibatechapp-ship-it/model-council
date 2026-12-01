"""Tests for cross-context support synthesis and held-out evaluation."""

import pytest

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)
from model_council.engine.first_order_relation_law_discovery import _make_law
from model_council.engine.first_order_cross_context_generalization import (
    RelationPremiseContext,
    synthesize_relation_laws_across_contexts,
)


def _context(context_id: str, law: str) -> RelationPremiseContext:
    return RelationPremiseContext(
        context_id=context_id,
        premises=(_make_law("R", law),),
    )


def test_synthesizes_recurrent_training_support_and_checks_untouched_holdout():
    report = synthesize_relation_laws_across_contexts(
        training_contexts=(
            _context("train-a", "transitive"),
            _context("train-b", "transitive"),
        ),
        holdout_contexts=(_context("holdout-a", "transitive"),),
        laws=("transitive",),
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=300,
        max_model_assignment_checks=5_000,
    )

    assert report.training_signature_intersection == ("R",)
    assert report.generated_candidates == 1
    candidate = report.candidates[0]
    assert candidate.law == "transitive"
    assert {item.context_id for item in candidate.training_supports} == {
        "train-a", "train-b"
    }
    assert all(item.support_indices == (0,) for item in candidate.training_supports)
    assert candidate.generalization_status == "held_out_verified"
    assert candidate.held_out_contexts[0].status == "proved"
    assert candidate.held_out_contexts[0].proof_certificate_digest is not None


def test_holdout_is_not_used_to_create_candidates():
    report = synthesize_relation_laws_across_contexts(
        training_contexts=(
            _context("train-a", "transitive"),
            _context("train-b", "transitive"),
        ),
        holdout_contexts=(
            RelationPremiseContext(
                context_id="holdout-without-R",
                premises=(predicate("S", variable("x"), variable("y")),),
            ),
        ),
        laws=("transitive",),
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=300,
        max_model_assignment_checks=5_000,
    )

    assert report.generated_candidates == 1
    assert report.candidates[0].generalization_status == "held_out_unknown"
    assert report.candidates[0].held_out_contexts[0].status == "unknown"


def test_requires_distinct_train_and_holdout_contexts_and_valid_threshold():
    context = _context("same", "transitive")
    with pytest.raises(ValueError, match="globally unique"):
        synthesize_relation_laws_across_contexts(
            (context, _context("train-b", "transitive")),
            (context,),
            laws=("transitive",),
        )
    with pytest.raises(ValueError, match="min_training_contexts"):
        synthesize_relation_laws_across_contexts(
            (_context("train-a", "transitive"),),
            (_context("holdout", "transitive"),),
            min_training_contexts=2,
        )
