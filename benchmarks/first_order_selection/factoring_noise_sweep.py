"""Measure FIFO/weighted crossover as irrelevant clauses surround a factoring problem.

This is a research benchmark only; it never changes production strategy defaults.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from model_council.engine.first_order_logic import function, variable

from .adaptive import choose_adaptive_strategy
from .run import lit, run_sample


def _noise_clauses(kind: str, count: int) -> tuple:
    if kind == "unit":
        return tuple(
            (lit(f"UnitNoise{index}", function(f"u{index}")),)
            for index in range(count)
        )
    if kind == "binary":
        return tuple(
            (
                lit(f"BinaryNoiseP{index}", variable(f"noise_x{index}")),
                lit(f"BinaryNoiseQ{index}", variable(f"noise_x{index}")),
            )
            for index in range(count)
        )
    raise ValueError(f"unsupported noise kind: {kind}")


def build_factoring_noise_case(kind: str, count: int) -> tuple:
    if count < 0:
        raise ValueError("noise count must be non-negative")
    x = variable("x")
    a = function("a")
    factoring = (
        (lit("P", x), lit("P", a)),
        (lit("P", a, negated=True),),
    )
    return (*factoring, *_noise_clauses(kind, count))


def build_sweep_cases() -> dict[str, tuple]:
    return {
        f"factoring_{kind}_noise_{count}": build_factoring_noise_case(kind, count)
        for kind in ("unit", "binary")
        for count in (0, 2, 4, 8, 16)
    }


SWEEP_CASES = build_sweep_cases()


def run_sweep(repeats: int = 7) -> dict[str, Any]:
    if repeats < 1 or repeats > 50:
        raise ValueError("repeats must be between 1 and 50")
    per_case: dict[str, Any] = {}
    orders = (
        ("fifo", "weighted", "adaptive"),
        ("adaptive", "weighted", "fifo"),
        ("weighted", "fifo", "adaptive"),
    )
    for name, clauses in SWEEP_CASES.items():
        started = time.perf_counter()
        selected, reason = choose_adaptive_strategy(clauses)
        overhead_ms = (time.perf_counter() - started) * 1_000
        samples: dict[str, list[dict[str, Any]]] = {
            "fifo": [], "weighted": [], "adaptive": []
        }
        for repeat in range(repeats):
            for label in orders[repeat % len(orders)]:
                strategy = selected if label == "adaptive" else label
                sample = run_sample(clauses, strategy, "refutation_found")
                if label == "adaptive":
                    sample["elapsed_ms"] += overhead_ms
                    sample["selection_overhead_ms"] = overhead_ms
                samples[label].append(sample)
        medians = {
            label: statistics.median(item["elapsed_ms"] for item in values)
            for label, values in samples.items()
        }
        best = min(medians["fifo"], medians["weighted"])
        per_case[name] = {
            "selected_strategy": selected,
            "selection_reason": reason,
            "selection_overhead_ms": overhead_ms,
            "median_elapsed_ms": medians,
            "adaptive_regret_ratio_vs_best_baseline": medians["adaptive"] / max(best, 1e-12),
            "fifo_median_steps": statistics.median(
                item["generated_steps"] for item in samples["fifo"]
            ),
            "weighted_median_steps": statistics.median(
                item["generated_steps"] for item in samples["weighted"]
            ),
            "adaptive_verified_certificates": sum(
                item["certificate_valid"] is True for item in samples["adaptive"]
            ),
            "samples": samples,
        }
    regrets = [item["adaptive_regret_ratio_vs_best_baseline"] for item in per_case.values()]
    return {
        "schema_version": 1,
        "benchmark": "first_order_factoring_noise_crossover",
        "research_only": True,
        "production_default_changed": False,
        "configuration": {"repeats": repeats, "policy_overhead_included": True},
        "noise_counts": [0, 2, 4, 8, 16],
        "noise_kinds": ["unit", "binary"],
        "notice": (
            "Synthetic public stress sweep, not a blind holdout. Timing results "
            "are descriptive and do not justify changing production defaults."
        ),
        "summary": {
            "case_count": len(per_case),
            "median_adaptive_regret_ratio": statistics.median(regrets),
            "max_adaptive_regret_ratio": max(regrets),
        },
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_sweep(args.repeats)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
