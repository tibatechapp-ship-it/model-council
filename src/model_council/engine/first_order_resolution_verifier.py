"""Independent checker for single-step first-order resolution records.

The checker re-derives standardization, substitution, pivot compatibility, and
the resolvent instead of trusting the inference generator's output. It checks
soundness of one inference, not completeness or theoremhood.
"""
from __future__ import annotations

from collections.abc import Mapping

from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    ResolutionInference,
    Term,
    variable,
)


def _variables_in_clause(clause: tuple[FirstOrderLiteral, ...]) -> set[str]:
    found: set[str] = set()
    pending = [term for literal in clause for term in literal.arguments]
    while pending:
        term = pending.pop()
        if term.kind == "variable":
            found.add(term.symbol)
        else:
            pending.extend(term.arguments)
    return found


def _independent_standardize_right(
    left: tuple[FirstOrderLiteral, ...],
    right: tuple[FirstOrderLiteral, ...],
) -> tuple[FirstOrderLiteral, ...]:
    """Recreate deterministic apart-renaming without kernel substitution code."""
    occupied = _variables_in_clause(left) | _variables_in_clause(right)
    prefix = "r_"
    suffix = 0
    while any(prefix + name in occupied for name in occupied):
        suffix += 1
        prefix = f"r_{suffix}_"
    renaming = {name: prefix + name for name in _variables_in_clause(right)}

    def rename(term: Term) -> Term:
        if term.kind == "variable":
            return variable(renaming.get(term.symbol, term.symbol))
        return Term(
            kind="function",
            symbol=term.symbol,
            arguments=tuple(rename(child) for child in term.arguments),
        )

    return tuple(
        FirstOrderLiteral(
            predicate=literal.predicate,
            negated=literal.negated,
            arguments=tuple(rename(term) for term in literal.arguments),
        )
        for literal in right
    )


def _apply_substitution_independently(
    term: Term,
    substitution: Mapping[str, Term],
    trail: frozenset[str] = frozenset(),
) -> Term:
    """Replay a substitution without using the kernel's substitution function."""
    if term.kind == "variable":
        replacement = substitution.get(term.symbol)
        if replacement is None:
            return term
        if term.symbol in trail:
            raise ValueError("Cyclic substitution in inference record.")
        return _apply_substitution_independently(
            replacement, substitution, trail | {term.symbol}
        )
    return Term(
        kind="function",
        symbol=term.symbol,
        arguments=tuple(
            _apply_substitution_independently(child, substitution, trail)
            for child in term.arguments
        ),
    )


def _substitute_literal_independently(
    literal: FirstOrderLiteral, substitution: Mapping[str, Term]
) -> FirstOrderLiteral:
    return FirstOrderLiteral(
        predicate=literal.predicate,
        negated=literal.negated,
        arguments=tuple(
            _apply_substitution_independently(term, substitution)
            for term in literal.arguments
        ),
    )


def _contains_complementary_pair(
    clause: tuple[FirstOrderLiteral, ...],
) -> bool:
    signatures = {
        (literal.predicate, literal.arguments, literal.negated)
        for literal in clause
    }
    return any(
        (predicate, arguments, not polarity) in signatures
        for predicate, arguments, polarity in signatures
    )


def verify_first_order_resolution_inference(
    left: tuple[FirstOrderLiteral, ...],
    right: tuple[FirstOrderLiteral, ...],
    inference: ResolutionInference,
) -> bool:
    """Return whether a record is a sound, exact binary-resolution step.

    This validates one inference record. It does not establish satisfiability,
    proof-search completeness, or theoremhood.
    """
    try:
        if (
            inference.left_index < 0
            or inference.right_index < 0
            or inference.left_index >= len(left)
            or inference.right_index >= len(right)
        ):
            return False
        standardized_right = _independent_standardize_right(left, right)
        left_pivot = left[inference.left_index]
        right_pivot = standardized_right[inference.right_index]
        if (
            inference.predicate != left_pivot.predicate
            or left_pivot.predicate != right_pivot.predicate
            or left_pivot.negated == right_pivot.negated
            or len(left_pivot.arguments) != len(right_pivot.arguments)
        ):
            return False

        substitution = inference.substitution
        if any(
            not isinstance(name, str) or not isinstance(term, Term)
            for name, term in substitution.items()
        ):
            return False

        for first, second in zip(
            left_pivot.arguments, right_pivot.arguments, strict=True
        ):
            if (
                _apply_substitution_independently(first, substitution)
                != _apply_substitution_independently(second, substitution)
            ):
                return False

        expected = tuple(
            _substitute_literal_independently(literal, substitution)
            for index, literal in enumerate(left)
            if index != inference.left_index
        ) + tuple(
            _substitute_literal_independently(literal, substitution)
            for index, literal in enumerate(standardized_right)
            if index != inference.right_index
        )
        if inference.resolvent != expected:
            return False
        return not _contains_complementary_pair(expected)
    except (KeyError, TypeError, ValueError, RecursionError):
        return False
