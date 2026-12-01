"""Reproducible FIFO-vs-weighted benchmark using the real first-order search."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    function,
    variable,
)
from model_council.engine.first_order_resolution_search import (
    build_first_order_resolution_refutation,
    verify_first_order_resolution_refutation,
)


def lit(name: str, *terms: Any, negated: bool = False) -> FirstOrderLiteral:
    return FirstOrderLiteral(
        predicate=name, arguments=tuple(terms), negated=negated
    )


CORPUS = {
    "direct_ground_refutation": (
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    ),
    "linear_first_order_chain": (
        (lit("P", function("a")),),
        (lit("P", variable("x"), negated=True), lit("Q", variable("x"))),
        (lit("Q", function("a"), negated=True),),
    ),
    "two_branch_refutation": (
        (lit("P", function("a")),),
        (
            lit("P", variable("x"), negated=True),
            lit("Q", variable("x")),
            lit("R", variable("x")),
        ),
        (lit("Q", function("a"), negated=True),),
        (lit("R", function("a"), negated=True),),
    ),
    "nested_function_refutation": (
        (lit("P", function("a")),),
        (
            lit("P", variable("x"), negated=True),
            lit("Q", function("f", variable("x"))),
        ),
        (lit("Q", function("f", function("a")), negated=True),),
    ),
    "ground_saturation_without_refutation": (
        (lit("P", function("a")),),
        (lit("Q", function("b")),),
    ),
    "irrelevant_clauses_plus_refutation": (
        (lit("U", function("u")),),
        (lit("V", function("v")),),
        (lit("P", function("a")),),
        (lit("P", function("a"), negated=True),),
    ),
    "factoring_required_refutation": (
        (
            lit("P", variable("x")),
            lit("P", function("a")),
        ),
        (lit("P", function("a"), negated=True),),
    ),
    "equality_superposition_refutation": (
        (lit("=", function("a"), function("b")),),
        (lit("P", function("a")),),
        (lit("P", function("b"), negated=True),),
    ),
    "multi_argument_unification_refutation": (
        (lit("R", variable("x"), function("f", variable("x"))),),
        (lit("R", function("a"), function("f", function("a")), negated=True),),
    ),
    "variable_saturation_without_refutation": (
        (lit("P", variable("x")),),
        (lit("Q", function("f", variable("y"))),),
    ),
}



STRATEGIES = ("fifo", "weighted")
EXPECTED_STATUSES = {
    "direct_ground_refutation": "refutation_found",
    "linear_first_order_chain": "refutation_found",
    "two_branch_refutation": "refutation_found",
    "nested_function_refutation": "refutation_found",
    "ground_saturation_without_refutation": "no_refutation_found",
    "irrelevant_clauses_plus_refutation": "refutation_found",
    "factoring_required_refutation": "refutation_found",
    "equality_superposition_refutation": "refutation_found",
    "multi_argument_unification_refutation": "refutation_found",
    "variable_saturation_without_refutation": "no_refutation_found",
}


def build_chain_case(length: int, noise_count: int = 0) -> tuple:
    """Build a linear first-order refutation with optional unrelated premises."""
    if length < 1 or noise_count < 0:
        raise ValueError("length must be positive and noise_count non-negative")
    clauses = [(lit("Chain0", function("a")),)]
    for index in range(length):
        symbol = f"x{index}"
        clauses.append((
            lit(f"Chain{index}", variable(symbol), negated=True),
            lit(f"Chain{index + 1}", variable(symbol)),
        ))
    clauses.append((lit(f"Chain{length}", function("a"), negated=True),))
    for index in range(noise_count):
        clauses.append((lit(f"Noise{index}", function(f"n{index}")),))
    return tuple(clauses)


# Public deterministic extensions: useful for regression and tuning, but not blind.
for _length in (2, 4, 8):
    _name = f"linear_chain_length_{_length}"
    CORPUS[_name] = build_chain_case(_length)
    EXPECTED_STATUSES[_name] = "refutation_found"

for _noise in (4, 12):
    _name = f"linear_chain_with_{_noise}_irrelevant_premises"
    CORPUS[_name] = build_chain_case(4, noise_count=_noise)
    EXPECTED_STATUSES[_name] = "refutation_found"




def run_sample(
    clauses: tuple, strategy: str, expected_status: str
) -> dict[str, Any]:
    tracemalloc.start()
    started = time.perf_counter()
    result = build_first_order_resolution_refutation(
        clauses,
        max_resolution_steps=5_000,
        max_clauses=2_000,
        max_term_depth=8,
        max_literals_per_clause=32,
        given_clause_strategy=strategy,
    )
    elapsed_ms = (time.perf_counter() - started) * 1_000
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    if result.status != expected_status:
        raise RuntimeError(
            f"{strategy} returned {result.status}; expected {expected_status}"
        )

    certificate_valid = None
    if result.certificate is not None:
        verification = verify_first_order_resolution_refutation(
            clauses, result.certificate
        )
        certificate_valid = verification.valid
        if not verification.valid:
            raise RuntimeError(
                f"{strategy} produced a rejected certificate: "
                f"{verification.reason}"
            )

    return {
        "elapsed_ms": elapsed_ms,
        "traced_peak_bytes": peak_bytes,
        "status": result.status,
        "generated_steps": result.generated_steps,
        "certificate_valid": certificate_valid,
    }


def median_absolute_deviation(values: list[float]) -> float:
    """Return the median absolute deviation around the sample median."""
    center = statistics.median(values)
    return statistics.median(abs(value - center) for value in values)


def summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    statuses: dict[str, int] = {}
    for sample in samples:
        statuses[sample["status"]] = statuses.get(sample["status"], 0) + 1
    return {
        "median_elapsed_ms": statistics.median(
            sample["elapsed_ms"] for sample in samples
        ),
        "median_traced_peak_bytes": statistics.median(
            sample["traced_peak_bytes"] for sample in samples
        ),
        "median_generated_steps": statistics.median(
            sample["generated_steps"] for sample in samples
        ),
        "status_counts": statuses,
        "verified_certificate_count": sum(
            sample["certificate_valid"] is True for sample in samples
        ),
        "samples": samples,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=15)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1 or args.repeats > 100:
        parser.error("--repeats must be between 1 and 100")

    results: dict[str, Any] = {}
    for case_name, clauses in CORPUS.items():
        strategy_samples: dict[str, list[dict[str, Any]]] = {
            strategy: [] for strategy in STRATEGIES
        }
        for repeat in range(args.repeats):
            order = STRATEGIES if repeat % 2 == 0 else tuple(reversed(STRATEGIES))
            for strategy in order:
                strategy_samples[strategy].append(
                    run_sample(clauses, strategy, EXPECTED_STATUSES[case_name])
                )
        results[case_name] = {
            strategy: summarize(samples)
            for strategy, samples in strategy_samples.items()
        }

    paired_case_summaries: dict[str, Any] = {}
    for case_name, strategies in results.items():
        fifo_samples = strategies["fifo"]["samples"]
        weighted_samples = strategies["weighted"]["samples"]
        paired_time_ratios = [
            fifo["elapsed_ms"] / max(weighted["elapsed_ms"], 1e-12)
            for fifo, weighted in zip(fifo_samples, weighted_samples, strict=True)
        ]
        paired_step_deltas = [
            fifo["generated_steps"] - weighted["generated_steps"]
            for fifo, weighted in zip(fifo_samples, weighted_samples, strict=True)
        ]
        paired_case_summaries[case_name] = {
            "median_fifo_over_weighted_time_ratio": statistics.median(
                paired_time_ratios
            ),
            "mad_fifo_over_weighted_time_ratio": median_absolute_deviation(
                paired_time_ratios
            ),
            "median_fifo_minus_weighted_steps": statistics.median(
                paired_step_deltas
            ),
            "mad_fifo_minus_weighted_steps": median_absolute_deviation(
                paired_step_deltas
            ),
            "paired_time_ratios": paired_time_ratios,
            "paired_repeats": len(fifo_samples),
        }

    wins = sum(
        item["median_fifo_over_weighted_time_ratio"] > 1
        for item in paired_case_summaries.values()
    )
    losses = sum(
        item["median_fifo_over_weighted_time_ratio"] < 1
        for item in paired_case_summaries.values()
    )
    ties = len(paired_case_summaries) - wins - losses
    case_median_ratios = [
        item["median_fifo_over_weighted_time_ratio"]
        for item in paired_case_summaries.values()
    ]

    payload = {
        "schema_version": 2,
        "benchmark": "first_order_given_clause_fifo_vs_weighted",
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "revision": os.environ.get("GITHUB_SHA", "unknown"),
        },
        "configuration": {
            "repeats": args.repeats,
            "max_resolution_steps": 5_000,
            "max_clauses": 2_000,
            "max_term_depth": 8,
            "max_literals_per_clause": 32,
            "memory_metric": "tracemalloc peak Python allocations; not process RSS",
        },
        "corpus_size": len(CORPUS),
        "corpus_notice": (
            "Public deterministic challenge/tuning corpus; "
            "not blind or held out."
        ),
        "paired_comparison": {
            "case_time_ratio_definition": (
                "Median paired FIFO elapsed_ms / weighted elapsed_ms; "
                "values above 1 favor weighted."
            ),
            "weighted_faster_case_count": wins,
            "weighted_slower_case_count": losses,
            "time_tie_case_count": ties,
            "geometric_mean_of_case_median_ratios": statistics.geometric_mean(
                case_median_ratios
            ),
            "median_of_case_median_ratios": statistics.median(
                case_median_ratios
            ),
            "mad_of_case_median_ratios": median_absolute_deviation(
                case_median_ratios
            ),
            "aggregate_notice": (
                "Descriptive aggregates across public cases; not a "
                "confidence interval or significance test."
            ),
            "per_case": paired_case_summaries,
        },
        "results": results,
    }
    rendered = json.dumps(payload, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
