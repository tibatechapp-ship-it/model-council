"""Reconstruct the bounded v2.3.1 reference candidate set for B/C/D.

This is a finite, pinned-oracle reconstruction, not an unbounded proof and not
a Popper execution. It reports each filter decision and exact retained rules.
"""
from __future__ import annotations

import argparse
import json
from itertools import combinations, permutations, product
from pathlib import Path
from typing import Any

from benchmarks.popper_adapter.domain2_candidate_audit import (
    CASES,
    VARIABLES,
    _as_rule,
    candidate_universe,
)

EXPECTED_COUNTS = {"B": 1, "C": 0, "D": 5}


def _canonical(body, head):
    variants = []
    for permutation in permutations(VARIABLES):
        rename = dict(zip(VARIABLES, permutation, strict=True))
        variants.append((
            tuple(sorted((rename[a], rename[b]) for a, b in body)),
            (rename[head[0]], rename[head[1]]),
        ))
    return min(variants)


def _structures(n):
    cells = tuple(product(range(n), repeat=2))
    for mask in range(1 << len(cells)):
        yield frozenset(cell for bit, cell in enumerate(cells) if mask & (1 << bit))


def _violation(rule, n, edges):
    body, head = rule
    names = sorted({v for atom in body for v in atom} | set(head))
    for values in product(range(n), repeat=len(names)):
        binding = dict(zip(names, values, strict=True))
        if all((binding[a], binding[b]) in edges for a, b in body):
            if (binding[head[0]], binding[head[1]]) not in edges:
                return binding
    return None


def _models(premises, sizes):
    return tuple(
        (n, edges)
        for n in sizes
        for edges in _structures(n)
        if all(_violation(rule, n, edges) is None for rule in premises)
    )


def _check(rule, models):
    for n, edges in models:
        binding = _violation(rule, n, edges)
        if binding is not None:
            return {"valid": False, "counterexample": {
                "domain_size": n, "relation": sorted([list(e) for e in edges]),
                "assignment": binding,
            }}
    return {"valid": True, "counterexample": None}


def _audit_find_violation(rule, n, edges):
    body, head = rule
    edge_set = set(edges)
    names = sorted({v for atom in body for v in atom} | set(head))

    def join(index, binding):
        if index == len(body):
            free = [name for name in names if name not in binding]
            for values in product(range(n), repeat=len(free)):
                full = dict(binding)
                full.update(zip(free, values, strict=True))
                if (full[head[0]], full[head[1]]) not in edge_set:
                    return full
            return None
        left, right = body[index]
        for u, v in edges:
            if left == right and u != v:
                continue
            if left in binding and binding[left] != u:
                continue
            if right in binding and binding[right] != v:
                continue
            updated = dict(binding)
            updated[left], updated[right] = u, v
            found = join(index + 1, updated)
            if found is not None:
                return found
        return None

    return join(0, {})


def _size4_models(premises):
    n = 4
    cells = tuple(product(range(n), repeat=2))
    result = []
    for mask in range(1 << len(cells)):
        edges = tuple(cell for bit, cell in enumerate(cells) if mask & (1 << bit))
        if all(_audit_find_violation(rule, n, edges) is None for rule in premises):
            result.append((n, edges))
    return tuple(result)


def _size4_check(rule, models):
    for n, edges in models:
        assignment = _audit_find_violation(rule, n, edges)
        if assignment is not None:
            return {"valid": False, "counterexample": {
                "domain_size": n, "relation": [list(e) for e in edges],
                "assignment": assignment,
            }}
    return {"valid": True, "counterexample": None}


def audit_case(case_id: str) -> dict[str, Any]:
    premises = tuple(
        (tuple(tuple(atom) for atom in item["body"]), tuple(item["head"]))
        for item in CASES[case_id]
    )
    candidates = candidate_universe()
    primary_models = _models(premises, (1, 2, 3))
    independent_models = _size4_models(premises)
    premise_set = {_canonical(body, head) for body, head in premises}
    rows = []

    for index, candidate in enumerate(candidates, start=1):
        body, head = candidate
        primary = _check(candidate, primary_models)
        row = {
            "candidate_id": f"{case_id}-{index:03d}",
            "rule": _as_rule(candidate),
            "primary_sizes_1_to_3": primary,
            "strict_minimality": None,
            "premise_rule_excluded": candidate in premise_set,
            "head_in_body_excluded": head in body,
            "independent_size_4": None,
            "reference_retained": False,
            "rejection_reasons": [],
        }
        if not primary["valid"]:
            row["rejection_reasons"].append("not_entailed_on_domain_sizes_1_to_3")
        else:
            if candidate in premise_set:
                row["rejection_reasons"].append("premise_rule")
            if head in body:
                row["rejection_reasons"].append("head_occurs_in_body")

            proper_subsets = []
            for size in range(len(body)):
                for sub_body in combinations(body, size):
                    subset_result = _check((tuple(sub_body), head), primary_models)
                    proper_subsets.append({
                        "body": [list(atom) for atom in sub_body],
                        "entailed": subset_result["valid"],
                        "counterexample": subset_result["counterexample"],
                    })
            minimal = all(not item["entailed"] for item in proper_subsets)
            row["strict_minimality"] = {
                "is_strictly_minimal": minimal,
                "proper_subsets": proper_subsets,
            }
            if not minimal:
                row["rejection_reasons"].append("not_strictly_minimal")

            if not row["rejection_reasons"]:
                size4 = _size4_check(candidate, independent_models)
                row["independent_size_4"] = size4
                if not size4["valid"]:
                    row["rejection_reasons"].append("fails_independent_domain_size_4_audit")

        row["reference_retained"] = not row["rejection_reasons"]
        rows.append(row)

    retained = [row for row in rows if row["reference_retained"]]
    retained_ids = [row["candidate_id"] for row in retained]
    expected = EXPECTED_COUNTS[case_id]
    return {
        "case": case_id,
        "candidate_count": len(rows),
        "primary_domain_sizes": [1, 2, 3],
        "independent_audit_domain_size": 4,
        "primary_oracle": "assignment_enumeration_reconstruction_of_pinned_v1",
        "size4_oracle": "independent_edge_driven_join_reconstruction",
        "reference_candidate_count": len(retained),
        "expected_v231_reference_count": expected,
        "count_matches_v231": len(retained) == expected,
        "retained_candidate_ids": retained_ids,
        "retained_rules": [row["rule"] for row in retained],
        "popper_invoked": False,
        "unbounded_proof": False,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(CASES), action="append")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    selected = args.case or list(CASES)
    cases = [audit_case(case_id) for case_id in selected]
    report = {
        "schema_version": "1.0.0",
        "experiment": "bounded_v231_reference_set_reconstruction",
        "scope": (
            "Finite bounded reconstruction only: primary domains 1-3 and "
            "independent domain-4 audit; not an unbounded proof and not Popper."
        ),
        "all_counts_match_v231": all(item["count_matches_v231"] for item in cases),
        "cases": cases,
    }
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if report["all_counts_match_v231"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
