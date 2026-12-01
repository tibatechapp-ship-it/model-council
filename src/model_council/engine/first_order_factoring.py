"""First-order factoring inference and independent certificate checking."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    Term,
    _substitute_literal,
    apply_term_substitution,
    unify_terms,
)


class FactoringInference(BaseModel):
    """A same-polarity unification step that removes one duplicate literal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: Literal["factoring"] = "factoring"
    left_index: int = Field(ge=0)
    right_index: int = Field(ge=0)
    predicate: str = Field(min_length=1, max_length=80)
    substitution: dict[str, Term]
    resolvent: tuple[FirstOrderLiteral, ...]



def has_first_order_factoring_opportunity(
    clause: tuple[FirstOrderLiteral, ...],
) -> bool:
    """Return early when a sound same-polarity factor exists.

    Avoid building inference records when only the existence of a factor matters.
    """
    for left_index, left in enumerate(clause):
        for right_index in range(left_index + 1, len(clause)):
            right = clause[right_index]
            if (
                left.predicate != right.predicate
                or left.negated != right.negated
                or len(left.arguments) != len(right.arguments)
            ):
                continue
            substitution: dict[str, Term] = {}
            for first, second in zip(
                left.arguments, right.arguments, strict=True
            ):
                unified = unify_terms(
                    apply_term_substitution(first, substitution),
                    apply_term_substitution(second, substitution),
                )
                if not unified.unified:
                    break
                substitution.update(unified.substitution)
            else:
                resolvent = tuple(
                    _substitute_literal(item, substitution)
                    for index, item in enumerate(clause)
                    if index != right_index
                )
                signatures = {
                    (item.predicate, item.arguments, item.negated)
                    for item in resolvent
                }
                if not any(
                    (name, args, not polarity)
                    in signatures
                    for name, args, polarity in signatures
                ):
                    return True
    return False

def factor_first_order_clause(
    clause: tuple[FirstOrderLiteral, ...],
) -> tuple[FactoringInference, ...]:
    """Generate all sound single-step factors from a clause."""
    results: list[FactoringInference] = []
    for left_index, left in enumerate(clause):
        for right_index in range(left_index + 1, len(clause)):
            right = clause[right_index]
            if (
                left.predicate != right.predicate
                or left.negated != right.negated
                or len(left.arguments) != len(right.arguments)
            ):
                continue
            substitution: dict[str, Term] = {}
            possible = True
            for first, second in zip(
                left.arguments, right.arguments, strict=True
            ):
                unified = unify_terms(
                    apply_term_substitution(first, substitution),
                    apply_term_substitution(second, substitution),
                )
                if not unified.unified:
                    possible = False
                    break
                substitution.update(unified.substitution)
            if not possible:
                continue
            resolvent = tuple(
                _substitute_literal(item, substitution)
                for index, item in enumerate(clause)
                if index != right_index
            )
            signatures = {
                (item.predicate, item.arguments, item.negated)
                for item in resolvent
            }
            if any(
                (name, args, not polarity) in signatures
                for name, args, polarity in signatures
            ):
                continue
            results.append(FactoringInference(
                left_index=left_index,
                right_index=right_index,
                predicate=left.predicate,
                substitution=substitution,
                resolvent=resolvent,
            ))
    return tuple(results)


def _apply_substitution_independently(
    term: Term,
    substitution: Mapping[str, Term],
    trail: frozenset[str] = frozenset(),
) -> Term:
    if term.kind == "variable":
        replacement = substitution.get(term.symbol)
        if replacement is None:
            return term
        if term.symbol in trail:
            raise ValueError("Cyclic substitution in factoring certificate.")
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
    literal: FirstOrderLiteral,
    substitution: Mapping[str, Term],
) -> FirstOrderLiteral:
    return FirstOrderLiteral(
        predicate=literal.predicate,
        negated=literal.negated,
        arguments=tuple(
            _apply_substitution_independently(term, substitution)
            for term in literal.arguments
        ),
    )


def verify_first_order_factoring_inference(
    clause: tuple[FirstOrderLiteral, ...],
    inference: FactoringInference,
) -> bool:
    """Independently replay a single same-polarity factoring inference."""
    try:
        left_index = inference.left_index
        right_index = inference.right_index
        if (
            left_index < 0
            or right_index < 0
            or left_index >= len(clause)
            or right_index >= len(clause)
            or left_index == right_index
        ):
            return False
        left = clause[left_index]
        right = clause[right_index]
        if (
            inference.predicate != left.predicate
            or left.predicate != right.predicate
            or left.negated != right.negated
            or len(left.arguments) != len(right.arguments)
        ):
            return False
        substitution = inference.substitution
        if any(
            not isinstance(name, str) or not isinstance(term, Term)
            for name, term in substitution.items()
        ):
            return False
        for first, second in zip(
            left.arguments, right.arguments, strict=True
        ):
            if (
                _apply_substitution_independently(first, substitution)
                != _apply_substitution_independently(second, substitution)
            ):
                return False
        expected = tuple(
            _substitute_literal_independently(item, substitution)
            for index, item in enumerate(clause)
            if index != right_index
        )
        if inference.resolvent != expected:
            return False
        signatures = {
            (item.predicate, item.arguments, item.negated)
            for item in expected
        }
        return not any(
            (name, args, not polarity)
            in signatures
            for name, args, polarity in signatures
        )
    except (KeyError, TypeError, ValueError, RecursionError):
        return False
