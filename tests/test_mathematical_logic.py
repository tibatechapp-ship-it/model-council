"""Tests for the bounded propositional-logic semantic kernel."""

import pytest

from model_council.engine.mathematical_logic import (
    atom,
    check_entailment,
    conjunction,
    disjunction,
    evaluate_formula,
    iff,
    LogicFormula,
    implies,
    negate,
    truth_table,
)


def test_implication_identity_is_a_tautology():
    p = atom("P")
    result = truth_table(implies(p, p))
    assert result.classification == "tautology"
    assert len(result.rows) == 2
    assert all(row.value for row in result.rows)


def test_excluded_middle_is_a_tautology():
    p = atom("P")
    result = truth_table(disjunction(p, negate(p)))
    assert result.classification == "tautology"


def test_contradiction_and_contingency_are_distinguished():
    p, q = atom("P"), atom("Q")
    assert truth_table(conjunction(p, negate(p))).classification == "contradiction"
    assert truth_table(conjunction(p, q)).classification == "contingent"


def test_biconditional_matches_equal_truth_values():
    p, q = atom("P"), atom("Q")
    result = truth_table(iff(p, q))
    assert [row.value for row in result.rows] == [True, False, False, True]


def test_modus_ponens_is_semantically_valid():
    p, q = atom("P"), atom("Q")
    result = check_entailment((p, implies(p, q)), q)
    assert result.valid
    assert result.countermodel is None
    assert result.checked_valuations == 4


def test_invalid_argument_returns_a_concrete_countermodel():
    p, q = atom("P"), atom("Q")
    result = check_entailment((implies(p, q),), p)
    assert not result.valid
    assert result.countermodel == {"P": False, "Q": False} or (
        result.countermodel == {"P": True, "Q": True}
    )
    assert result.checked_valuations <= 4


def test_entailment_with_no_premises_checks_tautologicity():
    p = atom("P")
    assert check_entailment((), implies(p, p)).valid
    assert not check_entailment((), p).valid


def test_evaluation_rejects_missing_and_non_boolean_assignments():
    p = atom("P")
    with pytest.raises(ValueError, match="Missing truth assignments"):
        evaluate_formula(p, {})
    with pytest.raises(ValueError, match="actual booleans"):
        evaluate_formula(p, {"P": 1})


def test_formula_shape_is_validated():
    with pytest.raises(ValueError, match="exactly one operand"):
        LogicFormula(operator="not")


def test_truth_table_has_a_hard_variable_limit():
    formula = conjunction(*(atom(f"P{i}") for i in range(4)))
    with pytest.raises(ValueError, match="limit is 3"):
        truth_table(formula, max_variables=3)


def test_entailment_has_a_hard_variable_limit():
    formulas = tuple(atom(f"P{i}") for i in range(4))
    with pytest.raises(ValueError, match="limit is 3"):
        check_entailment(formulas[:-1], formulas[-1], max_variables=3)
