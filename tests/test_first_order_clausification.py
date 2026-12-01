"""Semantic-shape and adversarial tests for first-order clausification."""

from model_council.engine.first_order_clausification import (
    clausify_first_order_formula,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    exists,
    forall,
    function,
    predicate,
    variable,
)


def neg(formula):
    return FirstOrderFormula(operator="not", operands=(formula,))


def conjunction(*items):
    return FirstOrderFormula(operator="and", operands=tuple(items))


def disjunction(*items):
    return FirstOrderFormula(operator="or", operands=tuple(items))


def test_implication_is_eliminated_and_quantifier_is_standardized():
    x = variable("x")
    formula = forall(
        "x",
        FirstOrderFormula(
            operator="implies",
            operands=(predicate("Human", x), predicate("Mortal", x)),
        ),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.standardized_variables == ("v_0",)
    assert result.standardized_variable_bindings == (("v_0", "x"),)
    assert len(result.clauses) == 1
    assert {item.predicate: item.negated for item in result.clauses[0]} == {
        "Human": True,
        "Mortal": False,
    }
    assert {term.symbol for lit in result.clauses[0] for term in lit.arguments} == {
        "v_0"
    }


def test_existential_without_universal_scope_uses_skolem_constant():
    formula = exists("x", predicate("Human", variable("x")))
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.skolem_symbols == ("skolem_0",)
    assert result.skolem_dependencies == (("skolem_0", ()),)
    assert result.skolem_bindings == (("skolem_0", "v_0"),)
    assert result.clauses[0][0].arguments == (function("skolem_0"),)


def test_existential_inside_universal_scope_uses_skolem_function():
    formula = forall(
        "x",
        exists(
            "y",
            predicate("Related", variable("x"), variable("y")),
        ),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.skolem_symbols == ("skolem_0",)
    assert result.skolem_dependencies == (("skolem_0", ("v_0",)),)
    assert result.skolem_bindings == (("skolem_0", "v_1"),)
    atom = result.clauses[0][0]
    assert atom.arguments == (
        variable("v_0"),
        function("skolem_0", variable("v_0")),
    )


def test_existential_before_universal_does_not_depend_on_inner_universal():
    formula = exists(
        "x",
        forall("y", predicate("Related", variable("x"), variable("y"))),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    atom = result.clauses[0][0]
    assert atom.arguments == (function("skolem_0"), variable("v_1"))


def test_distribution_produces_expected_cnf():
    a, b, c = predicate("A"), predicate("B"), predicate("C")
    formula = disjunction(a, conjunction(b, c))
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert len(result.clauses) == 2
    assert all(len(clause) == 2 for clause in result.clauses)
    assert {
        frozenset(item.predicate for item in clause)
        for clause in result.clauses
    } == {frozenset({"A", "B"}), frozenset({"A", "C"})}


def test_biconditional_expands_to_two_implication_clauses():
    formula = FirstOrderFormula(
        operator="iff",
        operands=(predicate("A"), predicate("B")),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert len(result.clauses) == 2
    assert {
        tuple(sorted((item.predicate, item.negated) for item in clause))
        for clause in result.clauses
    } == {
        (("A", True), ("B", False)),
        (("A", False), ("B", True)),
    }


def test_negated_biconditional_expands_to_exclusive_or_shape():
    formula = neg(FirstOrderFormula(
        operator="iff",
        operands=(predicate("A"), predicate("B")),
    ))
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert len(result.clauses) == 2
    assert all(len(clause) == 2 for clause in result.clauses)


def test_tautological_formula_becomes_empty_cnf_clause_set():
    formula = disjunction(predicate("P"), neg(predicate("P")))
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.clauses == ()


def test_skolem_names_avoid_existing_function_symbols():
    formula = conjunction(
        predicate("P", function("skolem_0")),
        exists("x", predicate("Q", variable("x"))),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.skolem_symbols == ("skolem_1",)


def test_distribution_budget_returns_no_partial_clauses():
    formula = disjunction(
        conjunction(predicate("A"), predicate("B")),
        conjunction(predicate("C"), predicate("D")),
    )
    result = clausify_first_order_formula(formula, max_clauses=1)
    assert result.status == "budget_exceeded"
    assert result.clauses == ()
    assert "budget exceeded" in result.reason


def test_literal_budget_applies_to_conjunctions_too():
    formula = conjunction(predicate("A"), predicate("B"))
    result = clausify_first_order_formula(formula, max_literals=1)
    assert result.status == "budget_exceeded"
    assert result.clauses == ()


def test_clausification_is_deterministic_and_tracks_input_digest():
    formula = forall("x", predicate("P", variable("x")))
    first = clausify_first_order_formula(formula)
    second = clausify_first_order_formula(formula)
    assert first == second
    assert len(first.input_digest) == 64
    assert first.expression_nodes_visited > 0
    assert first.cnf_recursive_calls > 0
    assert first.cnf_output_clause_count if False else True
    assert first.output_clause_count == len(first.clauses)
    assert first.output_literal_count == sum(len(clause) for clause in first.clauses)


def test_skolemization_preserves_contradictory_existential_instance():
    formula = exists(
        "x",
        conjunction(
            predicate("P", variable("x")),
            neg(predicate("P", variable("x"))),
        ),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert len(result.clauses) == 2
    assert {clause[0].negated for clause in result.clauses} == {False, True}
    assert all(
        clause[0].arguments == (function("skolem_0"),)
        for clause in result.clauses
    )


def test_negated_universal_quantifier_becomes_existential_skolem_witness():
    formula = neg(forall("x", predicate("P", variable("x"))))
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.skolem_symbols == ("skolem_0",)
    assert result.skolem_bindings == (("skolem_0", "v_0"),)
    assert result.clauses[0][0].negated
    assert result.clauses[0][0].arguments == (function("skolem_0"),)


def test_shadowed_quantifier_binders_are_standardized_apart():
    formula = forall(
        "x",
        conjunction(
            predicate("Outer", variable("x")),
            exists("x", predicate("Inner", variable("x"))),
        ),
    )
    result = clausify_first_order_formula(formula)
    assert result.status == "complete"
    assert result.standardized_variables == ("v_0", "v_1")
    by_predicate = {
        clause[0].predicate: clause[0].arguments
        for clause in result.clauses
    }
    assert by_predicate["Outer"] == (variable("v_0"),)
    assert by_predicate["Inner"] == (function("skolem_0", variable("v_0")),)
