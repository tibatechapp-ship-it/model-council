"""Tests for counterexample-guided relational Horn refinement."""

from model_council.engine.first_order_cross_context_generalization import (
    RelationPremiseContext,
)
from model_council.engine.first_order_horn_cegis import (
    refine_relational_horn_rules_with_counterexamples,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)


def _context(context_id: str, *, counterexample: bool = False):
    x, y = variable("x"), variable("y")
    seed_rule = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), predicate("S", y, x)),
            ),
        ),
    )
    refined_rule = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(
                    FirstOrderFormula(
                        operator="and",
                        operands=(predicate("R", x, y), predicate("S", x, y)),
                    ),
                    predicate("S", y, x),
                ),
            ),
        ),
    )
    if not counterexample:
        premises = (seed_rule, refined_rule)
    else:
        premises = (
            forall("x", forall("y", predicate("R", x, y))),
            forall(
                "x",
                forall(
                    "y",
                    FirstOrderFormula(
                        operator="not", operands=(predicate("S", x, y),)
                    ),
                ),
            ),
        )
    return RelationPremiseContext(context_id=context_id, premises=premises)


def _run(blind_context):
    return refine_relational_horn_rules_with_counterexamples(
        training_contexts=(_context("train-a"), _context("train-b")),
        refinement_contexts=(
            _context("refine-negative", counterexample=True),
        ),
        blind_holdout_contexts=(blind_context,),
        variable_pool=("x", "y"),
        max_candidates=256,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=500,
        max_model_assignment_checks=8_000,
    )


def test_verified_counterexample_guides_body_atom_refinement():
    report = _run(_context("blind-a"))
    assert report.verified_counterexamples == 1
    refined = next(
        item
        for item in report.refined_candidates
        if item.body_atoms == ("R(x,y)", "S(x,y)")
        and item.head_atom == "S(y,x)"
    )
    assert refined.status == "held_out_verified"
    assert tuple(item.context_id for item in refined.holdout_evidence) == (
        "blind-a",
    )
    assert any(
        trace.counterexample_context_id == "refine-negative"
        and trace.refined_candidate_digest == refined.conjecture_digest
        and trace.added_body_atom == "S(x,y)"
        and trace.witness_assignment
        and trace.witness_domain_size >= 1
        and trace.added_atom_truth_at_witness is False
        for trace in report.refinement_traces
    )


def test_blind_holdout_is_reported_but_never_becomes_a_refinement_source():
    report = _run(_context("blind-negative", counterexample=True))
    assert report.refinement_traces
    assert all(
        trace.counterexample_context_id == "refine-negative"
        for trace in report.refinement_traces
    )
    matching = next(
        item
        for item in report.refined_candidates
        if item.body_atoms == ("R(x,y)", "S(x,y)")
        and item.head_atom == "S(y,x)"
    )
    assert matching.status == "held_out_verified"
    assert tuple(item.context_id for item in matching.holdout_evidence) == (
        "blind-negative",
    )
