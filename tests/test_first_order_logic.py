"""Tests for first-order syntax and inference primitives."""

import pytest

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    FirstOrderLiteral,
    Term,
    apply_formula_substitution,
    apply_term_substitution,
    exists,
    forall,
    free_variables,
    function,
    predicate,
    resolve_first_order_clauses,
    unify_terms,
    variable,
)


def lit(name, *args, negated=False):
    return FirstOrderLiteral(
        predicate=name, arguments=tuple(args), negated=negated
    )


def test_unify_variable_with_nested_function_term():
    x = variable("x")
    target = function("f", function("a"), function("g", variable("y")))
    result = unify_terms(x, target)
    assert result.unified
    assert result.substitution["x"] == target


def test_unify_function_arguments_and_normalize_substitution():
    left = function("pair", variable("x"), variable("y"))
    right = function("pair", function("a"), variable("x"))
    result = unify_terms(left, right)
    assert result.unified
    assert result.substitution == {
        "x": function("a"),
        "y": function("a"),
    }


def test_unification_occurs_check_rejects_infinite_term():
    result = unify_terms(variable("x"), function("f", variable("x")))
    assert not result.unified
    assert "Occurs check" in result.reason


def test_unification_rejects_different_function_symbols_and_arities():
    assert not unify_terms(function("a"), function("b")).unified
    assert not unify_terms(
        function("f", variable("x")), function("f")
    ).unified


def test_term_validation_rejects_arguments_on_variable():
    with pytest.raises(ValueError, match="Variables cannot"):
        Term(kind="variable", symbol="x", arguments=(function("a"),))



def test_term_validation_rejects_excessive_nesting_depth():
    term = function("a")
    for _ in range(64):
        term = function("f", term)
    with pytest.raises(ValueError, match="maximum nesting depth"):
        function("f", term)


def test_free_variables_respect_nested_quantifier_scope():
    formula = forall(
        "x",
        predicate("R", variable("x"), variable("y")),
    )
    assert free_variables(formula) == ("y",)


def test_substitution_does_not_replace_bound_variable():
    formula = forall("x", predicate("R", variable("x")))
    result = apply_formula_substitution(formula, {"x": function("a")})
    assert result == formula


def test_substitution_alpha_renames_to_prevent_capture():
    formula = forall(
        "y",
        predicate("R", variable("x"), variable("y")),
    )
    result = apply_formula_substitution(
        formula, {"x": variable("y")}
    )
    assert result.operator == "forall"
    assert result.variable != "y"
    assert result.operands[0].terms == (
        variable("y"),
        variable(result.variable),
    )
    assert free_variables(result) == ("y",)


def test_quantifier_ast_rejects_missing_binder():
    with pytest.raises(ValueError, match="quantifier"):
        FirstOrderFormula(operator="forall", operands=(predicate("P"),))


def test_first_order_resolution_unifies_complementary_literals():
    left = (
        lit("Human", variable("x")),
        lit("Mortal", variable("x")),
    )
    right = (
        lit("Human", function("socrates"), negated=True),
    )
    results = resolve_first_order_clauses(left, right)
    assert len(results) == 1
    assert results[0].predicate == "Human"
    assert results[0].resolvent == (
        lit("Mortal", function("socrates")),
    )


def test_first_order_resolution_standardizes_variables_apart():
    left = (lit("P", variable("x")),)
    right = (lit("P", variable("x"), negated=True),)
    results = resolve_first_order_clauses(left, right)
    assert len(results) == 1
    assert results[0].substitution["x"] != variable("x")
    assert results[0].resolvent == ()


def test_first_order_resolution_rejects_non_unifiable_literals():
    left = (lit("P", function("a")),)
    right = (lit("P", function("b"), negated=True),)
    assert resolve_first_order_clauses(left, right) == ()


def test_first_order_resolution_rejects_predicate_arity_mismatch():
    left = (lit("P", variable("x")),)
    right = (lit("P", variable("x"), function("a"), negated=True),)
    assert resolve_first_order_clauses(left, right) == ()


def test_first_order_resolution_skips_tautological_resolvent():
    left = (
        lit("P", variable("x")),
        lit("Q", variable("x")),
    )
    right = (
        lit("P", function("a"), negated=True),
        lit("Q", function("a"), negated=True),
    )
    assert resolve_first_order_clauses(left, right) == ()


def test_substitution_recurses_through_function_terms():
    term = function("f", variable("x"), function("g", variable("y")))
    result = apply_term_substitution(
        term, {"x": function("a"), "y": function("b")}
    )
    assert result == function("f", function("a"), function("g", function("b")))


def test_exists_quantifier_tracks_its_bound_variable():
    formula = exists("x", predicate("P", variable("x"), variable("z")))
    assert free_variables(formula) == ("z",)


def test_resolution_standardization_avoids_existing_prefixed_variable_names():
    left = (lit("P", variable("x"), variable("r_x")),)
    right = (lit("P", variable("x"), variable("r_x"), negated=True),)
    results = resolve_first_order_clauses(left, right)
    assert len(results) == 1
    assert results[0].resolvent == ()
    assert results[0].substitution["x"] != variable("r_x")
