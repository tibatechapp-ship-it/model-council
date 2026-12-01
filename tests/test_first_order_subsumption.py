"""Adversarial tests for bounded first-order clause subsumption."""

from model_council.engine.first_order_logic import FirstOrderLiteral, function, variable
from model_council.engine.first_order_subsumption import first_order_clause_subsumes


def lit(name, *terms, negated=False):
    return FirstOrderLiteral(predicate=name, arguments=tuple(terms), negated=negated)


def test_variable_clause_subsumes_ground_instance():
    general = (lit("P", variable("x")), lit("Q", variable("x")))
    specific = (lit("Q", function("a")), lit("P", function("a")))
    assert first_order_clause_subsumes(general, specific) is True


def test_shared_variable_constraints_are_preserved():
    general = (lit("P", variable("x")), lit("Q", variable("x")))
    inconsistent = (lit("P", function("a")), lit("Q", function("b")))
    assert first_order_clause_subsumes(general, inconsistent) is False


def test_target_variables_are_rigid_not_instantiated():
    general = (lit("P", function("a")),)
    target = (lit("P", variable("x")),)
    assert first_order_clause_subsumes(general, target) is False


def test_subsumption_requires_matching_polarity_and_distinct_literals():
    assert first_order_clause_subsumes(
        (lit("P", variable("x")), lit("P", variable("y"))),
        (lit("P", function("a")),),
    ) is False
    assert first_order_clause_subsumes(
        (lit("P", variable("x"), negated=True),),
        (lit("P", function("a")),),
    ) is False


def test_empty_clause_subsumes_every_clause():
    assert first_order_clause_subsumes((), (lit("P"),)) is True


def test_matching_budget_exhaustion_is_unknown_not_false():
    patterns = tuple(lit("P", variable(f"x{i}")) for i in range(4))
    targets = tuple(lit("P", function(f"c{i}")) for i in range(8))
    assert first_order_clause_subsumes(patterns, targets, max_match_attempts=1) is None


def test_nested_function_matching_checks_symbol_and_argument_structure():
    pattern = (lit("P", function("f", variable("x"))),)
    matching = (lit("P", function("f", function("a"))),)
    different_symbol = (lit("P", function("g", function("a"))),)
    assert first_order_clause_subsumes(pattern, matching) is True
    assert first_order_clause_subsumes(pattern, different_symbol) is False
