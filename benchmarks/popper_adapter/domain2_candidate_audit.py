"""Domain-size-2 exhaustive candidate audit for the frozen E/2 grammar.

This is source-side finite model checking only. It does not invoke Popper,
does not create Popper examples, and does not feed checker verdicts back into
a learner. For each of the 56 alpha-canonical candidates, the checker either
finds a concrete countermodel or exhausts all 16 binary-relation worlds.
"""
from __future__ import annotations

import argparse
import json
from itertools import combinations, permutations, product
from pathlib import Path
from typing import Any

from benchmarks.popper_adapter.semantic_checker import check_entailment

VARIABLES = ("x", "y", "z")
ATOMS = tuple(product(VARIABLES, repeat=2))
DOMAIN_SIZE = 2
WORLD_COUNT = 1 << (DOMAIN_SIZE * DOMAIN_SIZE)

CASES: dict[str, list[dict[str, Any]]] = {
    "B": [{"body": [["x", "y"], ["y", "z"]], "head": ["x", "z"]}],
    "C": [{"body": [["x", "y"]], "head": ["y", "x"]}],
    "D": [{"body": [["x", "y"], ["y", "z"]], "head": ["z", "x"]}],
}


def _canonical(body: tuple[tuple[str, str], ...], head: tuple[str, str]):
    variants = []
    for permutation in permutations(VARIABLES):
        rename = dict(zip(VARIABLES, permutation, strict=True))
        variants.append((
            tuple(sorted((rename[left], rename[right]) for left, right in body)),
            (rename[head[0]], rename[head[1]]),
        ))
    return min(variants)


def candidate_universe() -> tuple[tuple[tuple[tuple[str, str], ...], tuple[str, str]], ...]:
    """Rebuild the frozen 1–2 body atom grammar and alpha quotient."""
    candidates = set()
    for body_size in (1, 2):
        for body in combinations(ATOMS, body_size):
            for head in ATOMS:
                if head in body:
                    continue
                candidates.add(_canonical(tuple(sorted(body)), head))
    return tuple(sorted(candidates, key=lambda item: (len(item[0]), item)))


def _as_rule(candidate):
    body, head = candidate
    return {
        "body": [[left, right] for left, right in body],
        "head": [head[0], head[1]],
    }


def audit_case(case_id: str) -> dict[str, Any]:
    if case_id not in CASES:
        raise ValueError(f"Unknown case: {case_id}")
    candidates = candidate_universe()
    if len(candidates) != 56:
        raise RuntimeError(
            f"Frozen candidate grammar drifted: expected 56, got {len(candidates)}"
        )

    rows = []
    for index, candidate in enumerate(candidates, start=1):
        result = check_entailment(
            CASES[case_id],
            _as_rule(candidate),
            domain_sizes=(DOMAIN_SIZE,),
        )
        status = result["status"]
        if status not in {"valid_bounded", "invalid_bounded"}:
            raise RuntimeError(
                f"Candidate {index} returned non-verdict status: {status}"
            )
        rows.append({
            "candidate_id": f"{case_id}-{index:03d}",
            "body": [list(atom) for atom in candidate[0]],
            "head": list(candidate[1]),
            "verdict": status,
            "interpretations_examined": result["interpretations_examined"],
            "counterexample": (
                {
                    "relation": result["relation"],
                    "assignment": result["counterexample_assignment"],
                }
                if status == "invalid_bounded"
                else None
            ),
            "exhausted_all_16_worlds": status == "valid_bounded",
        })

    valid_count = sum(row["verdict"] == "valid_bounded" for row in rows)
    invalid_count = len(rows) - valid_count
    return {
        "schema_version": "1.0.0",
        "experiment": "domain_size_2_candidate_audit",
        "track": "B_source_side_audit_only",
        "case": case_id,
        "domain_size": DOMAIN_SIZE,
        "worlds_in_domain": WORLD_COUNT,
        "candidate_count": len(rows),
        "valid_bounded_count": valid_count,
        "invalid_bounded_count": invalid_count,
        "all_candidates_checked": len(rows) == 56,
        "all_valid_candidates_exhausted_all_worlds": all(
            row["exhausted_all_16_worlds"]
            for row in rows if row["verdict"] == "valid_bounded"
        ),
        "interpretation_note": (
            "Invalid candidates stop at the first concrete countermodel; "
            "valid candidates require exhaustion of all 16 worlds."
        ),
        "popper_invoked": False,
        "checker_verdicts_supplied_to_popper": False,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(CASES), action="append")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    selected = args.case or list(CASES)
    report = {
        "schema_version": "1.0.0",
        "scope": "finite domain size 2 only; not an unbounded proof",
        "cases": [audit_case(case_id) for case_id in selected],
    }
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
