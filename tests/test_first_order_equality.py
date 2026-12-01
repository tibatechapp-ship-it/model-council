"""Adversarial tests for equality resolution and superposition."""
from model_council.engine.first_order_logic import FirstOrderLiteral, function, variable
from model_council.engine.first_order_equality import (
    resolve_negative_equalities,
    superpose_first_order_clauses,
    verify_equality_resolution,
    verify_superposition,
)
from model_council.engine.first_order_resolution_search import (
    build_first_order_resolution_refutation,
    verify_first_order_resolution_refutation,
)


def lit(name, *terms, negated=False):
    return FirstOrderLiteral(predicate=name, arguments=tuple(terms), negated=negated)


def test_negative_reflexive_equality_resolves_to_empty_clause():
    clause = (lit("=", variable("x"), variable("x"), negated=True),)
    steps = resolve_negative_equalities(clause)
    assert len(steps) == 1
    assert steps[0].resolvent == ()
    assert verify_equality_resolution(clause, steps[0])


def test_superposition_rewrites_nested_term_and_checker_replays():
    source = (lit("=", function("a"), function("b")),)
    target = (lit("P", function("f", function("a"))),)
    steps = superpose_first_order_clauses(source, target)
    nested = next(step for step in steps if step.position == (0,))
    assert nested.resolvent == (lit("P", function("f", function("b"))),)
    assert verify_superposition(source, target, nested)


def test_superposition_checker_rejects_forged_position_and_resolvent():
    source = (lit("=", function("a"), function("b")),)
    target = (lit("P", function("a")),)
    step = superpose_first_order_clauses(source, target)[0]
    forged = step.model_copy(update={"resolvent": ()})
    assert not verify_superposition(source, target, forged)


def test_search_uses_superposition_then_resolution_for_equality_substitution():
    clauses = (
        (lit("=", function("a"), function("b")),),
        (lit("P", function("a")),),
        (lit("P", function("b"), negated=True),),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.status == "refutation_found"
    assert result.certificate is not None
    assert any(getattr(step.inference, "rule", None) == "superposition"
               for step in result.certificate.steps)
    assert verify_first_order_resolution_refutation(clauses, result.certificate).valid
