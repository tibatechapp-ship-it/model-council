from benchmarks.first_order_selection.adaptive_candidate_v1 import (
    CANDIDATE_VALIDATION_CORPUS,
    choose_adaptive_strategy_v1,
)


def test_candidate_v1_uses_weighted_for_factoring_with_multiple_binary_clauses():
    clauses, _ = CANDIDATE_VALIDATION_CORPUS["factoring_binary_noise_3"]
    assert choose_adaptive_strategy_v1(clauses) == (
        "weighted",
        "factoring_with_structural_noise",
    )


def test_candidate_v1_keeps_small_factoring_problem_on_fifo():
    clauses = CANDIDATE_VALIDATION_CORPUS["factoring_binary_noise_1"][0][:2]
    assert choose_adaptive_strategy_v1(clauses) == (
        "fifo",
        "preserve_small_factoring_problem",
    )


def test_candidate_v1_keeps_non_factoring_structural_rules():
    equality, _ = CANDIDATE_VALIDATION_CORPUS["equality_with_unit_noise"]
    chain, _ = CANDIDATE_VALIDATION_CORPUS["linear_chain_with_binary_noise"]
    assert choose_adaptive_strategy_v1(equality)[0] == "weighted"
    assert choose_adaptive_strategy_v1(chain)[0] == "weighted"


def test_candidate_v1_validation_corpus_is_new_and_diverse():
    assert len(CANDIDATE_VALIDATION_CORPUS) == 11
    assert any("mixed_noise" in name for name in CANDIDATE_VALIDATION_CORPUS)
