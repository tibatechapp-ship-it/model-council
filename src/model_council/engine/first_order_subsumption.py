"""Bounded, one-way first-order clause subsumption.

A clause C subsumes D when one substitution for variables in C makes C a
literal subset of D. Variables in D are rigid matching targets. A resource
limit yields None (unknown), never a pruning decision.
"""
from __future__ import annotations

from collections.abc import Mapping

from model_council.engine.first_order_logic import FirstOrderLiteral, Term

Clause = tuple[FirstOrderLiteral, ...]


def _match_term(pattern: Term, target: Term, substitution: dict[str, Term]) -> bool:
    if pattern.kind == "variable":
        previous = substitution.get(pattern.symbol)
        if previous is None:
            substitution[pattern.symbol] = target
            return True
        return previous == target
    if (
        target.kind != "function"
        or pattern.symbol != target.symbol
        or len(pattern.arguments) != len(target.arguments)
    ):
        return False
    return all(
        _match_term(left, right, substitution)
        for left, right in zip(pattern.arguments, target.arguments, strict=True)
    )


def _match_literal(
    pattern: FirstOrderLiteral,
    target: FirstOrderLiteral,
    substitution: dict[str, Term],
) -> bool:
    if (
        pattern.predicate != target.predicate
        or pattern.negated != target.negated
        or len(pattern.arguments) != len(target.arguments)
    ):
        return False
    return all(
        _match_term(left, right, substitution)
        for left, right in zip(pattern.arguments, target.arguments, strict=True)
    )


def first_order_clause_subsumes(
    subsumer: Clause,
    target: Clause,
    *,
    max_match_attempts: int = 10_000,
    metrics: dict[str, int] | None = None,
) -> bool | None:
    """Return True/False, or None when bounded matching cannot decide.

    Only variables in the subsumer may be instantiated. Each literal in it
    must map to a distinct literal in target under one shared substitution.
    """
    if not 1 <= max_match_attempts <= 1_000_000:
        raise ValueError("max_match_attempts must be between 1 and 1,000,000.")
    if metrics is not None:
        metrics["subsumption_calls"] += 1
    if len(subsumer) > len(target):
        return False
    if not subsumer:
        return True
    if any(
        not any(
            left.predicate == right.predicate
            and left.negated == right.negated
            and len(left.arguments) == len(right.arguments)
            for right in target
        )
        for left in subsumer
    ):
        return False
    patterns = tuple(sorted(
        subsumer,
        key=lambda item: sum(
            candidate.predicate == item.predicate
            and candidate.negated == item.negated
            and len(candidate.arguments) == len(item.arguments)
            for candidate in target
        ),
    ))
    attempts = 0
    exhausted = False

    def search(
        position: int,
        used: frozenset[int],
        substitution: Mapping[str, Term],
    ) -> bool:
        nonlocal attempts, exhausted
        if position == len(patterns):
            return True
        pattern = patterns[position]
        for index, candidate in enumerate(target):
            if index in used:
                continue
            if (
                pattern.predicate != candidate.predicate
                or pattern.negated != candidate.negated
                or len(pattern.arguments) != len(candidate.arguments)
            ):
                continue
            attempts += 1
            if metrics is not None:
                metrics["subsumption_literal_match_attempts"] += 1
            if attempts > max_match_attempts:
                exhausted = True
                return False
            updated = dict(substitution)
            if _match_literal(pattern, candidate, updated) and search(
                position + 1, used | {index}, updated
            ):
                return True
            if exhausted:
                return False
        return False

    matched = search(0, frozenset(), {})
    if matched:
        return True
    return None if exhausted else False
