"""Bounded, provenance-aware clausification for first-order formulas.

The pipeline eliminates implications/biconditionals, builds negation normal
form, standardizes bound variables apart, Skolemizes existential quantifiers,
drops universal quantifiers, and distributes disjunction over conjunction.
It returns clauses but does not perform proof search.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Literal as TypingLiteral

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import (
    FirstOrderFormula,
    FirstOrderLiteral,
    Term,
    function,
    variable,
)


@dataclass(frozen=True)
class _And:
    items: tuple[_Expr, ...]


@dataclass(frozen=True)
class _Or:
    items: tuple[_Expr, ...]


@dataclass(frozen=True)
class _Forall:
    name: str
    body: _Expr


@dataclass(frozen=True)
class _Exists:
    name: str
    body: _Expr


_Expr = FirstOrderLiteral | _And | _Or | _Forall | _Exists
_Clause = tuple[FirstOrderLiteral, ...]


class ClausificationResult(BaseModel):
    """CNF clauses plus transformation provenance and explicit resource status."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TypingLiteral["complete", "budget_exceeded"]
    clauses: tuple[tuple[FirstOrderLiteral, ...], ...] = ()
    standardized_variables: tuple[str, ...] = ()
    skolem_symbols: tuple[str, ...] = ()
    skolem_dependencies: tuple[tuple[str, tuple[str, ...]], ...] = ()
    standardized_variable_bindings: tuple[tuple[str, str], ...] = ()
    skolem_bindings: tuple[tuple[str, str], ...] = ()
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str
    expression_nodes_visited: int = Field(default=0, ge=0)
    cnf_recursive_calls: int = Field(default=0, ge=0)
    cnf_distribution_pairs: int = Field(default=0, ge=0)
    cnf_normalization_calls: int = Field(default=0, ge=0)
    output_clause_count: int = Field(default=0, ge=0)
    output_literal_count: int = Field(default=0, ge=0)


def _term_symbols(term: Term) -> set[str]:
    found = {term.symbol}
    for child in term.arguments:
        found.update(_term_symbols(child))
    return found


def _formula_symbols(formula: FirstOrderFormula) -> set[str]:
    found: set[str] = set()
    stack = [formula]
    while stack:
        node = stack.pop()
        if node.predicate:
            found.add(node.predicate)
        if node.variable:
            found.add(node.variable)
        for term in node.terms:
            found.update(_term_symbols(term))
        stack.extend(node.operands)
    return found


def _digest(formula: FirstOrderFormula) -> str:
    payload = json.dumps(
        formula.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _rename_term(term: Term, environment: dict[str, str]) -> Term:
    if term.kind == "variable":
        return variable(environment.get(term.symbol, term.symbol))
    return function(
        term.symbol,
        *(_rename_term(child, environment) for child in term.arguments),
    )


def _nnf(
    formula: FirstOrderFormula,
    negated: bool,
    environment: dict[str, str],
    fresh_names: set[str],
    standardized: list[str],
    standardized_bindings: list[tuple[str, str]],
) -> _Expr:
    op = formula.operator
    if op == "predicate":
        assert formula.predicate is not None
        return FirstOrderLiteral(
            predicate=formula.predicate,
            arguments=tuple(
                _rename_term(term, environment) for term in formula.terms
            ),
            negated=negated,
        )

    if op == "not":
        return _nnf(
            formula.operands[0],
            not negated,
            environment,
            fresh_names,
            standardized,
            standardized_bindings,
        )

    if op == "implies":
        left, right = formula.operands
        if negated:
            return _And((
                _nnf(
                    left, False, environment, fresh_names, standardized,
                    standardized_bindings,
                ),
                _nnf(
                    right, True, environment, fresh_names, standardized,
                    standardized_bindings,
                ),
            ))
        return _Or((
            _nnf(
                left, True, environment, fresh_names, standardized,
                standardized_bindings,
            ),
            _nnf(
                right, False, environment, fresh_names, standardized,
                standardized_bindings,
            ),
        ))

    if op == "iff":
        left, right = formula.operands
        if negated:
            return _Or((
                _And((
                    _nnf(
                        left, False, environment, fresh_names, standardized,
                        standardized_bindings,
                    ),
                    _nnf(
                        right, True, environment, fresh_names, standardized,
                        standardized_bindings,
                    ),
                )),
                _And((
                    _nnf(
                        left, True, environment, fresh_names, standardized,
                        standardized_bindings,
                    ),
                    _nnf(
                        right, False, environment, fresh_names, standardized,
                        standardized_bindings,
                    ),
                )),
            ))
        return _And((
            _Or((
                _nnf(
                    left, True, environment, fresh_names, standardized,
                    standardized_bindings,
                ),
                _nnf(
                    right, False, environment, fresh_names, standardized,
                    standardized_bindings,
                ),
            )),
            _Or((
                _nnf(
                    right, True, environment, fresh_names, standardized,
                    standardized_bindings,
                ),
                _nnf(
                    left, False, environment, fresh_names, standardized,
                    standardized_bindings,
                ),
            )),
        ))

    if op in {"and", "or"}:
        use_and = (op == "and") != negated
        children = tuple(
            _nnf(
                child, negated, environment, fresh_names, standardized,
                standardized_bindings,
            )
            for child in formula.operands
        )
        return _And(children) if use_and else _Or(children)

    if op in {"forall", "exists"}:
        assert formula.variable is not None
        index = 0
        fresh = f"v_{index}"
        while fresh in fresh_names:
            index += 1
            fresh = f"v_{index}"
        fresh_names.add(fresh)
        standardized.append(fresh)
        standardized_bindings.append((fresh, formula.variable))
        nested_environment = dict(environment)
        nested_environment[formula.variable] = fresh
        body = _nnf(
            formula.operands[0],
            negated,
            nested_environment,
            fresh_names,
            standardized,
            standardized_bindings,
        )
        existential = (op == "exists") != negated
        return _Exists(fresh, body) if existential else _Forall(fresh, body)

    raise ValueError(f"Unsupported first-order operator: {op}")


def _substitute_expr(expr: _Expr, substitution: dict[str, Term]) -> _Expr:
    if isinstance(expr, FirstOrderLiteral):
        def apply(term: Term) -> Term:
            if term.kind == "variable":
                replacement = substitution.get(term.symbol)
                if replacement is None:
                    return term
                return apply(replacement)
            return function(term.symbol, *(apply(child) for child in term.arguments))
        return FirstOrderLiteral(
            predicate=expr.predicate,
            negated=expr.negated,
            arguments=tuple(apply(term) for term in expr.arguments),
        )
    if isinstance(expr, _And):
        return _And(tuple(_substitute_expr(item, substitution) for item in expr.items))
    if isinstance(expr, _Or):
        return _Or(tuple(_substitute_expr(item, substitution) for item in expr.items))
    if isinstance(expr, _Forall):
        reduced = {k: v for k, v in substitution.items() if k != expr.name}
        return _Forall(expr.name, _substitute_expr(expr.body, reduced))
    if isinstance(expr, _Exists):
        reduced = {k: v for k, v in substitution.items() if k != expr.name}
        return _Exists(expr.name, _substitute_expr(expr.body, reduced))
    raise TypeError("Unknown clausification expression node.")


def _skolemize(
    expr: _Expr,
    universals: tuple[str, ...],
    used_symbols: set[str],
    skolem_symbols: list[str],
    skolem_dependencies: list[tuple[str, tuple[str, ...]]],
    skolem_bindings: list[tuple[str, str]],
) -> _Expr:
    if isinstance(expr, FirstOrderLiteral):
        return expr
    if isinstance(expr, _And):
        return _And(tuple(
            _skolemize(
                item, universals, used_symbols, skolem_symbols,
                skolem_dependencies, skolem_bindings
            )
            for item in expr.items
        ))
    if isinstance(expr, _Or):
        return _Or(tuple(
            _skolemize(
                item, universals, used_symbols, skolem_symbols,
                skolem_dependencies, skolem_bindings
            )
            for item in expr.items
        ))
    if isinstance(expr, _Forall):
        return _skolemize(
            expr.body, universals + (expr.name,), used_symbols, skolem_symbols,
            skolem_dependencies, skolem_bindings
        )
    if isinstance(expr, _Exists):
        index = len(skolem_symbols)
        name = f"skolem_{index}"
        while name in used_symbols:
            index += 1
            name = f"skolem_{index}"
        used_symbols.add(name)
        skolem_symbols.append(name)
        skolem_dependencies.append((name, universals))
        skolem_bindings.append((name, expr.name))
        replacement = function(
            name, *(variable(item) for item in universals)
        )
        return _skolemize(
            _substitute_expr(expr.body, {expr.name: replacement}),
            universals,
            used_symbols,
            skolem_symbols,
            skolem_dependencies,
            skolem_bindings,
        )
    raise TypeError("Unknown clausification expression node.")


def _literal_key(literal: FirstOrderLiteral) -> str:
    return json.dumps(
        literal.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    )


def _normalize_clause(literals: tuple[FirstOrderLiteral, ...]) -> _Clause | None:
    by_key: dict[tuple[str, tuple[Term, ...]], bool] = {}
    unique: dict[str, FirstOrderLiteral] = {}
    for literal in literals:
        atom = (literal.predicate, literal.arguments)
        previous = by_key.get(atom)
        if previous is not None and previous != literal.negated:
            return None
        by_key[atom] = literal.negated
        unique[_literal_key(literal)] = literal
    return tuple(unique[key] for key in sorted(unique))


def _to_cnf(
    expr: _Expr,
    *,
    max_clauses: int,
    max_literals: int,
    metrics: dict[str, int] | None = None,
) -> tuple[_Clause, ...]:
    if metrics is not None:
        metrics["cnf_recursive_calls"] += 1
    if isinstance(expr, FirstOrderLiteral):
        return ((expr,),)
    if isinstance(expr, _And):
        clauses: list[_Clause] = []
        for item in expr.items:
            clauses.extend(_to_cnf(
                item, max_clauses=max_clauses, max_literals=max_literals, metrics=metrics
            ))
            if len(clauses) > max_clauses:
                raise OverflowError("CNF clause budget exceeded.")
            if sum(len(clause) for clause in clauses) > max_literals:
                raise OverflowError("CNF literal budget exceeded.")
        return tuple(clauses)
    if isinstance(expr, _Or):
        result: tuple[_Clause, ...] | None = None
        for item in expr.items:
            right = _to_cnf(
                item, max_clauses=max_clauses, max_literals=max_literals, metrics=metrics
            )
            if not right:
                return ()
            if result is None:
                result = right
                continue
            if not result:
                return ()
            combined: list[_Clause] = []
            for left_clause in result:
                for right_clause in right:
                    if metrics is not None:
                        metrics["cnf_distribution_pairs"] += 1
                        metrics["cnf_normalization_calls"] += 1
                    normalized = _normalize_clause(left_clause + right_clause)
                    if normalized is not None:
                        combined.append(normalized)
                        if len(combined) > max_clauses:
                            raise OverflowError("CNF clause budget exceeded.")
                        if sum(len(clause) for clause in combined) > max_literals:
                            raise OverflowError("CNF literal budget exceeded.")
            result = tuple(dict.fromkeys(combined))
        assert result is not None
        if sum(len(clause) for clause in result) > max_literals:
            raise OverflowError("CNF literal budget exceeded.")
        return result
    raise ValueError("Quantifiers must be eliminated before CNF distribution.")


def _expression_node_count(expr: _Expr) -> int:
    if isinstance(expr, (_And, _Or)):
        return 1 + sum(_expression_node_count(item) for item in expr.items)
    if isinstance(expr, (_Forall, _Exists)):
        return 1 + _expression_node_count(expr.body)
    return 1


def clausify_first_order_formula(
    formula: FirstOrderFormula,
    *,
    max_clauses: int = 10_000,
    max_literals: int = 100_000,
) -> ClausificationResult:
    """Convert a first-order formula to equisatisfiable Skolem CNF.

    Existential quantifiers are replaced by fresh Skolem functions of all
    universal variables in scope. Universal quantifiers are then dropped.
    Distribution is bounded; exceeding either budget returns an explicit
    budget_exceeded result with no partial clause set.
    """
    if not isinstance(formula, FirstOrderFormula):
        raise TypeError("formula must be a FirstOrderFormula.")
    if not 1 <= max_clauses <= 100_000:
        raise ValueError("max_clauses must be between 1 and 100,000.")
    if not 1 <= max_literals <= 1_000_000:
        raise ValueError("max_literals must be between 1 and 1,000,000.")

    digest = _digest(formula)
    standardized: list[str] = []
    standardized_bindings: list[tuple[str, str]] = []
    fresh_names = _formula_symbols(formula)
    expression = _nnf(
        formula, False, {}, fresh_names, standardized, standardized_bindings
    )
    skolem_symbols: list[str] = []
    skolem_dependencies: list[tuple[str, tuple[str, ...]]] = []
    skolem_bindings: list[tuple[str, str]] = []
    skolemized = _skolemize(
        expression,
        (),
        set(fresh_names),
        skolem_symbols,
        skolem_dependencies,
        skolem_bindings,
    )
    metrics = {
        "cnf_recursive_calls": 0,
        "cnf_distribution_pairs": 0,
        "cnf_normalization_calls": 0,
    }
    expression_nodes_visited = _expression_node_count(skolemized)
    try:
        clauses = _to_cnf(
            skolemized,
            max_clauses=max_clauses,
            max_literals=max_literals,
            metrics=metrics,
        )
    except OverflowError as exc:
        return ClausificationResult(
            status="budget_exceeded",
            standardized_variables=tuple(standardized),
            skolem_symbols=tuple(skolem_symbols),
            skolem_dependencies=tuple(skolem_dependencies),
            standardized_variable_bindings=tuple(standardized_bindings),
            skolem_bindings=tuple(skolem_bindings),
            input_digest=digest,
            reason=str(exc),
            expression_nodes_visited=expression_nodes_visited,
            cnf_recursive_calls=metrics["cnf_recursive_calls"],
            cnf_distribution_pairs=metrics["cnf_distribution_pairs"],
            cnf_normalization_calls=metrics["cnf_normalization_calls"],
        )

    normalized: list[_Clause] = []
    for clause in clauses:
        metrics["cnf_normalization_calls"] += 1
        item = _normalize_clause(clause)
        if item is not None and item not in normalized:
            normalized.append(item)
    return ClausificationResult(
        status="complete",
        clauses=tuple(normalized),
        standardized_variables=tuple(standardized),
        skolem_symbols=tuple(skolem_symbols),
        skolem_dependencies=tuple(skolem_dependencies),
        standardized_variable_bindings=tuple(standardized_bindings),
        skolem_bindings=tuple(skolem_bindings),
        input_digest=digest,
        reason="Formula transformed to bounded Skolem CNF.",
        expression_nodes_visited=expression_nodes_visited,
        cnf_recursive_calls=metrics["cnf_recursive_calls"],
        cnf_distribution_pairs=metrics["cnf_distribution_pairs"],
        cnf_normalization_calls=metrics["cnf_normalization_calls"],
        output_clause_count=len(normalized),
        output_literal_count=sum(len(clause) for clause in normalized),
    )
