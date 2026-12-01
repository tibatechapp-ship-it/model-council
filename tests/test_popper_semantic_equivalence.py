"""Bidirectional finite-scope equivalence audit against the v2.3.1 oracle.

The primary oracle reproduces the pinned v1 assignment-enumeration algorithm
(council_cegis_demo.py, SHA-256 452586f1...). The size-4 audit oracle reproduces
the separately pinned edge-join verifier (independent_check.py, SHA-256
a3d0e8d0...). This is same-author differential evidence, not an external proof.
"""
from __future__ import annotations

from itertools import combinations, permutations, product

import pytest

from benchmarks.popper_adapter.semantic_checker import (
    _rule_counterexample,
    check_entailment,
)

VARS = ("x", "y", "z")
ATOMS = tuple(product(VARS, repeat=2))
PROBLEMS = {
    "B": [((("x", "y"), ("y", "z")), ("x", "z"))],
    "C": [((("x", "y"),), ("y", "x"))],
    "D": [((("x", "y"), ("y", "z")), ("z", "x"))],
}
PINNED_V1_SHA256 = "452586f152e8346a02f2286e2cc673080d3222be393fc89d272faa0d6f566fea"
PINNED_AUDIT_SHA256 = "a3d0e8d066edcae0ba42e902179e168e64a933216f000b4d65e81baa0692fa45"


def canonical(rule):
    body, head = rule
    variants = []
    for perm in permutations(VARS):
        rename = dict(zip(VARS, perm, strict=True))
        variants.append((
            tuple(sorted((rename[a], rename[b]) for a, b in body)),
            (rename[head[0]], rename[head[1]]),
        ))
    return min(variants)


def candidate_universe():
    seen = set()
    for body_size in (1, 2):
        for body in combinations(ATOMS, body_size):
            for head in ATOMS:
                if head in body:
                    continue
                seen.add(canonical((tuple(sorted(body)), head)))
    return tuple(sorted(seen, key=lambda item: (len(item[0]), item)))


def _v1_violation(rule, n, edges):
    """Assignment-enumeration oracle matching the pinned v1 implementation."""
    body, head = rule
    names = sorted({v for atom in body for v in atom} | set(head))
    for values in product(range(n), repeat=len(names)):
        binding = dict(zip(names, values, strict=True))
        if all((binding[a], binding[b]) in edges for a, b in body):
            if (binding[head[0]], binding[head[1]]) not in edges:
                return binding
    return None


def _structures(n):
    cells = tuple(product(range(n), repeat=2))
    for mask in range(1 << len(cells)):
        yield frozenset(cell for bit, cell in enumerate(cells) if mask & (1 << bit))


def _v1_models(premises, sizes):
    return tuple(
        (n, edges)
        for n in sizes
        for edges in _structures(n)
        if all(_v1_violation(rule, n, edges) is None for rule in premises)
    )


def _v1_check(rule, models):
    for n, edges in models:
        binding = _v1_violation(rule, n, edges)
        if binding is not None:
            return n, edges, binding
    return None


def _audit_find_violation(rule, n, edges):
    """Edge-driven JOIN oracle matching the pinned independent verifier."""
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


def _audit_models(premises, n):
    cells = tuple(product(range(n), repeat=2))
    models = []
    for mask in range(1 << len(cells)):
        edges = tuple(cell for bit, cell in enumerate(cells) if mask & (1 << bit))
        if all(_audit_find_violation(rule, n, edges) is None for rule in premises):
            models.append((n, edges))
    return tuple(models)


def _audit_check(rule, models):
    for n, edges in models:
        binding = _audit_find_violation(rule, n, edges)
        if binding is not None:
            return False, (n, edges, binding)
    return True, None


def _as_input(rule):
    body, head = rule
    return {
        "body": [[a, b] for a, b in body],
        "head": [head[0], head[1]],
    }


def _checker_sound_on_premise_models(body, head, models):
    """Subset-minimality helper; empty body is internal, not an input rule."""
    for n, edges in models:
        mask = sum(1 << (left * n + right) for left, right in edges)
        if _rule_counterexample(body, head, mask, n) is not None:
            return False
    return True


@pytest.mark.parametrize("case", ("B", "C", "D"))
def test_all_candidate_verdicts_match_both_pinned_oracles(case):
    premises = PROBLEMS[case]
    candidates = candidate_universe()
    primary_models = _v1_models(premises, (1, 2, 3))
    audit_models = _audit_models(premises, 4)

    assert len(candidates) == 56
    for candidate in candidates:
        expected_primary = _v1_check(candidate, primary_models) is None
        actual_primary = check_entailment(
            [_as_input(item) for item in premises],
            _as_input(candidate),
            domain_sizes=(1, 2, 3),
        )["status"] == "valid_bounded"
        assert actual_primary == expected_primary, ("primary", case, candidate)

        expected_audit, _ = _audit_check(candidate, audit_models)
        actual_audit = check_entailment(
            [_as_input(item) for item in premises],
            _as_input(candidate),
            domain_sizes=(4,),
        )["status"] == "valid_bounded"
        assert actual_audit == expected_audit, ("size-4", case, candidate)


@pytest.mark.parametrize("case,expected_size", (("B", 1), ("C", 0), ("D", 5)))
def test_reconstructed_bounded_reference_matches_v231(case, expected_size):
    premises = PROBLEMS[case]
    candidates = candidate_universe()
    primary_models = _v1_models(premises, (1, 2, 3))
    audit_models = _audit_models(premises, 4)
    premise_canonical = {canonical(rule) for rule in premises}

    # Reconstruct v2.3.1: sound candidates -> remove non-minimal rules ->
    # exclude premise rules and head-in-body -> independent size-4 audit.
    source_sound = {
        candidate for candidate in candidates
        if _v1_check(candidate, primary_models) is None
    }
    source_minimal = set()
    for body, head in source_sound:
        if (body, head) in premise_canonical or head in body:
            continue
        if all(
            _v1_check((tuple(sub_body), head), primary_models) is not None
            for size in range(len(body))
            for sub_body in combinations(body, size)
        ):
            source_minimal.add((body, head))
    source_reference = {
        candidate for candidate in source_minimal
        if _audit_check(candidate, audit_models)[0]
    }

    # Reconstruct the same set using the new checker for candidate verdicts.
    checker_sound = {
        candidate for candidate in candidates
        if check_entailment(
            [_as_input(item) for item in premises],
            _as_input(candidate),
            domain_sizes=(1, 2, 3),
        )["status"] == "valid_bounded"
    }
    checker_minimal = set()
    for body, head in checker_sound:
        if (body, head) in premise_canonical or head in body:
            continue
        if all(
            not _checker_sound_on_premise_models(sub_body, head, primary_models)
            for size in range(len(body))
            for sub_body in combinations(body, size)
        ):
            checker_minimal.add((body, head))
    checker_reference = {
        candidate for candidate in checker_minimal
        if check_entailment(
            [_as_input(item) for item in premises],
            _as_input(candidate),
            domain_sizes=(4,),
        )["status"] == "valid_bounded"
    }

    assert len(source_reference) == expected_size
    assert checker_reference == source_reference
