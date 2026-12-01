"""Regression tests for the executable propositional proof benchmark."""
from pathlib import Path

from scripts.run_propositional_benchmark import run_suite


def test_public_suite_uses_independent_semantic_oracle_and_checked_proofs():
    report = run_suite(Path("benchmarks/propositional-proof-v1.json"))
    assert report["suite_kind"] == "public_regression_not_hidden_holdout"
    assert report["total"] == 10
    assert report["passed"] == 10
    assert report["entailed_verified"] == report["entailed_total"]
    assert report["counterexamples_checked"] == report["counterexample_total"]
