"""Paired benchmark for fixed versus adaptive first-order proof search.

Uses generated, typed first-order entailment tasks and the production proof
entry points. Every claimed proof must carry a certificate accepted by the
independent replay verifier. The corpus is public and is not a blind holdout.
"""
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

from model_council.engine.first_order_adaptive_reasoning import (
    prove_first_order_entailment_adaptive,
)
from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    forall,
    function,
    predicate,
    variable,
)
from model_council.engine.first_order_resolution_search import (
    prove_first_order_entailment,
)


def build_chain_case(length: int, noise_count: int) -> tuple[tuple[FirstOrderFormula, ...], FirstOrderFormula]:
    """Build a valid implication chain plus unrelated ground facts."""
    if length < 1 or noise_count < 0:
        raise ValueError("length must be positive and noise_count non-negative")
    premises: list[FirstOrderFormula] = [predicate("Chain0", function("a"))]
    for index in range(length):
        symbol = f"x{index}"
        rule = FirstOrderFormula(
            operator="implies",
            operands=(
                predicate(f"Chain{index}", variable(symbol)),
                predicate(f"Chain{index + 1}", variable(symbol)),
            ),
        )
        premises.append(forall(symbol, rule))
    for index in range(noise_count):
        premises.append(predicate(f"Noise{index}", function(f"n{index}")))
    return tuple(premises), predicate(f"Chain{length}", function("a"))


def build_corpus() -> dict[str, tuple[tuple[FirstOrderFormula, ...], FirstOrderFormula]]:
    cases: dict[str, tuple[tuple[FirstOrderFormula, ...], FirstOrderFormula]] = {}
    for length in (1, 2, 4, 8):
        for noise in (0, 8, 24):
            cases[f"chain_{length}_noise_{noise}"] = build_chain_case(length, noise)
    return cases


CORPUS = build_corpus()
POLICIES = ("fifo", "weighted", "adaptive")
BUDGETS = {
    "max_resolution_steps": 4_000,
    "max_clauses": 2_000,
    "max_term_depth": 8,
    "max_literals_per_clause": 32,
    "max_cnf_clauses": 4_000,
    "max_cnf_literals": 40_000,
    "max_model_domain_size": 1,
    "max_model_interpretations": 500,
    "max_model_assignment_checks": 5_000,
}


def run_sample(
    premises: tuple[FirstOrderFormula, ...],
    conclusion: FirstOrderFormula,
    policy: str,
) -> dict[str, Any]:
    tracemalloc.start()
    started = time.perf_counter()
    if policy == "adaptive":
        adaptive = prove_first_order_entailment_adaptive(
            premises, conclusion, **BUDGETS
        )
        result = adaptive.result
        attempts = [
            {
                "strategy": item.strategy,
                "status": item.status,
                "search_steps": item.search_steps,
            }
            for item in adaptive.attempts
        ]
        switches = adaptive.strategy_switches
    else:
        result = prove_first_order_entailment(
            premises,
            conclusion,
            given_clause_strategy=policy,
            **BUDGETS,
        )
        attempts = [{"strategy": policy, "status": result.status, "search_steps": result.search_steps}]
        switches = 0
    elapsed_ms = (time.perf_counter() - started) * 1_000
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    certificate_valid = (
        result.verification.valid
        if result.verification is not None
        else None
    )
    if result.status != "entailed_verified" or certificate_valid is not True:
        raise RuntimeError(
            f"{policy} failed the expected verified entailment: "
            f"status={result.status}, verification={certificate_valid}, "
            f"assurance={result.assurance}"
        )
    return {
        "elapsed_ms": elapsed_ms,
        "traced_peak_bytes": peak_bytes,
        "status": result.status,
        "search_steps": result.search_steps,
        "certificate_valid": certificate_valid,
        "strategy_switches": switches,
        "attempts": attempts,
    }


def median_absolute_deviation(values: list[float]) -> float:
    center = statistics.median(values)
    return statistics.median(abs(value - center) for value in values)


def summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "median_elapsed_ms": statistics.median(item["elapsed_ms"] for item in samples),
        "median_search_steps": statistics.median(item["search_steps"] for item in samples),
        "median_traced_peak_bytes": statistics.median(item["traced_peak_bytes"] for item in samples),
        "verified_proofs": sum(item["certificate_valid"] is True for item in samples),
        "samples": samples,
    }


def run_benchmark(repeats: int = 7) -> dict[str, Any]:
    if not 1 <= repeats <= 50:
        raise ValueError("repeats must be between 1 and 50")
    per_case: dict[str, Any] = {}
    order_cycle = (
        ("fifo", "weighted", "adaptive"),
        ("adaptive", "fifo", "weighted"),
        ("weighted", "adaptive", "fifo"),
    )
    for case_name, (premises, conclusion) in CORPUS.items():
        samples: dict[str, list[dict[str, Any]]] = {policy: [] for policy in POLICIES}
        for repeat in range(repeats):
            for policy in order_cycle[repeat % len(order_cycle)]:
                samples[policy].append(run_sample(premises, conclusion, policy))
        summaries = {policy: summarize(values) for policy, values in samples.items()}
        baseline_best_ms = min(
            summaries["fifo"]["median_elapsed_ms"],
            summaries["weighted"]["median_elapsed_ms"],
        )
        baseline_best_steps = min(
            summaries["fifo"]["median_search_steps"],
            summaries["weighted"]["median_search_steps"],
        )
        adaptive_ratios = [
            sample["elapsed_ms"] / max(min(
                samples["fifo"][index]["elapsed_ms"],
                samples["weighted"][index]["elapsed_ms"],
            ), 1e-12)
            for index, sample in enumerate(samples["adaptive"])
        ]
        per_case[case_name] = {
            "summaries": summaries,
            "adaptive_over_best_baseline_median_time_ratio": (
                summaries["adaptive"]["median_elapsed_ms"] / max(baseline_best_ms, 1e-12)
            ),
            "adaptive_over_best_baseline_median_step_ratio": (
                summaries["adaptive"]["median_search_steps"] / max(baseline_best_steps, 1)
            ),
            "paired_adaptive_over_best_baseline_time_ratios": adaptive_ratios,
            "paired_time_ratio_mad": median_absolute_deviation(adaptive_ratios),
            "adaptive_switch_count": sum(item["strategy_switches"] > 0 for item in samples["adaptive"]),
        }

    time_ratios = [
        item["adaptive_over_best_baseline_median_time_ratio"]
        for item in per_case.values()
    ]
    step_ratios = [
        item["adaptive_over_best_baseline_median_step_ratio"]
        for item in per_case.values()
    ]
    return {
        "schema_version": 1,
        "benchmark": "first_order_fixed_vs_adaptive_portfolio",
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "revision": os.environ.get("GITHUB_SHA", "unknown"),
        },
        "configuration": {
            "repeats": repeats,
            "budgets": BUDGETS,
            "memory_metric": "tracemalloc peak Python allocations; not process RSS",
            "execution_order": "rotating deterministic paired order",
        },
        "corpus": {
            "case_count": len(CORPUS),
            "families": ["universally quantified implication chains", "irrelevant ground-premise noise"],
            "notice": "Public generated evaluation corpus; not blind, held-out, or independently curated.",
        },
        "summary": {
            "median_case_adaptive_over_best_baseline_time_ratio": statistics.median(time_ratios),
            "median_case_adaptive_over_best_baseline_step_ratio": statistics.median(step_ratios),
            "adaptive_faster_than_best_baseline_case_count": sum(value < 1 for value in time_ratios),
            "adaptive_slower_than_best_baseline_case_count": sum(value > 1 for value in time_ratios),
            "adaptive_step_efficient_case_count": sum(value < 1 for value in step_ratios),
            "all_runs_verified": all(
                sample["certificate_valid"] is True
                for item in per_case.values()
                for policy in POLICIES
                for sample in item["summaries"][policy]["samples"]
            ),
            "interpretation": (
                "Descriptive paired measurements only. The best baseline is selected "
                "per case after measurement, so it is an oracle comparator, not a "
                "deployable policy. No statistical significance or general superiority "
                "is implied. Adaptive has half the per-lane resolution budget by design."
            ),
        },
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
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
