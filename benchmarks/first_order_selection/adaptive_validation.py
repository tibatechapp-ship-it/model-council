"""Exploratory generated validation set for the frozen structural adaptive policy."""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from model_council.engine.first_order_logic import function, variable

from .adaptive import choose_adaptive_strategy
from .run import build_chain_case, lit, median_absolute_deviation, run_sample


def _unit_noise(count: int) -> tuple:
    return tuple((lit(f"UnitNoise{index}", function(f"u{index}")),) for index in range(count))


def _binary_noise(count: int) -> tuple:
    return tuple(
        (
            lit(f"BinaryNoiseP{index}", variable(f"noise_x{index}")),
            lit(f"BinaryNoiseQ{index}", variable(f"noise_x{index}")),
        )
        for index in range(count)
    )


def build_validation_corpus() -> dict[str, tuple[tuple, str]]:
    a, b, c = function("a"), function("b"), function("c")
    x = variable("x")
    noise_units = _unit_noise(8)
    noise_binary = _binary_noise(8)
    branch = (
        (lit("P", a),),
        (
            lit("P", x, negated=True),
            lit("Q", x),
            lit("R", x),
        ),
        (lit("Q", a, negated=True),),
        (lit("R", a, negated=True),),
    )
    return {
        "binary_noise_then_direct_refutation": (
            (*noise_binary, (lit("P", a),), (lit("P", a, negated=True),)),
            "refutation_found",
        ),
        "unit_noise_then_direct_refutation": (
            (*noise_units, (lit("P", a),), (lit("P", a, negated=True),)),
            "refutation_found",
        ),
        "binary_noise_saturation": (
            noise_binary,
            "no_refutation_found",
        ),
        "factoring_with_binary_noise": (
            (
                (lit("P", x), lit("P", a)),
                (lit("P", a, negated=True),),
                *noise_binary,
            ),
            "refutation_found",
        ),
        "linear_chain_length_3_with_unit_noise": (
            (*build_chain_case(3), *noise_units),
            "refutation_found",
        ),
        "linear_chain_length_6_with_binary_noise": (
            (*build_chain_case(6), *noise_binary),
            "refutation_found",
        ),
        "branching_refutation_with_noise": (
            (*branch, *noise_units),
            "refutation_found",
        ),
        "branching_saturation": (
            ((lit("P", a),), (lit("P", x, negated=True), lit("Q", x), lit("R", x))),
            "no_refutation_found",
        ),
        "equality_refutation_with_noise": (
            (
                (lit("=", a, b),),
                (lit("P", a),),
                (lit("P", b, negated=True),),
                *noise_units,
            ),
            "refutation_found",
        ),
        "equality_saturation_with_noise": (
            ((lit("=", a, b),), (lit("P", c),), *noise_units),
            "no_refutation_found",
        ),
        "multi_argument_refutation_with_noise": (
            (
                (lit("R", x, function("f", x)),),
                (lit("R", a, function("f", a), negated=True),),
                *noise_units,
            ),
            "refutation_found",
        ),
        "nested_binary_saturation": (
            (
                (lit("P", a),),
                (lit("P", x, negated=True), lit("Q", function("f", x))),
                *noise_units,
            ),
            "no_refutation_found",
        ),
    }


VALIDATION_CORPUS = build_validation_corpus()


def _paired_ratio(left: list[float], right: list[float]) -> list[float]:
    return [a / max(b, 1e-12) for a, b in zip(left, right, strict=True)]


def run_validation(repeats: int = 15) -> dict[str, Any]:
    if repeats < 1 or repeats > 100:
        raise ValueError("repeats must be between 1 and 100")
    per_case: dict[str, Any] = {}
    orders = (
        ("fifo", "weighted", "adaptive"),
        ("adaptive", "weighted", "fifo"),
        ("weighted", "fifo", "adaptive"),
    )
    for case_name, (clauses, expected_status) in VALIDATION_CORPUS.items():
        started = time.perf_counter()
        selected, reason = choose_adaptive_strategy(clauses)
        overhead_ms = (time.perf_counter() - started) * 1_000
        samples: dict[str, list[dict[str, Any]]] = {
            "fifo": [], "weighted": [], "adaptive": []
        }
        for repeat in range(repeats):
            for label in orders[repeat % len(orders)]:
                actual = selected if label == "adaptive" else label
                sample = run_sample(clauses, actual, expected_status)
                if label == "adaptive":
                    sample["elapsed_ms"] += overhead_ms
                    sample["selection_overhead_ms"] = overhead_ms
                samples[label].append(sample)
        medians = {
            label: statistics.median(item["elapsed_ms"] for item in values)
            for label, values in samples.items()
        }
        best_baseline = min(medians["fifo"], medians["weighted"])
        best_label = min(("fifo", "weighted"), key=lambda label: medians[label])
        fifo_ratio = _paired_ratio(
            [item["elapsed_ms"] for item in samples["fifo"]],
            [item["elapsed_ms"] for item in samples["adaptive"]],
        )
        weighted_ratio = _paired_ratio(
            [item["elapsed_ms"] for item in samples["weighted"]],
            [item["elapsed_ms"] for item in samples["adaptive"]],
        )
        per_case[case_name] = {
            "expected_status": expected_status,
            "selected_strategy": selected,
            "selection_reason": reason,
            "selection_overhead_ms": overhead_ms,
            "median_elapsed_ms": medians,
            "adaptive_regret_ratio_vs_best_baseline": (
                medians["adaptive"] / max(best_baseline, 1e-12)
            ),
            "adaptive_choice_matches_fastest_baseline": selected == best_label,
            "median_fifo_over_adaptive_ratio": statistics.median(fifo_ratio),
            "mad_fifo_over_adaptive_ratio": median_absolute_deviation(fifo_ratio),
            "median_weighted_over_adaptive_ratio": statistics.median(weighted_ratio),
            "mad_weighted_over_adaptive_ratio": median_absolute_deviation(weighted_ratio),
            "samples": samples,
        }
    regrets = [
        item["adaptive_regret_ratio_vs_best_baseline"]
        for item in per_case.values()
    ]
    return {
        "schema_version": 1,
        "benchmark": "first_order_adaptive_generated_validation",
        "policy_id": "structural-adaptive-v0",
        "policy_frozen": True,
        "production_default_changed": False,
        "validation_set_kind": "generated_public_validation_not_blind",
        "corpus_notice": (
            "These generated structures were authored after structural-adaptive-v0 "
            "was frozen. They are separate from its 15-case tuning corpus, but are "
            "public, locally authored, and not an independent or blind holdout."
        ),
        "configuration": {"repeats": repeats, "policy_overhead_included": True},
        "summary": {
            "case_count": len(per_case),
            "adaptive_choice_matches_fastest_baseline_count": sum(
                item["adaptive_choice_matches_fastest_baseline"]
                for item in per_case.values()
            ),
            "median_adaptive_regret_ratio": statistics.median(regrets),
            "max_adaptive_regret_ratio": max(regrets),
            "geometric_mean_adaptive_regret_ratio": statistics.geometric_mean(regrets),
            "notice": (
                "Exploratory generated validation only; no significance claim or "
                "production promotion is justified."
            ),
        },
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=15)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_validation(args.repeats)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
