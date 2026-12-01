"""Tests for bounded first-order resolution and independent certificate replay."""

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    FirstOrderLiteral,
    exists,
    forall,
    function,
    predicate,
    variable,
)
from model_council.engine.first_order_resolution_search import (
    build_first_order_resolution_refutation,
    prove_first_order_entailment,
    verify_first_order_resolution_refutation,
)


def lit(name, *terms, negated=False):
    return FirstOrderLiteral(
        predicate=name, arguments=tuple(terms), negated=negated
    )


def test_search_finds_and_independently_verifies_simple_refutation():
    clauses = (
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.status == "refutation_found"
    assert result.certificate is not None
    verified = verify_first_order_resolution_refutation(
        clauses, result.certificate
    )
    assert verified.valid
    assert verified.checked_steps == 1


def test_replay_rejects_certificate_for_different_input_clauses():
    clauses = (
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.certificate is not None
    changed = ((lit("P", function("b")),), clauses[1])
    verified = verify_first_order_resolution_refutation(
        changed, result.certificate
    )
    assert not verified.valid
    assert verified.checked_steps == 0


def test_replay_rejects_forged_resolvent_in_proof_step():
    clauses = (
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.certificate is not None
    step = result.certificate.steps[0]
    forged_inference = step.inference.model_copy(update={"resolvent": (
        lit("Forged"),
    )})
    forged_step = step.model_copy(update={"inference": forged_inference})
    forged_certificate = result.certificate.model_copy(
        update={"steps": (forged_step,)}
    )
    verified = verify_first_order_resolution_refutation(
        clauses, forged_certificate
    )
    assert not verified.valid


def test_multi_step_resolution_uses_earlier_derived_clauses():
    clauses = (
        (lit("P", function("a")),),
        (
            lit("P", variable("x"), negated=True),
            lit("Q", variable("x")),
        ),
        (lit("Q", function("a"), negated=True),),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.status == "refutation_found"
    assert result.certificate is not None
    assert len(result.certificate.steps) >= 2
    assert any(
        step.left_parent.startswith("f") or step.right_parent.startswith("f")
        for step in result.certificate.steps[1:]
    )
    assert verify_first_order_resolution_refutation(
        clauses, result.certificate
    ).valid


def test_budget_exhaustion_is_unknown_not_a_negative_answer():
    clauses = (
        (lit("P", function("a")),),
        (
            lit("P", variable("x"), negated=True),
            lit("Q", variable("x")),
        ),
        (lit("Q", function("a"), negated=True),),
    )
    result = build_first_order_resolution_refutation(
        clauses, max_resolution_steps=1
    )
    assert result.status == "unknown"
    assert result.assurance == "resource_budget_or_term_bound_reached"


def test_saturation_without_refutation_is_not_claimed_as_satisfiable():
    clauses = ((lit("P", function("a")),),)
    result = build_first_order_resolution_refutation(clauses)
    assert result.status == "no_refutation_found"
    assert result.assurance == "search_exhausted_without_refutation_not_a_model"


def test_term_depth_pruning_returns_unknown():
    clauses = (
        (lit("P", function("a")),),
        (
            lit("P", variable("x"), negated=True),
            lit("Q", function("f", variable("x"))),
        ),
        (lit("Q", function("f", function("a")), negated=True),),
    )
    result = build_first_order_resolution_refutation(
        clauses, max_term_depth=0
    )
    assert result.status == "unknown"


def test_formula_entailment_returns_only_independently_verified_proofs():
    x = variable("x")
    premises = (
        forall("x", predicate("Human", x)),
        forall(
            "x",
            FirstOrderFormula(
                operator="implies",
                operands=(predicate("Human", x), predicate("Mortal", x)),
            ),
        ),
    )
    conclusion = forall("x", predicate("Mortal", variable("x")))
    result = prove_first_order_entailment(premises, conclusion)
    assert result.status == "entailed_verified"
    assert result.verification is not None
    assert result.verification.valid
    assert result.input_formula_digest is not None
    assert len(result.input_formula_digest) == 64
    assert result.clauses is not None
    assert result.standardized_variables
    assert result.skolem_dependencies


def test_formula_entailment_verifies_non_entailment_with_a_finite_model():
    result = prove_first_order_entailment(
        (), predicate("P", function("a"))
    )
    assert result.status == "not_entailed_verified"
    assert result.model_certificate is not None
    assert result.model_verification is not None
    assert result.model_verification.valid


def test_existential_formula_can_be_used_in_refutation():
    premise = exists("x", predicate("P", variable("x")))
    conclusion = exists("x", predicate("P", variable("x")))
    result = prove_first_order_entailment((premise,), conclusion)
    assert result.status == "entailed_verified"


def test_search_prunes_resolvent_subsumed_by_an_existing_clause():
    clauses = (
        (lit("P", variable("x")),),
        (
            lit("S", function("a"), negated=True),
            lit("P", function("a")),
        ),
        (lit("S", function("a")),),
    )
    result = build_first_order_resolution_refutation(clauses)
    assert result.status == "no_refutation_found"
    assert result.generated_steps == 0
