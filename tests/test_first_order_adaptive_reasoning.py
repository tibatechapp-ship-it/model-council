"""Tests for the budgeted adaptive first-order search portfolio."""

from model_council.engine.first_order_adaptive_reasoning import (
    prove_first_order_entailment_adaptive,
)
from model_council.engine.first_order_logic import function, predicate


def test_adaptive_portfolio_stops_after_independently_verified_proof():
    fact = predicate("P", function("a"))
    result = prove_first_order_entailment_adaptive(
        (fact,), fact, max_resolution_steps=20, max_clauses=20
    )

    assert result.status == "entailed_verified"
    assert len(result.attempts) == 1
    assert result.attempts[0].strategy == "weighted"
    assert result.result.verification is not None
    assert result.result.verification.valid
    assert result.strategy_switches == 0


def test_adaptive_portfolio_switches_when_first_lane_is_inconclusive():
    premise = predicate("P", function("a"))
    conclusion = predicate("Q", function("a"))
    result = prove_first_order_entailment_adaptive(
        (premise,),
        conclusion,
        max_resolution_steps=20,
        max_clauses=20,
        max_model_domain_size=1,
        max_model_interpretations=1,
        max_model_assignment_checks=10,
    )

    assert len(result.attempts) == 2
    assert [item.strategy for item in result.attempts] == ["weighted", "fifo"]
    assert result.strategy_switches == 1
    assert result.total_search_steps == sum(
        item.search_steps for item in result.attempts
    )
    assert result.total_search_steps <= 20
    assert result.status in {"unknown", "no_refutation_found"}


def test_adaptive_portfolio_rejects_too_small_global_budget():
    fact = predicate("P", function("a"))
    try:
        prove_first_order_entailment_adaptive(
            (fact,), fact, max_resolution_steps=1
        )
    except ValueError as exc:
        assert "max_resolution_steps" in str(exc)
    else:
        raise AssertionError("A portfolio without budget for both lanes was accepted.")
