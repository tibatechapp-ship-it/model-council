"""Finite semantic audit of the world-indexed ILP reformulation.

This module validates the *meaning* of the proposed finite-world encoding
against the independent source checker. It does not invoke Popper, parse a
Popper bias file, or establish that Popper's search enumerates this grammar.
"""
from __future__ import annotations

from itertools import product
from typing import Any

from benchmarks.popper_adapter.domain2_candidate_audit import (
    CASES,
    _as_rule,
    candidate_universe,
)
from benchmarks.popper_adapter.semantic_checker import (
    _edge,
    _parse_rule,
    _rule_counterexample,
    check_entailment,
)

VARIABLES = {"x": "X", "y": "Y", "z": "Z"}
DEFAULT_DOMAIN_SIZES = (1, 2, 3)


def _premise_worlds(case_id: str, domain_sizes: tuple[int, ...]) -> list[dict[str, Any]]:
    """Enumerate every finite interpretation satisfying the selected premise."""
    if case_id not in CASES:
        raise ValueError(f"Unknown case: {case_id}")
    premises = [_parse_rule(rule) for rule in CASES[case_id]]
    worlds = []
    for domain_size in domain_sizes:
        if type(domain_size) is not int or not 1 <= domain_size <= 4:
            raise ValueError("Domain sizes must be integers in 1..4.")
        bit_count = domain_size * domain_size
        for mask in range(1 << bit_count):
            if any(
                _rule_counterexample(body, head, mask, domain_size) is not None
                for body, head in premises
            ):
                continue
            edges = frozenset(
                (left, right)
                for left in range(domain_size)
                for right in range(domain_size)
                if _edge(mask, domain_size, left, right)
            )
            width = max(1, (bit_count + 3) // 4)
            worlds.append(
                {
                    "world_id": f"d{domain_size}-r{mask:0{width}x}",
                    "domain_size": domain_size,
                    "mask": mask,
                    "nodes": tuple(f"d{domain_size}_n{index}" for index in range(domain_size)),
                    "edges": edges,
                }
            )
    return worlds


def map_source_candidate(candidate: tuple[Any, Any]) -> dict[str, Any]:
    """Map one source rule to the typed world-indexed clause syntax."""
    body, head = candidate
    diagonal_head = head[0] == head[1]
    mapped_head = (
        ("target_diag", ("W", VARIABLES[head[0]]))
        if diagonal_head
        else ("target", ("W", VARIABLES[head[0]], VARIABLES[head[1]]))
    )
    mapped_body = []
    for left, right in body:
        if left == right:
            mapped_body.append(("edge_diag", ("W", VARIABLES[left])))
        else:
            mapped_body.append(("edge", ("W", VARIABLES[left], VARIABLES[right])))
    mapped_body = tuple(sorted(mapped_body))
    return {
        "head_pattern": "diagonal" if diagonal_head else "distinct",
        "head": mapped_head,
        "body": mapped_body,
        "requires_non_datalog": True,
        "world_variable": "W",
        "identity_excluded_by_source_grammar": head not in body,
    }


def _head_assignments(head: tuple[str, str], domain_size: int):
    if head[0] == head[1]:
        for value in range(domain_size):
            yield (value,)
    else:
        yield from product(range(domain_size), repeat=2)


def _body_matches(
    candidate: tuple[Any, Any],
    head_values: tuple[int, ...],
    edges: frozenset[tuple[int, int]],
    domain_size: int,
) -> bool:
    """Evaluate a clause for a fixed ground head, existentially binding body-only vars."""
    body, head = candidate
    assignment = {head[0]: head_values[0], head[1]: head_values[-1]}
    body_variables = {variable for atom in body for variable in atom}
    head_variables = set(head)
    existential_variables = sorted(body_variables - head_variables)

    for values in product(range(domain_size), repeat=len(existential_variables)):
        candidate_assignment = dict(assignment)
        candidate_assignment.update(zip(existential_variables, values, strict=True))
        if all(
            (candidate_assignment[left], candidate_assignment[right]) in edges
            for left, right in body
        ):
            return True
    return False


def build_world_indexed_task(
    case_id: str,
    head_pattern: str,
    *,
    domain_sizes: tuple[int, ...] = DEFAULT_DOMAIN_SIZES,
) -> dict[str, Any]:
    """Build the finite-world BK and one-sided example labels for one head pattern.

    Positive examples occur only in the complete-relation anchor world. Every
    absent target pair in every premise world is negative. Present pairs in
    non-anchor worlds are deliberately unlabelled because the source task is
    implication, not equality of the body and target relations.
    """
    if head_pattern not in {"distinct", "diagonal"}:
        raise ValueError("head_pattern must be 'distinct' or 'diagonal'.")
    if not domain_sizes or len(set(domain_sizes)) != len(domain_sizes):
        raise ValueError("domain_sizes must be non-empty and unique.")
    worlds = _premise_worlds(case_id, domain_sizes)
    anchor_size = max(domain_sizes)
    anchor_mask = (1 << (anchor_size * anchor_size)) - 1
    anchor_id = f"d{anchor_size}-r{anchor_mask:0{max(1, ((anchor_size * anchor_size) + 3) // 4)}x}"
    by_id = {world["world_id"]: world for world in worlds}
    if anchor_id not in by_id:
        raise RuntimeError("The complete-relation anchor is not a premise model.")

    positive_examples = []
    anchor = by_id[anchor_id]
    if head_pattern == "distinct":
        positive_examples = [
            (anchor_id, left, right)
            for left in range(anchor_size)
            for right in range(anchor_size)
        ]
    else:
        positive_examples = [
            (anchor_id, value, value)
            for value in range(anchor_size)
        ]

    negative_examples = []
    for world in worlds:
        size = world["domain_size"]
        if head_pattern == "distinct":
            pairs = product(range(size), repeat=2)
        else:
            pairs = ((value, value) for value in range(size))
        for left, right in pairs:
            if (left, right) not in world["edges"]:
                negative_examples.append((world["world_id"], left, right))

    background_edges = [
        (world["world_id"], left, right)
        for world in worlds
        for left, right in sorted(world["edges"])
    ]
    background_edge_facts = [
        (world["world_id"], world["nodes"][left], world["nodes"][right])
        for world in worlds
        for left, right in sorted(world["edges"])
    ]
    background_edge_diagonal_facts = [
        (world["world_id"], world["nodes"][value])
        for world in worlds
        for value in range(world["domain_size"])
        if (value, value) in world["edges"]
    ]
    positive_example_facts = [
        (anchor_id, anchor["nodes"][left], anchor["nodes"][right])
        for _, left, right in positive_examples
    ]
    negative_example_facts = [
        (world_id, world_by_id[world_id]["nodes"][left], world_by_id[world_id]["nodes"][right])
        for world_id, left, right in negative_examples
    ]
    return {
        "schema_version": "1.0.0",
        "case": case_id,
        "head_pattern": head_pattern,
        "domain_sizes": list(domain_sizes),
        "world_count": len(worlds),
        "worlds": worlds,
        "anchor_world": anchor_id,
        "positive_examples": positive_examples,
        "negative_examples": negative_examples,
        "background_edges": background_edges,
        "background_edge_facts": background_edge_facts,
        "background_edge_diagonal_facts": background_edge_diagonal_facts,
        "positive_example_facts": positive_example_facts,
        "negative_example_facts": negative_example_facts,
        "node_constants_are_domain_qualified": True,
        "same_world_variable_required": True,
        "requires_non_datalog": True,
        "popper_invoked": False,
    }


def evaluate_candidate_on_task(
    candidate: tuple[Any, Any],
    task: dict[str, Any],
) -> dict[str, Any]:
    """Check positive-anchor coverage and negative-example exclusion."""
    body, head = candidate
    world_by_id = {world["world_id"]: world for world in task["worlds"]}

    positive_uncovered = []
    for world_id, left, right in task["positive_examples"]:
        world = world_by_id[world_id]
        values = (left,) if head[0] == head[1] else (left, right)
        if not _body_matches(candidate, values, world["edges"], world["domain_size"]):
            positive_uncovered.append((world_id, left, right))

    negative_covered = []
    for world_id, left, right in task["negative_examples"]:
        world = world_by_id[world_id]
        values = (left,) if head[0] == head[1] else (left, right)
        if _body_matches(candidate, values, world["edges"], world["domain_size"]):
            negative_covered.append((world_id, left, right))
            break

    return {
        "accepted": not positive_uncovered and not negative_covered,
        "positive_examples_covered": len(task["positive_examples"]) - len(positive_uncovered),
        "positive_examples_total": len(task["positive_examples"]),
        "negative_counterexample": negative_covered[0] if negative_covered else None,
    }


def audit_case(
    case_id: str,
    *,
    domain_sizes: tuple[int, ...] = DEFAULT_DOMAIN_SIZES,
) -> dict[str, Any]:
    """Compare all 56 mapped candidates with the source checker for B/C/D."""
    candidates = candidate_universe()
    if len(candidates) != 56:
        raise RuntimeError(f"Expected 56 source candidates, got {len(candidates)}")

    tasks = {
        pattern: build_world_indexed_task(case_id, pattern, domain_sizes=domain_sizes)
        for pattern in ("distinct", "diagonal")
    }
    rows = []
    mapping_keys = set()
    for index, candidate in enumerate(candidates, start=1):
        mapped = map_source_candidate(candidate)
        key = (mapped["head_pattern"], mapped["head"], mapped["body"])
        mapping_keys.add(key)
        task = tasks[mapped["head_pattern"]]
        task_result = evaluate_candidate_on_task(candidate, task)
        source_result = check_entailment(
            CASES[case_id],
            _as_rule(candidate),
            domain_sizes=domain_sizes,
        )
        source_valid = source_result["status"] == "valid_bounded"
        rows.append(
            {
                "candidate_id": f"{case_id}-{index:03d}",
                "head_pattern": mapped["head_pattern"],
                "source_status": source_result["status"],
                "world_task_accepted": task_result["accepted"],
                "positive_anchor_covered": (
                    task_result["positive_examples_covered"]
                    == task_result["positive_examples_total"]
                ),
                "agrees": source_valid == task_result["accepted"],
                "counterexample": task_result["negative_counterexample"],
            }
        )

    agrees = all(row["agrees"] for row in rows)
    return {
        "schema_version": "1.0.0",
        "experiment": "world_indexed_finite_semantics_audit",
        "case": case_id,
        "domain_sizes": list(domain_sizes),
        "candidate_count": len(candidates),
        "mapped_candidate_count": len(mapping_keys),
        "mapping_is_injective": len(mapping_keys) == len(candidates),
        "distinct_head_task": {
            "world_count": tasks["distinct"]["world_count"],
            "positive_example_count": len(tasks["distinct"]["positive_examples"]),
            "negative_example_count": len(tasks["distinct"]["negative_examples"]),
        },
        "diagonal_head_task": {
            "world_count": tasks["diagonal"]["world_count"],
            "positive_example_count": len(tasks["diagonal"]["positive_examples"]),
            "negative_example_count": len(tasks["diagonal"]["negative_examples"]),
        },
        "all_positive_anchors_covered": all(
            row["positive_anchor_covered"] for row in rows
        ),
        "all_56_candidate_verdicts_agree": agrees,
        "popper_invoked": False,
        "popper_parser_verified": False,
        "popper_hypothesis_enumeration_verified": False,
        "rows": rows,
    }


def audit_all_cases(
    *,
    domain_sizes: tuple[int, ...] = DEFAULT_DOMAIN_SIZES,
) -> dict[str, Any]:
    """Run the finite semantic audit for all B/C/D premise theories."""
    reports = [audit_case(case_id, domain_sizes=domain_sizes) for case_id in ("B", "C", "D")]
    return {
        "schema_version": "1.0.0",
        "experiment": "world_indexed_finite_semantics_audit",
        "scope": "finite semantics only; not a Popper runtime or equivalence claim",
        "all_cases_agree": all(report["all_56_candidate_verdicts_agree"] for report in reports),
        "cases": reports,
    }
