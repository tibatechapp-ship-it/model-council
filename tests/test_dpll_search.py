"""Regression tests for deterministic DPLL SAT search."""

import pytest

from model_council.engine.mathematical_logic import evaluate_formula
from model_council.engine.dpll_search import (
    CNFProblem,
    LogicClause,
    LogicLiteral,
    solve_cnf,
)


def lit(name: str, negated: bool = False) -> LogicLiteral:
    return LogicLiteral(variable=name, negated=negated)


def clause(*literals: LogicLiteral) -> LogicClause:
    return LogicClause(literals=tuple(literals))


def test_unit_clause_produces_a_checked_satisfying_model():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(clause(lit("P")), clause(lit("Q", True), lit("P"))),
    )
    result = solve_cnf(problem)
    assert result.status == "sat"
    assert result.model == {"P": True, "Q": False}
    assert result.propagations == 1
    assert result.assurance == "model_checked_against_all_clauses"


def test_contradictory_unit_clauses_are_unsatisfiable():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    result = solve_cnf(problem)
    assert result.status == "unsat"
    assert result.conflicts == 1
    assert result.assurance == "bounded_dpll_search_exhausted"


def test_dpll_finds_solution_requiring_a_decision():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(
            clause(lit("P"), lit("Q")),
            clause(lit("P", True), lit("Q")),
        ),
    )
    result = solve_cnf(problem)
    assert result.status == "sat"
    assert result.model is not None
    assert result.model["Q"] is True
    assert result.decisions >= 1


def test_dpll_exhausts_both_branches_for_nontrivial_unsat_problem():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(
            clause(lit("P"), lit("Q")),
            clause(lit("P"), lit("Q", True)),
            clause(lit("P", True), lit("Q")),
            clause(lit("P", True), lit("Q", True)),
        ),
    )
    result = solve_cnf(problem)
    assert result.status == "unsat"
    assert result.decisions >= 2
    assert result.conflicts >= 2
    assert any(event.kind == "backtrack" for event in result.trace)


def test_search_limit_returns_unknown_not_a_false_unsat_claim():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(clause(lit("P"), lit("Q")),),
    )
    result = solve_cnf(problem, max_search_nodes=1)
    assert result.status == "unknown"
    assert result.assurance == "search_limit_reached"


def test_empty_cnf_is_satisfiable():
    problem = CNFProblem(variables=("P",), clauses=())
    result = solve_cnf(problem)
    assert result.status == "sat"
    assert result.model == {"P": False}


def test_duplicate_variable_declarations_are_rejected():
    with pytest.raises(ValueError, match="must be unique"):
        CNFProblem(variables=("P", "P"), clauses=())


def test_undeclared_clause_variables_are_rejected():
    with pytest.raises(ValueError, match="Undeclared variables"):
        CNFProblem(variables=("P",), clauses=(clause(lit("Q")),))


def test_duplicate_and_tautological_clause_literals_are_rejected():
    with pytest.raises(ValueError, match="Duplicate literals"):
        clause(lit("P"), lit("P"))
    with pytest.raises(ValueError, match="tautological"):
        clause(lit("P"), lit("P", True))


def test_search_node_limit_is_validated():
    problem = CNFProblem(variables=("P",), clauses=())
    with pytest.raises(ValueError, match="between 1 and 1,000,000"):
        solve_cnf(problem, max_search_nodes=0)


def test_tseitin_dpll_proves_modus_ponens_from_formula_trees():
    from model_council.engine.dpll_search import check_formula_entailment
    from model_council.engine.mathematical_logic import atom, implies

    p, q = atom("P"), atom("Q")
    result = check_formula_entailment((p, implies(p, q)), q)
    assert result.status == "entailed"
    assert result.countermodel is None
    assert result.search.status == "unsat"


def test_tseitin_dpll_returns_countermodel_for_invalid_argument():
    from model_council.engine.dpll_search import check_formula_entailment
    from model_council.engine.mathematical_logic import atom, implies

    p, q = atom("P"), atom("Q")
    result = check_formula_entailment((implies(p, q),), p)
    assert result.status == "counterexample_found"
    assert result.countermodel == {"P": False, "Q": False}
    assert result.search.status == "sat"


def test_tseitin_dpll_checks_tautology_without_premises():
    from model_council.engine.dpll_search import check_formula_entailment
    from model_council.engine.mathematical_logic import atom, disjunction, negate

    p = atom("P")
    result = check_formula_entailment((), disjunction(p, negate(p)))
    assert result.status == "entailed"


def test_tseitin_encoding_handles_biconditional_and_nested_negation():
    from model_council.engine.dpll_search import check_formula_entailment
    from model_council.engine.mathematical_logic import atom, iff, negate

    p, q = atom("P"), atom("Q")
    result = check_formula_entailment(
        (iff(p, q),), negate(iff(p, q))
    )
    assert result.status == "counterexample_found"
    assert result.countermodel is not None
    assert result.countermodel["P"] == result.countermodel["Q"]


def test_formula_entailment_propagates_search_budget_as_unknown():
    from model_council.engine.dpll_search import check_formula_entailment
    from model_council.engine.mathematical_logic import atom, iff

    p, q = atom("P"), atom("Q")
    result = check_formula_entailment(
        (), iff(p, q), max_search_nodes=1
    )
    assert result.status == "unknown"
    assert result.assurance == "search_limit_reached"


def test_tseitin_and_dpll_agree_with_exhaustive_truth_tables():
    from model_council.engine.dpll_search import check_formula_entailment
    from model_council.engine.mathematical_logic import (
        atom,
        check_entailment,
        conjunction,
        disjunction,
        iff,
        implies,
        negate,
    )

    p, q = atom("P"), atom("Q")
    formulas = (
        p,
        q,
        negate(p),
        negate(q),
        conjunction(p, q),
        disjunction(p, q),
        implies(p, q),
        implies(q, p),
        iff(p, q),
        negate(conjunction(p, q)),
        disjunction(p, negate(q)),
    )
    for premise in formulas:
        for conclusion in formulas:
            expected = check_entailment((premise,), conclusion)
            actual = check_formula_entailment((premise,), conclusion)
            assert (actual.status == "entailed") is expected.valid
            if actual.status == "counterexample_found":
                assert actual.countermodel is not None
                assert evaluate_formula(premise, actual.countermodel)
                assert not evaluate_formula(conclusion, actual.countermodel)
