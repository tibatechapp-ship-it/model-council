"""Adversarial tests for first-order factoring and its proof integration."""

from model_council.engine.first_order_factoring import (
    factor_first_order_clause,
    has_first_order_factoring_opportunity,
    verify_first_order_factoring_inference,
)
from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    function,
    variable,
)
from model_council.engine.first_order_resolution_search import (
    build_first_order_resolution_refutation,
    verify_first_order_resolution_refutation,
)


def lit(name, *terms, negated=False):
    return FirstOrderLiteral(
        predicate=name, arguments=tuple(terms), negated=negated
    )


def test_factor_unifies_same_polarity_literals_and_rewrites_clause():
    clause = (
        lit("P", variable("x")),
        lit("P", function("a")),
        lit("Q", variable("x")),
    )
    inferences = factor_first_order_clause(clause)
    assert len(inferences) == 1
    inference = inferences[0]
    assert inference.rule == "factoring"
    assert inference.resolvent == (
        lit("P", function("a")),
        lit("Q", function("a")),
    )
    assert verify_first_order_factoring_inference(clause, inference)


def test_factor_rejects_opposite_polarity_or_different_predicates():
    clause = (
        lit("P", variable("x")),
        lit("P", variable("y"), negated=True),
        lit("Q", variable("y")),
    )
    assert factor_first_order_clause(clause) == ()


def test_independent_factor_checker_rejects_forged_resolvent():
    clause = (lit("P", variable("x")), lit("P", function("a")))
    inference = factor_first_order_clause(clause)[0]
    forged = inference.model_copy(update={"resolvent": ()})
    assert not verify_first_order_factoring_inference(clause, forged)


def test_factor_checker_rejects_cyclic_substitution():
    clause = (lit("P", variable("x")), lit("P", function("a")))
    inference = factor_first_order_clause(clause)[0]
    forged = inference.model_copy(
        update={"substitution": {"x": function("f", variable("x"))}}
    )
    assert not verify_first_order_factoring_inference(clause, forged)


def test_resolution_search_uses_factoring_for_classic_unsatisfiable_set():
    clauses = (
        (
            lit("P", variable("x")),
            lit("P", variable("y")),
        ),
        (
            lit("P", variable("x"), negated=True),
            lit("P", variable("y"), negated=True),
        ),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.status == "refutation_found"
    assert result.certificate is not None
    assert any(
        getattr(step.inference, "rule", None) == "factoring"
        for step in result.certificate.steps
    )
    verified = verify_first_order_resolution_refutation(
        clauses, result.certificate
    )
    assert verified.valid
    assert verified.checked_steps == len(result.certificate.steps)



def test_factoring_opportunity_predicate_matches_generated_factor_presence():
    cases = (
        (lit("P", variable("x")), lit("P", function("a"))),
        (lit("P", variable("x")), lit("P", variable("y"), negated=True)),
        (lit("P", function("a")), lit("P", function("b"))),
        (
            lit("P", variable("x")),
            lit("P", function("a")),
            lit("Q", variable("x"), negated=True),
            lit("Q", function("a")),
        ),
    )
    for clause in cases:
        assert has_first_order_factoring_opportunity(clause) is bool(
            factor_first_order_clause(clause)
        )


def test_factoring_opportunity_detects_factor_without_materializing_all_results():
    clause = (
        lit("P", variable("x")),
        lit("P", function("a")),
        lit("Q", variable("y")),
        lit("Q", function("b")),
    )
    assert has_first_order_factoring_opportunity(clause)
