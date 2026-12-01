"""Tests for compositional relational Horn-rule induction."""

import pytest

from model_council.engine.first_order_cross_context_generalization import (
    RelationPremiseContext,
)
from model_council.engine.first_order_horn_rule_induction import (
    _build_rule,
    _candidate_rules,
    generate_relational_horn_candidate_shapes,
    induce_relational_horn_rules,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    predicate,
    variable,
)


def _rule_context(context_id: str) -> RelationPremiseContext:
    x, y = variable("x"), variable("y")
    rule = forall(
        "x",
        forall(
            "y",
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("R", x, y), predicate("S", y, x)),
            ),
        ),
    )
    return RelationPremiseContext(context_id=context_id, premises=(rule,))


def test_candidate_grammar_generates_variable_sharing_not_fixed_law_names():
    candidates = list(
        _candidate_rules(("R", "S"), ("x", "y"), 1)
    )
    formulae = [
        _build_rule(body, head)[0]
        for body, head in candidates
    ]

    assert len(candidates) == 48
    assert any(
        formula == _build_rule(
            (("R", ("x", "y")),),
            ("S", ("y", "x")),
        )[0]
        for formula in formulae
    )


def test_induces_cross_predicate_rule_and_checks_holdout():
    report = induce_relational_horn_rules(
        training_contexts=(
            _rule_context("train-a"),
            _rule_context("train-b"),
        ),
        holdout_contexts=(_rule_context("holdout-a"),),
        variable_pool=("x", "y"),
        max_body_atoms=1,
        max_candidates=256,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=300,
        max_model_assignment_checks=5_000,
    )

    matching = [
        item for item in report.candidates
        if item.body_atoms == ("R(x,y)",)
        and item.head_atom == "S(y,x)"
    ]
    assert report.candidate_atom_templates == 8
    assert report.candidate_body_combinations_considered > 0
    assert report.candidate_head_pairs_considered > 0
    assert report.candidate_shapes_emitted == report.examined_candidates
    assert len(matching) == 1
    assert matching[0].status == "held_out_verified"
    assert len(matching[0].training_supports) == 2
    assert matching[0].holdout_evidence[0].proof_certificate_digest


def test_holdout_countermodel_refutes_a_training_derived_rule():
    x, y = variable("x"), variable("y")
    training = _rule_context("train-a")
    holdout = RelationPremiseContext(
        context_id="holdout-open",
        premises=(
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
        ),
    )
    report = induce_relational_horn_rules(
        training_contexts=(training, _rule_context("train-b")),
        holdout_contexts=(holdout,),
        variable_pool=("x", "y"),
        max_body_atoms=1,
        max_candidates=256,
        max_resolution_steps=2_000,
        max_clauses=1_000,
        max_model_domain_size=2,
        max_model_interpretations=300,
        max_model_assignment_checks=5_000,
    )

    matching = next(
        item for item in report.candidates
        if item.body_atoms == ("R(x,y)",)
        and item.head_atom == "S(y,x)"
    )
    assert matching.status == "held_out_refuted"


def test_candidate_budget_and_variable_pool_are_enforced():
    with pytest.raises(ValueError, match="max_candidates"):
        induce_relational_horn_rules(
            training_contexts=(_rule_context("train-a"), _rule_context("train-b")),
            holdout_contexts=(_rule_context("holdout"),),
            variable_pool=("x", "y"),
            max_body_atoms=1,
            max_candidates=10,
        )
    with pytest.raises(ValueError, match="variable_pool"):
        induce_relational_horn_rules(
            training_contexts=(_rule_context("train-a"), _rule_context("train-b")),
            holdout_contexts=(_rule_context("holdout"),),
            variable_pool=("x", "x"),
        )



def test_candidate_shape_generation_has_no_holdout_input():
    training = (_rule_context("train-a"), _rule_context("train-b"))
    first = generate_relational_horn_candidate_shapes(
        training,
        variable_pool=("x", "y"),
        max_body_atoms=2,
        max_candidates=4_096,
    )
    second = generate_relational_horn_candidate_shapes(
        training,
        variable_pool=("x", "y"),
        max_body_atoms=2,
        max_candidates=4_096,
    )

    assert first == second
    assert len(first) > 48
    assert all(
        relation in {"R", "S"}
        for body, head in first
        for relation, _ in body + (head,)
    )
