"""Tests for resolution proof generation and independent replay."""

import pytest

from model_council.engine.dpll_search import CNFProblem, LogicClause, LogicLiteral
from model_council.engine.resolution_proofs import (
    ResolutionCertificate,
    build_resolution_refutation,
    verify_resolution_refutation,
)


def lit(name: str, negated: bool = False) -> LogicLiteral:
    return LogicLiteral(variable=name, negated=negated)


def clause(*items: LogicLiteral) -> LogicClause:
    return LogicClause(literals=tuple(items))


def test_unit_contradiction_produces_independently_verified_empty_clause():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    result = build_resolution_refutation(problem)
    assert result.status == "refutation_found"
    assert result.certificate is not None
    assert result.generated_steps == 1
    verification = verify_resolution_refutation(problem, result.certificate)
    assert verification.valid
    assert verification.checked_steps == 1


def test_nontrivial_unsat_problem_produces_replayable_resolution_chain():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(
            clause(lit("P"), lit("Q")),
            clause(lit("P"), lit("Q", True)),
            clause(lit("P", True), lit("Q")),
            clause(lit("P", True), lit("Q", True)),
        ),
    )
    result = build_resolution_refutation(problem)
    assert result.status == "refutation_found"
    assert result.certificate is not None
    assert len(result.certificate.steps) > 1
    assert verify_resolution_refutation(problem, result.certificate).valid


def test_satisfiable_problem_does_not_get_a_fake_refutation():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(clause(lit("P"), lit("Q")),),
    )
    result = build_resolution_refutation(problem)
    assert result.status == "no_refutation_found"
    assert result.certificate is None


def test_resolution_budget_returns_unknown():
    problem = CNFProblem(
        variables=("P", "Q"),
        clauses=(
            clause(lit("P"), lit("Q")),
            clause(lit("P"), lit("Q", True)),
            clause(lit("P", True), lit("Q")),
            clause(lit("P", True), lit("Q", True)),
        ),
    )
    result = build_resolution_refutation(problem, max_resolution_steps=1)
    assert result.status == "unknown"
    assert result.assurance == "resolution_step_budget_reached"


def test_verifier_rejects_certificate_for_different_input():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    other = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P"))),
    )
    certificate = build_resolution_refutation(problem).certificate
    assert certificate is not None
    result = verify_resolution_refutation(other, certificate)
    assert not result.valid
    assert "digest" in result.reason


def test_verifier_rejects_wrong_resolution_pivot():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    certificate = build_resolution_refutation(problem).certificate
    assert certificate is not None
    bad_step = certificate.steps[0].model_copy(update={"pivot": "Q"})
    tampered = certificate.model_copy(update={"steps": (bad_step,)})
    result = verify_resolution_refutation(problem, tampered)
    assert not result.valid
    assert "pivot" in result.reason


def test_verifier_rejects_tampered_resolvent():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    certificate = build_resolution_refutation(problem).certificate
    assert certificate is not None
    bad_step = certificate.steps[0].model_copy(
        update={"resolvent": (lit("P"),)}
    )
    tampered = certificate.model_copy(update={"steps": (bad_step,)})
    result = verify_resolution_refutation(problem, tampered)
    assert not result.valid
    assert "resolvent" in result.reason


def test_verifier_rejects_missing_parent():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    certificate = build_resolution_refutation(problem).certificate
    assert certificate is not None
    bad_step = certificate.steps[0].model_copy(
        update={"left_parent": "r999999"}
    )
    tampered = certificate.model_copy(update={"steps": (bad_step,)})
    result = verify_resolution_refutation(problem, tampered)
    assert not result.valid
    assert "parent" in result.reason


def test_certificate_cannot_claim_nonempty_clause_as_refutation():
    problem = CNFProblem(
        variables=("P",),
        clauses=(clause(lit("P")), clause(lit("P", True))),
    )
    certificate = build_resolution_refutation(problem).certificate
    assert certificate is not None
    bad_step = certificate.steps[0].model_copy(
        update={"resolvent": (lit("P"),)}
    )
    tampered = certificate.model_copy(
        update={"steps": (bad_step,)}
    )
    result = verify_resolution_refutation(problem, tampered)
    assert not result.valid


def test_resolution_step_budget_is_validated():
    problem = CNFProblem(variables=("P",), clauses=(clause(lit("P")),))
    with pytest.raises(ValueError, match="between 1 and 100,000"):
        build_resolution_refutation(problem, max_resolution_steps=0)


def test_resolution_certificate_rejects_extra_fields():
    with pytest.raises(ValueError):
        ResolutionCertificate(
            input_digest="0" * 64,
            steps=(),
            empty_clause_id="r000000",
            trusted=True,
        )


def test_formula_entailment_returns_independently_verified_resolution_proof():
    from model_council.engine.mathematical_logic import atom, implies
    from model_council.engine.resolution_proofs import prove_formula_entailment

    p, q = atom("P"), atom("Q")
    result = prove_formula_entailment((p, implies(p, q)), q)
    assert result.status == "entailed_verified"
    assert result.search_status == "unsat"
    assert result.certificate is not None
    assert result.verification is not None
    assert result.verification.valid
    assert result.assurance == "independent_resolution_certificate_verified"


def test_formula_entailment_returns_original_formula_countermodel():
    from model_council.engine.mathematical_logic import atom, implies
    from model_council.engine.resolution_proofs import prove_formula_entailment

    p, q = atom("P"), atom("Q")
    result = prove_formula_entailment((implies(p, q),), p)
    assert result.status == "counterexample_found"
    assert result.countermodel == {"P": False, "Q": False}
    assert result.certificate is None


def test_formula_proof_budget_exhaustion_is_unknown():
    from model_council.engine.mathematical_logic import atom, implies
    from model_council.engine.resolution_proofs import prove_formula_entailment

    p, q = atom("P"), atom("Q")
    result = prove_formula_entailment(
        (p, implies(p, q)), q, max_resolution_steps=1
    )
    assert result.status == "unknown"
    assert result.search_status == "unsat"
    assert result.certificate is None


def test_resolution_closure_matches_exhaustive_truth_tables_for_small_cnfs():
    from itertools import combinations, product

    pool = (
        clause(lit("P")),
        clause(lit("P", True)),
        clause(lit("Q")),
        clause(lit("Q", True)),
        clause(lit("P"), lit("Q")),
        clause(lit("P"), lit("Q", True)),
        clause(lit("P", True), lit("Q")),
        clause(lit("P", True), lit("Q", True)),
    )
    assignments = tuple(product((False, True), repeat=2))
    for size in range(len(pool) + 1):
        for selected in combinations(pool, size):
            problem = CNFProblem(variables=("P", "Q"), clauses=selected)
            satisfiable = any(
                all(
                    any(
                        assignment[("P", "Q").index(item.variable)]
                        != item.negated
                        for item in current.literals
                    )
                    for current in selected
                )
                for assignment in assignments
            )
            result = build_resolution_refutation(problem)
            if satisfiable:
                assert result.status == "no_refutation_found"
                assert result.certificate is None
            else:
                assert result.status == "refutation_found"
                assert result.certificate is not None
                assert verify_resolution_refutation(
                    problem, result.certificate
                ).valid
