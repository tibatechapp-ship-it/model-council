from __future__ import annotations

from benchmarks.first_order_selection.adaptive import choose_adaptive_strategy
from benchmarks.first_order_selection.run import CORPUS


def test_adaptive_policy_preserves_factoring_priority():
    strategy, reason = choose_adaptive_strategy(CORPUS["factoring_required_refutation"])
    assert strategy == "fifo"
    assert reason == "preserve_immediate_factoring_opportunity"


def test_adaptive_policy_uses_weighted_for_equality_and_multi_literal_cases():
    equality, equality_reason = choose_adaptive_strategy(
        CORPUS["equality_superposition_refutation"]
    )
    chain, chain_reason = choose_adaptive_strategy(
        CORPUS["linear_first_order_chain"]
    )
    assert (equality, equality_reason) == ("weighted", "equality_inference_present")
    assert (chain, chain_reason) == ("weighted", "multi_literal_clause_present")


def test_adaptive_policy_keeps_unit_only_baseline_on_fifo():
    strategy, reason = choose_adaptive_strategy(CORPUS["direct_ground_refutation"])
    assert strategy == "fifo"
    assert reason == "unit_clause_only_baseline"
