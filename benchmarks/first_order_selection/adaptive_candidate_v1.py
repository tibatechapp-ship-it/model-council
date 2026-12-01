"""Research-only candidate v1; kept separate from production selection defaults."""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

from model_council.engine.first_order_factoring import has_first_order_factoring_opportunity
from model_council.engine.first_order_logic import function, variable

from .adaptive import choose_adaptive_strategy as choose_v0
from .run import build_chain_case, lit, run_sample


def choose_adaptive_strategy_v1(clauses: tuple) -> tuple[str, str]:
    """Choose a strategy using bounded structural noise signals only."""
    factoring_clause_count = sum(
        has_first_order_factoring_opportunity(clause) for clause in clauses
    )
    if factoring_clause_count:
        binary_clause_count = sum(len(clause) > 1 for clause in clauses)
        if binary_clause_count >= 3 or len(clauses) >= 10:
            return "weighted", "factoring_with_structural_noise"
        return "fifo", "preserve_small_factoring_problem"
    if any(literal.predicate == "=" for clause in clauses for literal in clause):
        return "weighted", "equality_inference_present"
    if any(len(clause) > 1 for clause in clauses):
        return "weighted", "multi_literal_clause_present"
    return "fifo", "unit_clause_only_baseline"


def _unit_noise(count: int) -> tuple:
    return tuple(
        (lit(f"CandidateUnitNoise{index}", function(f"cu{index}")),)
        for index in range(count)
    )


def _binary_noise(count: int) -> tuple:
    return tuple(
        (
            lit(f"CandidateBinaryP{index}", variable(f"cbx{index}")),
            lit(f"CandidateBinaryQ{index}", variable(f"cbx{index}")),
        )
        for index in range(count)
    )


def build_candidate_validation_corpus() -> dict[str, tuple[tuple, str]]:
    x, a, b = variable("x"), function("a"), function("b")
    factoring_core = (
        (lit("P", x), lit("P", a)),
        (lit("P", a, negated=True),),
    )
    cases: dict[str, tuple[tuple, str]] = {}
    for count in (1, 3, 6, 12, 24):
        cases[f"factoring_binary_noise_{count}"] = (
            (*factoring_core, *_binary_noise(count)),
            "refutation_found",
        )
    for count in (6, 12, 24):
        cases[f"factoring_unit_noise_{count}"] = (
            (*factoring_core, *_unit_noise(count)),
            "refutation_found",
        )
    cases["factoring_mixed_noise_2_binary_6_unit"] = (
        (*factoring_core, *_binary_noise(2), *_unit_noise(6)),
        "refutation_found",
    )
    cases["factoring_mixed_noise_4_binary_12_unit"] = (
        (*factoring_core, *_binary_noise(4), *_unit_noise(12)),
        "refutation_found",
    )
    cases["equality_with_unit_noise"] = (
        (
            (lit("=", a, b),),
            (lit("EqP", a),),
            (lit("EqP", b, negated=True),),
            *_unit_noise(12),
        ),
        "refutation_found",
    )
    cases["linear_chain_with_binary_noise"] = (
        (*build_chain_case(4), *_binary_noise(6)),
        "refutation_found",
    )
    return cases


CANDIDATE_VALIDATION_CORPUS = build_candidate_validation_corpus()


def run_candidate_validation(repeats: int = 7) -> dict[str, Any]:
    if repeats < 1 or repeats > 50:
        raise ValueError("repeats must be between 1 and 50")
    per_case: dict[str, Any] = {}
    orders = (
        ("fifo", "weighted", "v0", "v1"),
        ("v1", "weighted", "fifo", "v0"),
        ("weighted", "v0", "v1", "fifo"),
        ("v0", "fifo", "weighted", "v1"),
    )
    for name, (clauses, expected_status) in CANDIDATE_VALIDATION_CORPUS.items():
        selected = {
            "v0": choose_v0(clauses),
            "v1": choose_adaptive_strategy_v1(clauses),
        }
        overhead: dict[str, float] = {}
        for label, chooser in (("v0", choose_v0), ("v1", choose_adaptive_strategy_v1)):
            started = time.perf_counter()
            chooser(clauses)
            overhead[label] = (time.perf_counter() - started) * 1_000
        samples: dict[str, list[dict[str, Any]]] = {
            label: [] for label in ("fifo", "weighted", "v0", "v1")
        }
        for repeat in range(repeats):
            for label in orders[repeat % len(orders)]:
                strategy = selected[label][0] if label in {"v0", "v1"} else label
                sample = run_sample(clauses, strategy, expected_status)
                if label in overhead:
                    sample["elapsed_ms"] += overhead[label]
                    sample["selection_overhead_ms"] = overhead[label]
                samples[label].append(sample)
        medians = {
            label: statistics.median(item["elapsed_ms"] for item in values)
            for label, values in samples.items()
        }
        best = min(medians["fifo"], medians["weighted"])
        per_case[name] = {
            "selection": {
                label: {"strategy": selected[label][0], "reason": selected[label][1]}
                for label in ("v0", "v1")
            },
            "selection_overhead_ms": overhead,
            "median_elapsed_ms": medians,
            "v0_regret_ratio_vs_best_baseline": medians["v0"] / max(best, 1e-12),
            "v1_regret_ratio_vs_best_baseline": medians["v1"] / max(best, 1e-12),
            "v1_over_v0_time_ratio": medians["v1"] / max(medians["v0"], 1e-12),
            "v1_verified_certificates": sum(
                item["certificate_valid"] is True for item in samples["v1"]
            ),
            "samples": samples,
        }
    v0_regrets = [item["v0_regret_ratio_vs_best_baseline"] for item in per_case.values()]
    v1_regrets = [item["v1_regret_ratio_vs_best_baseline"] for item in per_case.values()]
    return {
        "schema_version": 1,
        "benchmark": "adaptive_selection_candidate_v1_validation",
        "policy_id": "structural-adaptive-v1",
        "research_only": True,
        "production_default_changed": False,
        "validation_set_kind": "new_public_generated_not_blind",
        "notice": (
            "Candidate v1 was derived from the earlier public factoring/noise sweep. "
            "This newly generated public corpus is a generalization check, not a blind "
            "or independently curated holdout."
        ),
        "configuration": {"repeats": repeats, "policy_overhead_included": True},
        "summary": {
            "case_count": len(per_case),
            "v0_median_regret_ratio": statistics.median(v0_regrets),
            "v1_median_regret_ratio": statistics.median(v1_regrets),
            "v0_geometric_mean_regret_ratio": statistics.geometric_mean(v0_regrets),
            "v1_geometric_mean_regret_ratio": statistics.geometric_mean(v1_regrets),
            "v1_lower_regret_case_count": sum(
                item["v1_regret_ratio_vs_best_baseline"]
                < item["v0_regret_ratio_vs_best_baseline"]
                for item in per_case.values()
            ),
            "v1_higher_regret_case_count": sum(
                item["v1_regret_ratio_vs_best_baseline"]
                > item["v0_regret_ratio_vs_best_baseline"]
                for item in per_case.values()
            ),
        },
        "per_case": per_case,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_candidate_validation(args.repeats)
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
