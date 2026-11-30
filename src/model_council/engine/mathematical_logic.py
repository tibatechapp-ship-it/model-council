"""Bounded, exhaustive propositional-logic reasoning primitives.

This module provides a small executable semantic kernel. It does not parse
natural language, implement first-order quantifiers, or certify informal proofs.
"""
from __future__ import annotations

from itertools import product
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator


LogicOperator = Literal["atom", "not", "and", "or", "implies", "iff"]


class LogicFormula(BaseModel):
    """Immutable propositional formula represented as a validated syntax tree."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    operator: LogicOperator
    symbol: str | None = Field(default=None, min_length=1, max_length=80)
    operands: tuple[LogicFormula, ...] = Field(default=(), max_length=256)

    @model_validator(mode="after")
    def validate_shape(self) -> LogicFormula:
        count = len(self.operands)
        if self.operator == "atom":
            if self.symbol is None or count:
                raise ValueError("An atom requires a symbol and no operands.")
        elif self.symbol is not None:
            raise ValueError("Only an atom may declare a symbol.")
        elif self.operator == "not" and count != 1:
            raise ValueError("Negation requires exactly one operand.")
        elif self.operator in {"implies", "iff"} and count != 2:
            raise ValueError(f"{self.operator} requires exactly two operands.")
        elif self.operator in {"and", "or"} and count < 2:
            raise ValueError(f"{self.operator} requires at least two operands.")

        stack = [(self, 1)]
        nodes = 0
        while stack:
            current, depth = stack.pop()
            nodes += 1
            if nodes > 256:
                raise ValueError("A formula may contain at most 256 nodes.")
            if depth > 64:
                raise ValueError("A formula may be at most 64 levels deep.")
            stack.extend((child, depth + 1) for child in current.operands)
        return self


class TruthRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assignment: tuple[StrictBool, ...]
    value: StrictBool


class TruthTableResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    variables: tuple[str, ...]
    rows: tuple[TruthRow, ...]
    classification: Literal["tautology", "contradiction", "contingent"]
    assurance: Literal["exhaustive_propositional_semantics"] = (
        "exhaustive_propositional_semantics"
    )


class EntailmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    variables: tuple[str, ...]
    checked_valuations: int = Field(ge=1, le=4096)
    countermodel: dict[str, bool] | None = None
    assurance: Literal["exhaustive_propositional_semantics"] = (
        "exhaustive_propositional_semantics"
    )


def atom(symbol: str) -> LogicFormula:
    return LogicFormula(operator="atom", symbol=symbol)


def negate(formula: LogicFormula) -> LogicFormula:
    return LogicFormula(operator="not", operands=(formula,))


def conjunction(*formulas: LogicFormula) -> LogicFormula:
    return LogicFormula(operator="and", operands=tuple(formulas))


def disjunction(*formulas: LogicFormula) -> LogicFormula:
    return LogicFormula(operator="or", operands=tuple(formulas))


def implies(left: LogicFormula, right: LogicFormula) -> LogicFormula:
    return LogicFormula(operator="implies", operands=(left, right))


def iff(left: LogicFormula, right: LogicFormula) -> LogicFormula:
    return LogicFormula(operator="iff", operands=(left, right))


def formula_symbols(formula: LogicFormula) -> tuple[str, ...]:
    symbols: set[str] = set()
    stack = [formula]
    while stack:
        current = stack.pop()
        if current.operator == "atom" and current.symbol is not None:
            symbols.add(current.symbol)
        stack.extend(current.operands)
    return tuple(sorted(symbols))


def evaluate_formula(
    formula: LogicFormula, assignment: dict[str, StrictBool]
) -> bool:
    """Evaluate a formula; missing symbols and non-boolean values fail closed."""
    required = set(formula_symbols(formula))
    if required - assignment.keys():
        raise ValueError(f"Missing truth assignments: {sorted(required - assignment.keys())}")
    if any(type(value) is not bool for value in assignment.values()):
        raise ValueError("Truth assignments must contain actual booleans.")

    def evaluate(node: LogicFormula) -> bool:
        op = node.operator
        if op == "atom":
            assert node.symbol is not None
            return assignment[node.symbol]
        values = tuple(evaluate(child) for child in node.operands)
        if op == "not":
            return not values[0]
        if op == "and":
            return all(values)
        if op == "or":
            return any(values)
        if op == "implies":
            return not values[0] or values[1]
        return values[0] == values[1]

    return evaluate(formula)


def truth_table(
    formula: LogicFormula, *, max_variables: int = 12
) -> TruthTableResult:
    """Enumerate every valuation, with a hard bound to avoid exponential abuse."""
    if not 0 <= max_variables <= 12:
        raise ValueError("max_variables must be between 0 and 12.")
    variables = formula_symbols(formula)
    if len(variables) > max_variables:
        raise ValueError(
            f"Formula has {len(variables)} variables; limit is {max_variables}."
        )
    rows = tuple(
        TruthRow(
            assignment=values,
            value=evaluate_formula(formula, dict(zip(variables, values, strict=True))),
        )
        for values in product((False, True), repeat=len(variables))
    )
    outcomes = {row.value for row in rows}
    classification = (
        "tautology" if outcomes == {True}
        else "contradiction" if outcomes == {False}
        else "contingent"
    )
    return TruthTableResult(
        variables=variables, rows=rows, classification=classification
    )


def check_entailment(
    premises: tuple[LogicFormula, ...],
    conclusion: LogicFormula,
    *,
    max_variables: int = 12,
) -> EntailmentResult:
    """Check semantic entailment and return a countermodel when it fails."""
    if not 0 <= max_variables <= 12:
        raise ValueError("max_variables must be between 0 and 12.")
    variables = tuple(sorted(
        set(conclusion_symbols := formula_symbols(conclusion)).union(
            *(set(formula_symbols(item)) for item in premises)
        )
    ))
    del conclusion_symbols
    if len(variables) > max_variables:
        raise ValueError(
            f"Argument has {len(variables)} variables; limit is {max_variables}."
        )
    checked = 0
    for values in product((False, True), repeat=len(variables)):
        assignment = dict(zip(variables, values, strict=True))
        checked += 1
        if all(evaluate_formula(item, assignment) for item in premises):
            if not evaluate_formula(conclusion, assignment):
                return EntailmentResult(
                    valid=False,
                    variables=variables,
                    checked_valuations=checked,
                    countermodel=assignment,
                )
    return EntailmentResult(
        valid=True, variables=variables, checked_valuations=checked
    )
