"""Research-only structural adaptive policy comparison; never changes production defaults."""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from model_council.engine.first_order_factoring import has_first_order_factoring_opportunity
try:
    from .run import CORPUS, EXPECTED_STATUSES, median_absolute_deviation, run_sample
except ImportError:  # direct script execution from the benchmark directory
    from run import CORPUS, EXPECTED_STATUSES, median_absolute_deviation, run_sample


def choose_adaptive_strategy(clauses: tuple) -> tuple[str, str]:
    """Choose FIFO or weighted from input structure, without using search outcomes."""
    if any(has_first_order_factoring_opportunity(clause) for clause in clauses):
        return "fifo", "preserve_immediate_factoring_opportunity"
    if any(literal.predicate == "=" for clause in clauses for literal in clause):
        return "weighted", "equality_inference_present"
    if any(len(clause) > 1 for clause in clauses):
        return "weighted", "multi_literal_clause_present"
    return "fifo", "unit_clause_only_baseline"


def _paired_ratio(left: list[float], right: list[float]) -> list[float]:
    return [a / max(b, 1e-12) for a, b in zip(left, right, strict=True)]


def run_benchmark(repeats: int = 15) -> dict[str, Any]:
    if repeats < 1 or repeats > 100:
        raise ValueError("repeats must be between 1 and 100")

    per_case: dict[str, Any] = {}
    for case_name, clauses in CORPUS.items():
        policy_started = time.perf_counter()
        selected_strategy, reason = choose_adaptive_strategy(clauses)
        policy_overhead_ms = (time.perf_counter() - policy_started) * 1_000
        samples: dict[str, list[dict[str, Any]]] = {
            "fifo": [], "weighted": [], "adaptive": []
        }
        for repeat in range(repeats):
            orders = (
                ("fifo", "weighted", "adaptive"),
                ("adaptive", "weighted", "fifo"),
                ("weighted", "fifo", "adaptive"),
            )
            for label in orders[repeat % len(orders)]:
                actual = selected_strategy if label == "adaptive" else label
                sample = run_sample(
                    clauses, actual, EXPECTED_STATUSES[case_name]
                )
                if label == "adaptive":
                    sample["elapsed_ms"] += policy_overhead_ms
                    sample["selection_overhead_ms"] = policy_overhead_ms
                samples[label].append(sample)

        medians = {
            label: statistics.median(item["elapsed_ms"] for item in values)
            for label, values in samples.items()
        }
        best_baseline = min(medians["fifo"], medians["weighted"])
        best_label = min(("fifo", "weighted"), key=lambda label: medians[label])
        fifo_over_adaptive = _paired_ratio(
            [item["elapsed_ms"] for item in samples["fifo"]],
            [item["elapsed_ms"] for item in samples["adaptive"]],
        )
        weighted_over_adaptive = _paired_ratio(
            [item["elapsed_ms"] for item in samples["weighted"]],
            [item["elapsed_ms"] for item in samples["adaptive"]],
        )
        per_case[case_name] = {
            "selected_strategy": selected_strategy,
            "selection_reason": reason,
            "selection_overhead_ms": policy_overhead_ms,
            "median_elapsed_ms": medians,
            "adaptive_regret_ratio_vs_best_baseline": (
                medians["adaptive"] / max(best_baseline, 1e-12)
            ),
            "adaptive_selected_fastest_baseline": selected_strategy == best_label,
            "median_fifo_over_adaptive_ratio": statistics.median(fifo_over_adaptive),
            "mad_fifo_over_adaptive_ratio": median_absolute_deviation(fifo_over_adaptive),
            "median_weighted_over_adaptive_ratio": statistics.median(weighted_over_adaptive),
            "mad_weighted_over_adaptive_ratio": median_absolute_deviation(weighted_over_adaptive),
            "adaptive_verified_certificate_count": sum(
                item["certificate_valid"] is True for item in samples["adaptive"]
            ),
            "samples": samples,
        }

    regrets = [
        item["adaptive_regret_ratio_vs_best_baseline"]
        for item in per_case.values()
    ]
    return {
        "schema_version": 1,
        "benchmark": "first_order_adaptive_given_clause_research",
        "research_only": True,
        "production_default_changed": False,
        "policy_id": "structural-adaptive-v0",
        "policy_rules": [
            "FIFO when any initial clause has a sound immediate factoring opportunity",
            "Weighted when an equality literal is present",
            "Weighted when any initial clause has more than one literal",
            "FIFO otherwise",
        ],
        "corpus_notice": (
            "The 15-case public corpus was previously used to compare FIFO and "
            "weighted selection. This policy was derived after observing those "
            "results; this run is tuning evidence, not independent validation."
        ),
        "configuration": {"repeats": repeats, "policy_overhead_included": True},
        "summary": {
            "case_count": len(per_case),
            "adaptive_selected_fastest_baseline_count": sum(
                item["adaptive_selected_fastest_baseline"]
                for item in per_case.values()
            ),
            "median_adaptive_regret_ratio": statistics.median(regrets),
            "max_adaptive_regret_ratio": max(regrets),
            "geometric_mean_adaptive_regret_ratio": statistics.geometric_mean(regrets),
            "notice": (
                "Descriptive results on a public tuning corpus; not a holdout, "
                "significance test, or justification for production promotion."
            ),
        },
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=15)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_benchmark(args.repeats)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
