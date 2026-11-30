"""Adversarial tests for the independent first-order inference checker."""

from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    function,
    resolve_first_order_clauses,
    variable,
)
from model_council.engine.first_order_resolution_verifier import (
    verify_first_order_resolution_inference,
)


def lit(name, *args, negated=False):
    return FirstOrderLiteral(
        predicate=name, arguments=tuple(args), negated=negated
    )


def example():
    left = (
        lit("Human", variable("x")),
        lit("Mortal", variable("x")),
    )
    right = (lit("Human", function("socrates"), negated=True),)
    inference = resolve_first_order_clauses(left, right)[0]
    return left, right, inference


def test_accepts_valid_single_step_resolution_record():
    left, right, inference = example()
    assert verify_first_order_resolution_inference(left, right, inference)


def test_rejects_wrong_left_parent_index():
    left, right, inference = example()
    forged = inference.model_copy(update={"left_index": 1})
    assert not verify_first_order_resolution_inference(left, right, forged)


def test_rejects_forged_resolvent():
    left, right, inference = example()
    forged = inference.model_copy(update={"resolvent": ()})
    assert not verify_first_order_resolution_inference(left, right, forged)


def test_rejects_forged_predicate_label():
    left, right, inference = example()
    forged = inference.model_copy(update={"predicate": "Knows"})
    assert not verify_first_order_resolution_inference(left, right, forged)


def test_rejects_non_complementary_parent_literals():
    left = (lit("P", variable("x")),)
    right = (lit("P", function("a")),)
    inference = resolve_first_order_clauses(left, right)
    assert inference == ()


def test_checker_handles_standardization_name_collisions():
    left = (lit("P", variable("x"), variable("r_x")),)
    right = (lit("P", variable("x"), variable("r_x"), negated=True),)
    inference = resolve_first_order_clauses(left, right)[0]
    assert verify_first_order_resolution_inference(left, right, inference)


def test_rejects_a_forged_substitution_that_does_not_unify_the_pivot():
    left, right, inference = example()
    forged = inference.model_copy(update={"substitution": {}})
    assert not verify_first_order_resolution_inference(left, right, forged)


def test_rejects_cyclic_forged_substitution():
    left = (lit("P", variable("x")), lit("Q", variable("x")))
    right = (lit("P", function("a"), negated=True),)
    inference = resolve_first_order_clauses(left, right)[0]
    forged = inference.model_copy(
        update={"substitution": {"x": function("f", variable("x"))}}
    )
    assert not verify_first_order_resolution_inference(left, right, forged)


def test_rejects_negative_parent_indices():
    left, right, inference = example()
    forged = inference.model_copy(update={"left_index": -1})
    assert not verify_first_order_resolution_inference(left, right, forged)
