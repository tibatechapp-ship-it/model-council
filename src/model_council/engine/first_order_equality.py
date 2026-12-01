"""Bounded equality resolution and paramodulation (superposition) rules.

This module deliberately implements sound raw inferences without claiming a
complete ordered-superposition calculus. Resource-bounded search remains
incomplete; every emitted step is independently replayable.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import (
    FirstOrderLiteral,
    Term,
    apply_term_substitution,
    unify_terms,
    variable,
)


EQUALITY = "="


class EqualityResolutionInference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: Literal["equality_resolution"] = "equality_resolution"
    equality_index: int = Field(ge=0)
    substitution: dict[str, Term]
    resolvent: tuple[FirstOrderLiteral, ...]


class SuperpositionInference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: Literal["superposition"] = "superposition"
    equality_index: int = Field(ge=0)
    target_index: int = Field(ge=0)
    equality_side: Literal[0, 1]
    target_argument_index: int = Field(ge=0)
    position: tuple[int, ...] = Field(max_length=128)
    substitution: dict[str, Term]
    resolvent: tuple[FirstOrderLiteral, ...]


def _variables(clause: tuple[FirstOrderLiteral, ...]) -> set[str]:
    found: set[str] = set()
    pending = [term for lit in clause for term in lit.arguments]
    while pending:
        term = pending.pop()
        if term.kind == "variable":
            found.add(term.symbol)
        else:
            pending.extend(term.arguments)
    return found


def _standardize_target(
    source: tuple[FirstOrderLiteral, ...],
    target: tuple[FirstOrderLiteral, ...],
) -> tuple[FirstOrderLiteral, ...]:
    occupied = _variables(source) | _variables(target)
    prefix = "eq_r_"
    suffix = 0
    while any(prefix + name in occupied for name in occupied):
        suffix += 1
        prefix = f"eq_r_{suffix}_"
    renaming = {name: variable(prefix + name) for name in _variables(target)}

    def rename(term: Term) -> Term:
        if term.kind == "variable":
            return renaming.get(term.symbol, term)
        return Term(
            kind="function",
            symbol=term.symbol,
            arguments=tuple(rename(child) for child in term.arguments),
        )

    return tuple(
        FirstOrderLiteral(
            predicate=lit.predicate,
            negated=lit.negated,
            arguments=tuple(rename(term) for term in lit.arguments),
        )
        for lit in target
    )


def _unify_pairs(pairs: tuple[tuple[Term, Term], ...]) -> dict[str, Term] | None:
    substitution: dict[str, Term] = {}
    for left, right in pairs:
        result = unify_terms(
            apply_term_substitution(left, substitution),
            apply_term_substitution(right, substitution),
        )
        if not result.unified:
            return None
        substitution.update(result.substitution)
    try:
        return {
            name: apply_term_substitution(term, substitution)
            for name, term in substitution.items()
        }
    except ValueError:
        return None


def _at_position(term: Term, position: tuple[int, ...]) -> Term | None:
    current = term
    for index in position:
        if index < 0 or index >= len(current.arguments):
            return None
        current = current.arguments[index]
    return current


def _replace_position(
    term: Term, position: tuple[int, ...], replacement: Term
) -> Term | None:
    if not position:
        return replacement
    index = position[0]
    if index < 0 or index >= len(term.arguments):
        return None
    children = list(term.arguments)
    updated = _replace_position(children[index], position[1:], replacement)
    if updated is None:
        return None
    children[index] = updated
    return Term(kind="function", symbol=term.symbol, arguments=tuple(children))


def _positions(term: Term, prefix: tuple[int, ...] = ()) -> tuple[tuple[int, ...], ...]:
    result = [prefix]
    for index, child in enumerate(term.arguments):
        result.extend(_positions(child, prefix + (index,)))
    return tuple(result)


def _substitute_literal(
    literal: FirstOrderLiteral, substitution: Mapping[str, Term]
) -> FirstOrderLiteral:
    return FirstOrderLiteral(
        predicate=literal.predicate,
        negated=literal.negated,
        arguments=tuple(
            apply_term_substitution(term, substitution)
            for term in literal.arguments
        ),
    )


def _tautological(clause: tuple[FirstOrderLiteral, ...]) -> bool:
    signatures = {
        (lit.predicate, lit.arguments, lit.negated) for lit in clause
    }
    return any(
        (name, args, not polarity) in signatures
        for name, args, polarity in signatures
    )


def resolve_negative_equalities(
    clause: tuple[FirstOrderLiteral, ...],
) -> tuple[EqualityResolutionInference, ...]:
    """Apply equality resolution to negative literals s != t."""
    results: list[EqualityResolutionInference] = []
    for index, lit in enumerate(clause):
        if lit.predicate != EQUALITY or not lit.negated or len(lit.arguments) != 2:
            continue
        substitution = _unify_pairs(((lit.arguments[0], lit.arguments[1]),))
        if substitution is None:
            continue
        resolvent = tuple(
            _substitute_literal(item, substitution)
            for i, item in enumerate(clause)
            if i != index
        )
        if not _tautological(resolvent):
            results.append(
                EqualityResolutionInference(
                    equality_index=index,
                    substitution=substitution,
                    resolvent=resolvent,
                )
            )
    return tuple(results)


def superpose_first_order_clauses(
    source: tuple[FirstOrderLiteral, ...],
    target: tuple[FirstOrderLiteral, ...],
) -> tuple[SuperpositionInference, ...]:
    """Generate sound positive-equality replacement steps at every term position.

    The target clause is deterministically standardized apart. Both equality
    orientations are explored; no ordering/selection restriction is claimed.
    """
    standardized = _standardize_target(source, target)
    results: list[SuperpositionInference] = []
    for eq_index, equality in enumerate(source):
        if (
            equality.predicate != EQUALITY
            or equality.negated
            or len(equality.arguments) != 2
        ):
            continue
        for side in (0, 1):
            lhs, rhs = equality.arguments[side], equality.arguments[1 - side]
            for target_index, literal in enumerate(standardized):
                for argument_index, argument in enumerate(literal.arguments):
                    for position in _positions(argument):
                        selected = _at_position(argument, position)
                        if selected is None:
                            continue
                        substitution = _unify_pairs(((lhs, selected),))
                        if substitution is None:
                            continue
                        rewritten = _replace_position(
                            argument, position, rhs
                        )
                        if rewritten is None:
                            continue
                        rewritten = apply_term_substitution(rewritten, substitution)
                        rewritten_literal = FirstOrderLiteral(
                            predicate=literal.predicate,
                            negated=literal.negated,
                            arguments=tuple(
                                rewritten if i == argument_index
                                else apply_term_substitution(term, substitution)
                                for i, term in enumerate(literal.arguments)
                            ),
                        )
                        resolvent = tuple(
                            _substitute_literal(item, substitution)
                            for i, item in enumerate(source)
                            if i != eq_index
                        ) + tuple(
                            _substitute_literal(item, substitution)
                            if i != target_index else rewritten_literal
                            for i, item in enumerate(standardized)
                        )
                        if _tautological(resolvent):
                            continue
                        results.append(
                            SuperpositionInference(
                                equality_index=eq_index,
                                target_index=target_index,
                                equality_side=side,
                                target_argument_index=argument_index,
                                position=position,
                                substitution=substitution,
                                resolvent=resolvent,
                            )
                        )
    return tuple(results)


def _independent_apply(
    term: Term,
    substitution: Mapping[str, Term],
    trail: frozenset[str] = frozenset(),
) -> Term:
    if term.kind == "variable":
        replacement = substitution.get(term.symbol)
        if replacement is None:
            return term
        if term.symbol in trail:
            raise ValueError("cyclic substitution")
        return _independent_apply(replacement, substitution, trail | {term.symbol})
    return Term(
        kind="function",
        symbol=term.symbol,
        arguments=tuple(
            _independent_apply(child, substitution, trail)
            for child in term.arguments
        ),
    )


def _independent_unifies(
    pairs: tuple[tuple[Term, Term], ...],
    substitution: Mapping[str, Term],
) -> bool:
    return all(
        _independent_apply(left, substitution)
        == _independent_apply(right, substitution)
        for left, right in pairs
    )


def _independent_standardize(
    source: tuple[FirstOrderLiteral, ...],
    target: tuple[FirstOrderLiteral, ...],
) -> tuple[FirstOrderLiteral, ...]:
    occupied = _variables(source) | _variables(target)
    prefix = "eq_r_"
    suffix = 0
    while any(prefix + name in occupied for name in occupied):
        suffix += 1
        prefix = f"eq_r_{suffix}_"
    renaming = {name: prefix + name for name in _variables(target)}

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
            predicate=lit.predicate,
            negated=lit.negated,
            arguments=tuple(rename(term) for term in lit.arguments),
        )
        for lit in target
    )


def _independent_replace(
    term: Term, position: tuple[int, ...], replacement: Term
) -> Term | None:
    if not position:
        return replacement
    index = position[0]
    if term.kind != "function" or index < 0 or index >= len(term.arguments):
        return None
    children = list(term.arguments)
    child = _independent_replace(children[index], position[1:], replacement)
    if child is None:
        return None
    children[index] = child
    return Term(kind="function", symbol=term.symbol, arguments=tuple(children))


def _independent_sub_literal(
    lit: FirstOrderLiteral, substitution: Mapping[str, Term]
) -> FirstOrderLiteral:
    return FirstOrderLiteral(
        predicate=lit.predicate,
        negated=lit.negated,
        arguments=tuple(_independent_apply(t, substitution) for t in lit.arguments),
    )


def verify_equality_resolution(
    clause: tuple[FirstOrderLiteral, ...],
    inference: EqualityResolutionInference,
) -> bool:
    try:
        i = inference.equality_index
        if i < 0 or i >= len(clause):
            return False
        equality = clause[i]
        if (
            equality.predicate != EQUALITY
            or not equality.negated
            or len(equality.arguments) != 2
        ):
            return False
        if not _independent_unifies(
            ((equality.arguments[0], equality.arguments[1]),),
            inference.substitution,
        ):
            return False
        expected = tuple(
            _independent_sub_literal(lit, inference.substitution)
            for j, lit in enumerate(clause) if j != i
        )
        return inference.resolvent == expected and not _tautological(expected)
    except (ValueError, TypeError, RecursionError):
        return False


def verify_superposition(
    source: tuple[FirstOrderLiteral, ...],
    target: tuple[FirstOrderLiteral, ...],
    inference: SuperpositionInference,
) -> bool:
    try:
        eq_i, target_i = inference.equality_index, inference.target_index
        if eq_i < 0 or eq_i >= len(source) or target_i < 0:
            return False
        standardized = _independent_standardize(source, target)
        if target_i >= len(standardized):
            return False
        equality = source[eq_i]
        if (
            equality.predicate != EQUALITY
            or equality.negated
            or len(equality.arguments) != 2
        ):
            return False
        if (
            inference.target_argument_index < 0
            or inference.target_argument_index >= len(standardized[target_i].arguments)
            or inference.equality_side not in (0, 1)
        ):
            return False
        lhs = equality.arguments[inference.equality_side]
        rhs = equality.arguments[1 - inference.equality_side]
        literal = standardized[target_i]
        argument = literal.arguments[inference.target_argument_index]
        selected = argument
        for index in inference.position:
            if index < 0 or index >= len(selected.arguments):
                return False
            selected = selected.arguments[index]
        if not _independent_unifies(((lhs, selected),), inference.substitution):
            return False
        replaced = _independent_replace(argument, inference.position, rhs)
        if replaced is None:
            return False
        rewritten = FirstOrderLiteral(
            predicate=literal.predicate,
            negated=literal.negated,
            arguments=tuple(
                _independent_apply(replaced, inference.substitution)
                if i == inference.target_argument_index
                else _independent_apply(term, inference.substitution)
                for i, term in enumerate(literal.arguments)
            ),
        )
        expected = tuple(
            _independent_sub_literal(item, inference.substitution)
            for i, item in enumerate(source) if i != eq_i
        ) + tuple(
            _independent_sub_literal(item, inference.substitution)
            if i != target_i else rewritten
            for i, item in enumerate(standardized)
        )
        return inference.resolvent == expected and not _tautological(expected)
    except (ValueError, TypeError, RecursionError, IndexError):
        return False
