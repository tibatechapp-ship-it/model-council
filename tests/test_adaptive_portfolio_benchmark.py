"""Contract test for the real adaptive portfolio evaluation runner."""

from benchmarks.first_order_selection.adaptive_portfolio import run_benchmark


def test_adaptive_portfolio_benchmark_runs_and_verifies_all_proofs():
    report = run_benchmark(repeats=1)

    assert report["benchmark"] == "first_order_fixed_vs_adaptive_portfolio"
    assert report["corpus"]["case_count"] == 12
    assert report["summary"]["all_runs_verified"] is True
    assert set(report["per_case"]) == {
        f"chain_{length}_noise_{noise}"
        for length in (1, 2, 4, 8)
        for noise in (0, 8, 24)
    }
