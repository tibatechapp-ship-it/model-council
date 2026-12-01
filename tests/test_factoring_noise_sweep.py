from benchmarks.first_order_selection.factoring_noise_sweep import (
    SWEEP_CASES,
    build_factoring_noise_case,
)


def test_factoring_noise_sweep_covers_unit_and_binary_noise_levels():
    assert len(SWEEP_CASES) == 10
    assert "factoring_unit_noise_0" in SWEEP_CASES
    assert "factoring_binary_noise_16" in SWEEP_CASES


def test_factoring_noise_case_keeps_the_same_refutation_core():
    baseline = build_factoring_noise_case("unit", 0)
    noisy = build_factoring_noise_case("unit", 8)
    assert baseline[:2] == noisy[:2]
    assert len(noisy) - len(baseline) == 8
