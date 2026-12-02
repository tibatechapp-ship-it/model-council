"""Exhaustive finite-model checker for positive E/2 Horn rules.

This is a bounded semantic oracle, not an unbounded theorem prover and not
a Popper adapter. Variables are universally quantified over each non-empty
finite domain. The relation is an arbitrary subset of D x D.
"""
from __future__ import annotations

from itertools import product
from typing import Any

VARIABLES = frozenset({"x", "y", "z"})
MAX_DOMAIN_SIZE = 4


class InvalidInput(ValueError):
    """The supplied rule does not satisfy the supported source grammar."""


class NotComparable(ValueError):
    """The input uses semantics outside the finite checker contract."""


def _parse_rule(rule: Any) -> tuple[tuple[tuple[str, str], ...], tuple[str, str]]:
    if not isinstance(rule, dict) or set(rule) != {"body", "head"}:
        raise InvalidInput("A rule must contain exactly body and head.")
    body = rule["body"]
    head = rule["head"]
    if not isinstance(body, list) or not 1 <= len(body) <= 2:
        raise InvalidInput("Rule body must contain one or two E/2 atoms.")
    if not isinstance(head, list) or len(head) != 2:
        raise InvalidInput("Rule head must be exactly one E/2 atom.")
    atoms: list[tuple[str, str]] = []
    for atom in [*body, head]:
        if not isinstance(atom, list) or len(atom) != 2:
            raise InvalidInput("Every atom must be a two-variable E/2 list.")
        if any(not isinstance(term, str) for term in atom):
            raise NotComparable("Only variable terms are supported; constants/functions are excluded.")
        if any(term not in VARIABLES for term in atom):
            raise NotComparable("Variables must be drawn from x, y, z.")
        atoms.append((atom[0], atom[1]))
    if len(set(atoms[:-1])) != len(atoms[:-1]):
        raise InvalidInput("Duplicate body atoms are outside the source candidate grammar.")
    return tuple(atoms[:-1]), atoms[-1]


def _edge(mask: int, n: int, left: int, right: int) -> bool:
    return bool(mask & (1 << (left * n + right)))


def _rule_counterexample(
    body: tuple[tuple[str, str], ...],
    head: tuple[str, str],
    mask: int,
    n: int,
) -> dict[str, int] | None:
    names = sorted({name for atom in (*body, head) for name in atom})
    for values in product(range(n), repeat=len(names)):
        assignment = dict(zip(names, values, strict=True))
        if all(_edge(mask, n, assignment[a], assignment[b]) for a, b in body):
            if not _edge(mask, n, assignment[head[0]], assignment[head[1]]):
                return assignment
    return None


def check_entailment(
    premises: list[dict[str, Any]],
    target: dict[str, Any],
    *,
    domain_sizes: tuple[int, ...] = (1, 2, 3),
) -> dict[str, Any]:
    """Check whether every finite model of premises satisfies target.

    valid_bounded means no countermodel was found at the requested sizes.
    invalid_bounded includes a concrete relation and variable assignment.
    The empty relation is always a model for this positive, non-empty-body
    Horn fragment, so premise-theory vacuity cannot occur in this grammar.
    """
    try:
        if not isinstance(premises, list):
            raise InvalidInput("Premises must be a list of rules.")
        parsed_premises = [_parse_rule(rule) for rule in premises]
        parsed_target = _parse_rule(target)
        if not isinstance(domain_sizes, tuple) or not domain_sizes:
            raise InvalidInput("domain_sizes must be a non-empty tuple.")
        if any(type(n) is not int or n < 1 or n > MAX_DOMAIN_SIZE for n in domain_sizes):
            raise InvalidInput(f"Domain sizes must be integers in 1..{MAX_DOMAIN_SIZE}.")
    except InvalidInput as exc:
        return {"status": "invalid", "reason": str(exc)}
    except NotComparable as exc:
        return {"status": "not_comparable", "reason": str(exc)}

    per_domain: list[dict[str, int]] = []
    for n in domain_sizes:
        interpretation_count = 1 << (n * n)
        premise_model_count = 0
        for mask in range(interpretation_count):
            premise_holds = True
            for body, head in parsed_premises:
                if _rule_counterexample(body, head, mask, n) is not None:
                    premise_holds = False
                    break
            if not premise_holds:
                continue
            premise_model_count += 1
            body, head = parsed_target
            assignment = _rule_counterexample(body, head, mask, n)
            if assignment is not None:
                relation = [
                    [left, right]
                    for left in range(n)
                    for right in range(n)
                    if _edge(mask, n, left, right)
                ]
                return {
                    "status": "invalid_bounded",
                    "domain_size": n,
                    "relation": relation,
                    "counterexample_assignment": assignment,
                    "interpretations_examined": sum(
                        item["interpretations_examined"] for item in per_domain
                    ) + mask + 1,
                    "premise_models_examined": sum(
                        item["premise_models"] for item in per_domain
                    ) + premise_model_count,
                    "domain_results": per_domain + [{
                        "domain_size": n,
                        "interpretations_examined": mask + 1,
                        "premise_models": premise_model_count,
                    }],
                }
        per_domain.append({
            "domain_size": n,
            "interpretations_examined": interpretation_count,
            "premise_models": premise_model_count,
        })

    return {
        "status": "valid_bounded",
        "domain_sizes": list(domain_sizes),
        "interpretations_examined": sum(item["interpretations_examined"] for item in per_domain),
        "premise_models_examined": sum(item["premise_models"] for item in per_domain),
        "domain_results": per_domain,
        "scope_note": "Bounded result only; not an unbounded logical proof.",
    }


def check_source_recheck(
    premises: list[dict[str, Any]],
    target: dict[str, Any],
) -> dict[str, Any]:
    """Run primary sizes 1–3 and the independent size-4 recheck separately."""
    primary = check_entailment(premises, target, domain_sizes=(1, 2, 3))
    if primary["status"] != "valid_bounded":
        return {"status": primary["status"], "primary": primary, "independent_recheck": None}
    recheck = check_entailment(premises, target, domain_sizes=(4,))
    return {
        "status": recheck["status"],
        "primary": primary,
        "independent_recheck": recheck,
        "scope_note": "Primary bounded check (1–3) and independent size-4 recheck are reported separately.",
    }
