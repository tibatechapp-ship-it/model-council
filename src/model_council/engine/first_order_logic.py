"""Typed first-order syntax, capture-avoiding substitution, unification and resolution.

This is an executable inference kernel, not yet a complete first-order prover.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Term(BaseModel):
    """A variable or a function application; zero-arity functions are constants."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["variable", "function"]
    symbol: str = Field(min_length=1, max_length=80)
    arguments: tuple[Term, ...] = Field(default=(), max_length=64)

    @model_validator(mode="after")
    def validate_term(self) -> Term:
        if self.kind == "variable" and self.arguments:
            raise ValueError("Variables cannot have function arguments.")
        pending = [(self, 0)]
        while pending:
            term, depth = pending.pop()
            if depth > 64:
                raise ValueError("Term exceeds maximum nesting depth of 64.")
            pending.extend((child, depth + 1) for child in term.arguments)
        return self


class FirstOrderLiteral(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    predicate: str = Field(min_length=1, max_length=80)
    arguments: tuple[Term, ...] = Field(max_length=64)
    negated: bool = False


class FirstOrderFormula(BaseModel):
    """Formula AST supporting predicates, connectives, and quantifiers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operator: Literal[
        "predicate", "not", "and", "or", "implies", "iff", "forall", "exists"
    ]
    predicate: str | None = Field(default=None, min_length=1, max_length=80)
    terms: tuple[Term, ...] = Field(default=(), max_length=64)
    variable: str | None = Field(default=None, min_length=1, max_length=80)
    operands: tuple[FirstOrderFormula, ...] = Field(default=(), max_length=256)

    @model_validator(mode="after")
    def validate_shape(self) -> FirstOrderFormula:
        count = len(self.operands)
        if self.operator == "predicate":
            if self.predicate is None or self.variable is not None or count:
                raise ValueError(
                    "A predicate requires a name and no binder or operands."
                )
        else:
            if self.predicate is not None or self.terms:
                raise ValueError("Only predicate formulas may declare predicate terms.")
            if self.operator == "not" and count != 1:
                raise ValueError("Negation requires exactly one operand.")
            if self.operator in {"implies", "iff"} and count != 2:
                raise ValueError(f"{self.operator} requires exactly two operands.")
            if self.operator in {"and", "or"} and count < 2:
                raise ValueError(f"{self.operator} requires at least two operands.")
            if self.operator in {"forall", "exists"}:
                if self.variable is None or count != 1:
                    raise ValueError(
                        "A quantifier requires one bound variable and one body."
                    )
            elif self.variable is not None:
                raise ValueError("Only quantifiers may declare a bound variable.")
        stack = [(self, 1)]
        nodes = 0
        while stack:
            node, depth = stack.pop()
            nodes += 1
            if nodes > 4096 or depth > 128:
                raise ValueError("First-order formula exceeds structural limits.")
            stack.extend((child, depth + 1) for child in node.operands)
        return self


class UnificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unified: bool
    substitution: dict[str, Term] = Field(default_factory=dict)
    reason: str


class ResolutionInference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    left_index: int = Field(ge=0)
    right_index: int = Field(ge=0)
    predicate: str
    substitution: dict[str, Term]
    resolvent: tuple[FirstOrderLiteral, ...]


def variable(name: str) -> Term:
    return Term(kind="variable", symbol=name)


def function(name: str, *arguments: Term) -> Term:
    return Term(kind="function", symbol=name, arguments=tuple(arguments))


def predicate(name: str, *terms: Term) -> FirstOrderFormula:
    return FirstOrderFormula(operator="predicate", predicate=name, terms=tuple(terms))


def forall(name: str, body: FirstOrderFormula) -> FirstOrderFormula:
    return FirstOrderFormula(operator="forall", variable=name, operands=(body,))


def exists(name: str, body: FirstOrderFormula) -> FirstOrderFormula:
    return FirstOrderFormula(operator="exists", variable=name, operands=(body,))


def _walk(term: Term, substitution: Mapping[str, Term]) -> Term:
    current = term
    visited: set[str] = set()
    while current.kind == "variable" and current.symbol in substitution:
        if current.symbol in visited:
            raise ValueError("Cyclic substitution detected.")
        visited.add(current.symbol)
        current = substitution[current.symbol]
    return current


def apply_term_substitution(
    term: Term, substitution: Mapping[str, Term]
) -> Term:
    current = _walk(term, substitution)
    if current.kind == "variable":
        return current
    return Term(
        kind="function",
        symbol=current.symbol,
        arguments=tuple(
            apply_term_substitution(child, substitution)
            for child in current.arguments
        ),
    )


def _occurs(name: str, term: Term, substitution: Mapping[str, Term]) -> bool:
    current = _walk(term, substitution)
    if current.kind == "variable":
        return current.symbol == name
    return any(_occurs(name, child, substitution) for child in current.arguments)


def unify_terms(left: Term, right: Term) -> UnificationResult:
    """Compute a most-general unifier, rejecting cyclic substitutions."""
    pending = [(left, right)]
    substitution: dict[str, Term] = {}
    while pending:
        first, second = pending.pop()
        first = apply_term_substitution(first, substitution)
        second = apply_term_substitution(second, substitution)
        if first == second:
            continue
        if first.kind == "variable":
            if _occurs(first.symbol, second, substitution):
                return UnificationResult(
                    unified=False, reason="Occurs check rejected a cyclic binding."
                )
            substitution[first.symbol] = second
            continue
        if second.kind == "variable":
            if _occurs(second.symbol, first, substitution):
                return UnificationResult(
                    unified=False, reason="Occurs check rejected a cyclic binding."
                )
            substitution[second.symbol] = first
            continue
        if (
            first.symbol != second.symbol
            or len(first.arguments) != len(second.arguments)
        ):
            return UnificationResult(
                unified=False, reason="Function symbols or arities do not match."
            )
        pending.extend(zip(first.arguments, second.arguments, strict=True))
    normalized = {
        name: apply_term_substitution(value, substitution)
        for name, value in substitution.items()
    }
    return UnificationResult(
        unified=True,
        substitution=normalized,
        reason="A most-general unifier was found.",
    )


def _free_variables_term(term: Term) -> set[str]:
    if term.kind == "variable":
        return {term.symbol}
    result: set[str] = set()
    for child in term.arguments:
        result.update(_free_variables_term(child))
    return result


def free_variables(formula: FirstOrderFormula) -> tuple[str, ...]:
    def visit(node: FirstOrderFormula, bound: frozenset[str]) -> set[str]:
        if node.operator == "predicate":
            found: set[str] = set()
            for item in node.terms:
                found.update(_free_variables_term(item))
            return found - bound
        if node.operator in {"forall", "exists"}:
            assert node.variable is not None
            return visit(node.operands[0], bound | {node.variable})
        result: set[str] = set()
        for child in node.operands:
            result.update(visit(child, bound))
        return result
    return tuple(sorted(visit(formula, frozenset())))


def apply_formula_substitution(
    formula: FirstOrderFormula, substitution: Mapping[str, Term]
) -> FirstOrderFormula:
    """Apply substitution while alpha-renaming binders to avoid variable capture."""
    if formula.operator == "predicate":
        return FirstOrderFormula(
            operator="predicate",
            predicate=formula.predicate,
            terms=tuple(
                apply_term_substitution(term, substitution)
                for term in formula.terms
            ),
        )
    if formula.operator in {"forall", "exists"}:
        assert formula.variable is not None
        bound = formula.variable
        reduced = {key: value for key, value in substitution.items() if key != bound}
        replacement_free: set[str] = set()
        for value in reduced.values():
            replacement_free.update(_free_variables_term(value))
        body = formula.operands[0]
        if bound in replacement_free:
            occupied = set(free_variables(body)) | replacement_free | {bound}
            index = 0
            fresh = f"{bound}_alpha"
            while fresh in occupied:
                index += 1
                fresh = f"{bound}_alpha{index}"
            renamed = apply_formula_substitution(body, {bound: variable(fresh)})
            return FirstOrderFormula(
                operator=formula.operator,
                variable=fresh,
                operands=(apply_formula_substitution(renamed, reduced),),
            )
        return FirstOrderFormula(
            operator=formula.operator,
            variable=bound,
            operands=(apply_formula_substitution(body, reduced),),
        )
    return FirstOrderFormula(
        operator=formula.operator,
        operands=tuple(
            apply_formula_substitution(child, substitution)
            for child in formula.operands
        ),
    )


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


def _standardize_literal(
    literal: FirstOrderLiteral, prefix: str
) -> FirstOrderLiteral:
    names: set[str] = set()
    for term in literal.arguments:
        names.update(_free_variables_term(term))
    renaming = {name: variable(f"{prefix}{name}") for name in names}
    return _substitute_literal(literal, renaming)


def resolve_first_order_clauses(
    left: tuple[FirstOrderLiteral, ...],
    right: tuple[FirstOrderLiteral, ...],
    *,
    right_variable_prefix: str = "r_",
) -> tuple[ResolutionInference, ...]:
    """Generate every single-pivot binary resolvent for two standardized clauses.

    The caller must standardize variables apart across clauses. The right clause
    is standardized automatically using the supplied deterministic prefix.
    """
    if not right_variable_prefix or len(right_variable_prefix) > 40:
        raise ValueError("right_variable_prefix must contain 1 to 40 characters.")
    occupied: set[str] = set()
    for literal in left + right:
        for term in literal.arguments:
            occupied.update(_free_variables_term(term))
    prefix = right_variable_prefix
    suffix = 0
    while any(f"{prefix}{name}" in occupied for name in occupied):
        suffix += 1
        prefix = f"{right_variable_prefix}{suffix}_"
    standardized_right = tuple(
        _standardize_literal(item, prefix) for item in right
    )
    results: list[ResolutionInference] = []
    for left_index, left_literal in enumerate(left):
        for right_index, right_literal in enumerate(standardized_right):
            if (
                left_literal.predicate != right_literal.predicate
                or left_literal.negated == right_literal.negated
                or len(left_literal.arguments) != len(right_literal.arguments)
            ):
                continue
            substitution: dict[str, Term] = {}
            possible = True
            for first, second in zip(
                left_literal.arguments, right_literal.arguments, strict=True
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
                for index, item in enumerate(left)
                if index != left_index
            ) + tuple(
                _substitute_literal(item, substitution)
                for index, item in enumerate(standardized_right)
                if index != right_index
            )
            signatures = {
                (item.predicate, item.arguments, item.negated)
                for item in resolvent
            }
            tautological = any(
                (name, args, not polarity) in signatures
                for name, args, polarity in signatures
            )
            if tautological:
                continue
            results.append(
                ResolutionInference(
                    left_index=left_index,
                    right_index=right_index,
                    predicate=left_literal.predicate,
                    substitution=substitution,
                    resolvent=resolvent,
                )
            )
    return tuple(results)
