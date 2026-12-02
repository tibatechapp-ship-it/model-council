"""Adversarial tests for bounded finite-model search and replay."""
from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    function,
    predicate,
)
from model_council.engine.first_order_model_finder import (
    find_finite_first_order_model,
    verify_finite_model,
)
from model_council.engine.first_order_resolution_search import (
    prove_first_order_entailment,
)


def lit(name, *terms, negated=False):
    return FirstOrderLiteral(
        predicate=name, arguments=tuple(terms), negated=negated
    )


def test_finite_model_finder_returns_independently_verified_countermodel():
    clauses = (
        (lit("P", function("a")),),
        (lit("Q", function("a"), negated=True),),
    )
    result = find_finite_first_order_model(clauses)
    assert result.status == "model_found"
    assert result.certificate is not None
    verified = verify_finite_model(clauses, result.certificate)
    assert verified.valid
    assert verified.checked_clauses == 2



def test_model_verifier_does_not_reuse_search_evaluator(monkeypatch):
    import model_council.engine.first_order_model_finder as model_finder

    clauses = (
        (lit("P", function("a")),),
        (lit("Q", function("a"), negated=True),),
    )
    result = find_finite_first_order_model(clauses)
    assert result.certificate is not None

    def forbidden(*args, **kwargs):
        raise AssertionError("search evaluator must not be used by verifier")

    monkeypatch.setattr(model_finder, "_clauses_hold", forbidden)
    monkeypatch.setattr(model_finder, "_clause_holds", forbidden)
    monkeypatch.setattr(model_finder, "_evaluate_term", forbidden)
    monkeypatch.setattr(model_finder, "_tuple_index", forbidden)
    monkeypatch.setattr(model_finder, "_signature", forbidden)
    monkeypatch.setattr(model_finder, "_digest", forbidden)

    verification = verify_finite_model(clauses, result.certificate)
    assert verification.valid
    assert verification.checked_clauses == len(clauses)


def test_finite_model_checker_rejects_forged_predicate_table():
    clauses = ((lit("P", function("a")),),)
    result = find_finite_first_order_model(clauses)
    assert result.certificate is not None
    certificate = result.certificate
    predicates = tuple(
        item.model_copy(update={"truth_table": (False,)})
        for item in certificate.predicates
    )
    forged = certificate.model_copy(update={"predicates": predicates})
    assert not verify_finite_model(clauses, forged).valid


def test_finite_model_search_never_calls_bounded_failure_unsatisfiable():
    result = find_finite_first_order_model(
        ((),), max_domain_size=2, max_interpretations=1
    )
    assert result.status == "budget_exhausted"
    assert result.certificate is None


def test_finite_model_search_exhausts_small_domains_without_claiming_unsat():
    clauses = (
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    )
    result = find_finite_first_order_model(
        clauses, max_domain_size=2, max_interpretations=100
    )
    assert result.status == "no_model_within_bounds"
    assert result.certificate is None


def test_entailment_uses_verified_finite_model_for_non_entailment():
    result = prove_first_order_entailment(
        premises=(predicate("P", function("a")),),
        conclusion=predicate("Q", function("a")),
        max_model_domain_size=2,
        max_model_interpretations=100,
    )
    assert result.status == "not_entailed_verified"
    assert result.model_certificate is not None
    assert result.model_verification is not None
    assert result.model_verification.valid


def test_assignment_budget_is_shared_across_candidate_interpretations():
    clauses = ((lit("P", function("a")),),)
    result = find_finite_first_order_model(
        clauses,
        max_domain_size=1,
        max_interpretations=100,
        max_assignment_checks=1,
    )
    assert result.status == "budget_exhausted"
    assert result.candidates_checked == 1
    assert result.certificate is None
