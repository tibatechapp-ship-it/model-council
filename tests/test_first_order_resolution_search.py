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
    _apply_backward_subsumption,
    _select_next_given_clause,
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
    assert result.standardized_variable_bindings
    assert result.skolem_bindings


def test_formula_entailment_verifies_non_entailment_with_a_finite_model():
    result = prove_first_order_entailment(
        (), predicate("P", function("a"))
    )
    assert result.status == "not_entailed_verified"
    assert result.model_certificate is not None
    assert result.model_verification is not None
    assert result.model_verification.valid


def test_finite_countermodel_preserves_the_exact_universal_witness_binding():
    result = prove_first_order_entailment(
        (), forall("x", predicate("P", variable("x")))
    )
    assert result.status == "not_entailed_verified"
    assert result.model_certificate is not None
    assert result.model_verification is not None
    assert result.model_verification.valid
    assert result.standardized_variable_bindings == (("v_0", "x"),)
    assert result.skolem_bindings == (("skolem_0", "v_0"),)
    skolem_constant = next(
        item for item in result.model_certificate.functions
        if item.symbol == "skolem_0" and item.arity == 0
    )
    assert len(skolem_constant.values) == 1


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


def test_backward_subsumption_deactivates_search_clause_but_preserves_proof_archive():
    clauses = (
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    )
    proof = build_first_order_resolution_refutation(clauses)
    assert proof.certificate is not None
    assert verify_first_order_resolution_refutation(
        clauses, proof.certificate
    ).valid

    general = (lit("P", variable("x")),)
    records = [
        (clauses[0], "p000000"),
        (clauses[1], "p000001"),
        (general, "f000000"),
    ]
    active_ids = {"p000000", "p000001", "f000000"}
    removed = _apply_backward_subsumption(
        general, "f000000", records, active_ids
    )

    assert removed == 1
    assert "p000000" not in active_ids
    assert "p000001" in active_ids
    # The inactive clause remains addressable for replay of older certificates.
    assert records[0] == (clauses[0], "p000000")
    assert verify_first_order_resolution_refutation(
        clauses, proof.certificate
    ).valid


def test_backward_subsumption_budget_does_not_remove_unchecked_clauses():
    general = (lit("P", variable("x")),)
    records = [
        ((lit("P", function("a")),), "p000000"),
        ((lit("P", function("b")),), "p000001"),
        (general, "f000000"),
    ]
    active_ids = {"p000000", "p000001", "f000000"}
    removed = _apply_backward_subsumption(
        general, "f000000", records, active_ids, max_records=1
    )
    assert removed == 1
    # The bounded scan starts from the newest archived parent and leaves the
    # unchecked older record active.
    assert "p000001" not in active_ids
    assert "p000000" in active_ids
    assert len(records) == 3


def test_given_clause_selection_prefers_lower_weight_clause():
    heavy = (
        lit("P", function("f", function("g", function("a")))),
        lit("Q", function("b")),
    )
    light = (lit("R", function("c")),)
    records = [(heavy, "p000000"), (light, "p000001")]
    selected = _select_next_given_clause(
        records, {"p000000", "p000001"}, set(), 0
    )
    assert selected == (light, "p000001")


def test_given_clause_aging_prevents_starvation():
    old_heavy = (
        lit("P", function("f", function("g", function("a")))),
        lit("Q", function("b")),
    )
    new_light = (lit("R", function("c")),)
    records = [(old_heavy, "p000000"), (new_light, "p000001")]
    first = _select_next_given_clause(
        records, {"p000000", "p000001"}, set(), 0
    )
    assert first == (new_light, "p000001")
    processed = {"p000001"}
    later = _select_next_given_clause(
        records, {"p000000", "p000001"}, processed, 100
    )
    assert later == (old_heavy, "p000000")


def test_given_clause_selection_skips_inactive_and_processed_clauses():
    records = [
        ((lit("P", function("a")),), "p000000"),
        ((lit("Q", function("b")),), "p000001"),
    ]
    selected = _select_next_given_clause(
        records, {"p000001"}, {"p000001"}, 10
    )
    assert selected is None


def test_fifo_given_clause_selection_preserves_insertion_order():
    records = [
        ((lit("P", function("f", function("a"))),), "p000000"),
        ((lit("Q", function("b")),), "p000001"),
    ]
    selected = _select_next_given_clause(
        records,
        {"p000000", "p000001"},
        set(),
        0,
        strategy="fifo",
    )
    assert selected == records[0]


def test_search_strategies_both_produce_independently_verified_refutations():
    clauses = (
        (lit("P", function("a")),),
        (
            lit("P", variable("x"), negated=True),
            lit("Q", variable("x")),
        ),
        (lit("Q", function("a"), negated=True),),
    )
    for strategy in ("fifo", "weighted"):
        result = build_first_order_resolution_refutation(
            clauses, given_clause_strategy=strategy
        )
        assert result.status == "refutation_found"
        assert result.certificate is not None
        assert verify_first_order_resolution_refutation(
            clauses, result.certificate
        ).valid


def test_unknown_given_clause_strategy_is_rejected():
    clauses = ((lit("P", function("a")),),)
    try:
        build_first_order_resolution_refutation(
            clauses, given_clause_strategy="random"
        )
    except ValueError as exc:
        assert "given_clause_strategy" in str(exc)
    else:
        raise AssertionError("An unsupported selection strategy was accepted.")


def test_weighted_selection_prioritizes_clause_with_immediate_factoring():
    factorable = (
        lit("P", variable("x")),
        lit("P", function("a")),
    )
    smaller_unit = (lit("P", function("a"), negated=True),)
    records = [
        (smaller_unit, "p000000"),
        (factorable, "p000001"),
    ]
    selected = _select_next_given_clause(
        records, {"p000000", "p000001"}, set(), 0
    )
    assert selected == (factorable, "p000001")



def test_weighted_selection_caches_base_weight_by_clause_id():
    records = [
        (
            (lit("P", variable("x")), lit("P", function("a"))),
            "f000000",
        ),
        ((lit("Q", function("b")),), "p000001"),
    ]
    cache = {}
    first = _select_next_given_clause(
        records,
        {"f000000", "p000001"},
        set(),
        0,
        weight_cache=cache,
    )
    cached = cache.copy()
    second = _select_next_given_clause(
        records,
        {"f000000", "p000001"},
        {first[1]},
        10,
        weight_cache=cache,
    )
    assert first == records[0]
    assert second is not None
    assert cache == cached
    assert set(cache) == {"f000000", "p000001"}
