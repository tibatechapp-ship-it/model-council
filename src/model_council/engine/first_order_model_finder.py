"""Bounded finite-model search and independent model-certificate checking.

A checked finite model of the Skolemized clause set witnesses satisfiability.
It can refute entailment, but failure to find a finite model within configured
bounds is not evidence of unsatisfiability.
"""
from __future__ import annotations

import hashlib
import itertools
import json
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from model_council.engine.first_order_logic import FirstOrderLiteral, Term

EQUALITY = "="
Clause = tuple[FirstOrderLiteral, ...]


class FiniteFunctionInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str = Field(min_length=1, max_length=80)
    arity: int = Field(ge=0, le=64)
    values: tuple[int, ...] = Field(max_length=100_000)


class FinitePredicateInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str = Field(min_length=1, max_length=80)
    arity: int = Field(ge=0, le=64)
    truth_table: tuple[bool, ...] = Field(max_length=100_000)


class FiniteModelCertificate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    domain_size: int = Field(ge=1, le=64)
    functions: tuple[FiniteFunctionInterpretation, ...] = Field(max_length=512)
    predicates: tuple[FinitePredicateInterpretation, ...] = Field(max_length=512)


class FiniteModelVerification(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    checked_clauses: int = Field(ge=0)
    checked_assignments: int = Field(ge=0)
    reason: str


class FiniteModelSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["model_found", "no_model_within_bounds", "budget_exhausted"]
    certificate: FiniteModelCertificate | None = None
    candidates_checked: int = Field(ge=0)
    assurance: str


def _digest(clauses: tuple[Clause, ...]) -> str:
    payload = [
        [literal.model_dump(mode="json") for literal in clause]
        for clause in clauses
    ]
    encoded = json.dumps(
        payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _term_symbols(
    term: Term,
    functions: dict[tuple[str, int], None],
    variables: set[str],
) -> None:
    if term.kind == "variable":
        variables.add(term.symbol)
        return
    functions[(term.symbol, len(term.arguments))] = None
    for child in term.arguments:
        _term_symbols(child, functions, variables)


def _signature(
    clauses: tuple[Clause, ...],
) -> tuple[tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]:
    functions: dict[tuple[str, int], None] = {}
    predicates: dict[tuple[str, int], None] = {}
    for clause in clauses:
        for literal in clause:
            if literal.predicate == EQUALITY:
                if len(literal.arguments) != 2:
                    raise ValueError("Equality literals must have arity two.")
            else:
                predicates[(literal.predicate, len(literal.arguments))] = None
            variables: set[str] = set()
            for term in literal.arguments:
                _term_symbols(term, functions, variables)
    if len(functions) > 32 or len(predicates) > 32:
        raise ValueError("Finite model signature exceeds 32 symbols per kind.")
    return tuple(sorted(functions)), tuple(sorted(predicates))


def _tuple_index(values: tuple[int, ...], domain_size: int) -> int:
    index = 0
    for value in values:
        index = index * domain_size + value
    return index


def _evaluate_term(
    term: Term,
    assignment: Mapping[str, int],
    functions: Mapping[tuple[str, int], tuple[int, ...]],
    domain_size: int,
) -> int:
    if term.kind == "variable":
        return assignment[term.symbol]
    arguments = tuple(
        _evaluate_term(child, assignment, functions, domain_size)
        for child in term.arguments
    )
    table = functions[(term.symbol, len(term.arguments))]
    return table[_tuple_index(arguments, domain_size)]


def _clause_holds(
    clause: Clause,
    assignment: Mapping[str, int],
    functions: Mapping[tuple[str, int], tuple[int, ...]],
    predicates: Mapping[tuple[str, int], tuple[bool, ...]],
    domain_size: int,
) -> bool:
    for literal in clause:
        arguments = tuple(
            _evaluate_term(term, assignment, functions, domain_size)
            for term in literal.arguments
        )
        if literal.predicate == EQUALITY:
            atom = arguments[0] == arguments[1]
        else:
            atom = predicates[(literal.predicate, len(arguments))][
                _tuple_index(arguments, domain_size)
            ]
        if atom != literal.negated:
            return True
    return False


def _clauses_hold(
    clauses: tuple[Clause, ...],
    functions: Mapping[tuple[str, int], tuple[int, ...]],
    predicates: Mapping[tuple[str, int], tuple[bool, ...]],
    domain_size: int,
    *,
    max_assignment_checks: int,
) -> tuple[bool, int, bool]:
    checked = 0
    for clause in clauses:
        variables: set[str] = set()
        function_symbols: dict[tuple[str, int], None] = {}
        for literal in clause:
            for term in literal.arguments:
                _term_symbols(term, function_symbols, variables)
        names = tuple(sorted(variables))
        for values in itertools.product(range(domain_size), repeat=len(names)):
            assignment = dict(zip(names, values, strict=True))
            if checked >= max_assignment_checks:
                return False, checked, True
            checked += 1
            if not _clause_holds(
                clause, assignment, functions, predicates, domain_size
            ):
                return False, checked, False
    return True, checked, False


def _verify_digest(clauses: tuple[Clause, ...]) -> str:
    """Recompute the certificate binding without the search digest helper."""
    serialized = [
        [literal.model_dump(mode="json") for literal in clause]
        for clause in clauses
    ]
    canonical = json.dumps(
        serialized, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _verify_signature(
    clauses: tuple[Clause, ...],
) -> tuple[tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]:
    """Derive the complete function/predicate signature independently."""
    function_symbols: set[tuple[str, int]] = set()
    predicate_symbols: set[tuple[str, int]] = set()
    for clause in clauses:
        for literal in clause:
            arity = len(literal.arguments)
            if literal.predicate == EQUALITY:
                if arity != 2:
                    raise ValueError("Equality literals must have arity two.")
            else:
                predicate_symbols.add((literal.predicate, arity))
            pending = list(literal.arguments)
            while pending:
                term = pending.pop()
                if term.kind == "function":
                    function_symbols.add((term.symbol, len(term.arguments)))
                    pending.extend(term.arguments)
    if len(function_symbols) > 32 or len(predicate_symbols) > 32:
        raise ValueError("Finite model signature exceeds 32 symbols per kind.")
    return tuple(sorted(function_symbols)), tuple(sorted(predicate_symbols))


def _verify_tuple_index(values: tuple[int, ...], domain_size: int) -> int:
    """Independent row-major index calculation for certificate replay."""
    result = 0
    for value in values:
        result = result * domain_size + value
    return result


def _verify_term_value(
    term: Term,
    assignment: Mapping[str, int],
    functions: Mapping[tuple[str, int], tuple[int, ...]],
    domain_size: int,
) -> int:
    """Evaluate a term with a verifier-only iterative traversal."""
    pending: list[tuple[Term, bool]] = [(term, False)]
    values: dict[int, int] = {}
    while pending:
        current, visited = pending.pop()
        identity = id(current)
        if current.kind == "variable":
            values[identity] = assignment[current.symbol]
            continue
        if not visited:
            pending.append((current, True))
            pending.extend((child, False) for child in current.arguments)
            continue
        arguments = tuple(values[id(child)] for child in current.arguments)
        table = functions[(current.symbol, len(current.arguments))]
        values[identity] = table[_verify_tuple_index(arguments, domain_size)]
    return values[id(term)]


def _verify_clause_holds(
    clause: Clause,
    assignment: Mapping[str, int],
    functions: Mapping[tuple[str, int], tuple[int, ...]],
    predicates: Mapping[tuple[str, int], tuple[bool, ...]],
    domain_size: int,
) -> bool:
    """Check one clause without calling the candidate-search evaluator."""
    for literal in clause:
        values = tuple(
            _verify_term_value(term, assignment, functions, domain_size)
            for term in literal.arguments
        )
        if literal.predicate == EQUALITY:
            atom_is_true = values[0] == values[1]
        else:
            truth_table = predicates[(literal.predicate, len(values))]
            atom_is_true = truth_table[_verify_tuple_index(values, domain_size)]
        literal_is_true = not atom_is_true if literal.negated else atom_is_true
        if literal_is_true:
            return True
    return False


def _verify_clauses_hold(
    clauses: tuple[Clause, ...],
    functions: Mapping[tuple[str, int], tuple[int, ...]],
    predicates: Mapping[tuple[str, int], tuple[bool, ...]],
    domain_size: int,
    *,
    max_assignment_checks: int,
) -> tuple[bool, int, bool]:
    """Replay all universal assignments using verifier-only evaluation."""
    checked = 0
    for clause in clauses:
        variables: set[str] = set()
        pending = [term for literal in clause for term in literal.arguments]
        while pending:
            term = pending.pop()
            if term.kind == "variable":
                variables.add(term.symbol)
            else:
                pending.extend(term.arguments)
        variable_names = tuple(sorted(variables))
        for assignment_values in itertools.product(
            range(domain_size), repeat=len(variable_names)
        ):
            if checked >= max_assignment_checks:
                return False, checked, True
            checked += 1
            assignment = dict(zip(variable_names, assignment_values, strict=True))
            if not _verify_clause_holds(
                clause, assignment, functions, predicates, domain_size
            ):
                return False, checked, False
    return True, checked, False


def verify_finite_model(
    clauses: tuple[Clause, ...],
    certificate: FiniteModelCertificate,
    *,
    max_assignment_checks: int = 100_000,
) -> FiniteModelVerification:
    """Independently check a complete finite interpretation against every clause."""
    if not 1 <= max_assignment_checks <= 10_000_000:
        return FiniteModelVerification(
            valid=False,
            checked_clauses=0,
            checked_assignments=0,
            reason="The independent checker assignment budget is invalid.",
        )
    try:
        if certificate.input_digest != _verify_digest(clauses):
            return FiniteModelVerification(
                valid=False, checked_clauses=0, checked_assignments=0,
                reason="Input clause digest does not match the model certificate.",
            )
        function_signatures, predicate_signatures = _verify_signature(clauses)
        function_items = {
            (item.symbol, item.arity): item.values
            for item in certificate.functions
        }
        predicate_items = {
            (item.symbol, item.arity): item.truth_table
            for item in certificate.predicates
        }
        if len(function_items) != len(certificate.functions):
            raise ValueError("Duplicate function interpretation.")
        if len(predicate_items) != len(certificate.predicates):
            raise ValueError("Duplicate predicate interpretation.")
        if set(function_items) != set(function_signatures):
            raise ValueError("Function signature is incomplete or contains extras.")
        if set(predicate_items) != set(predicate_signatures):
            raise ValueError("Predicate signature is incomplete or contains extras.")
        domain_size = certificate.domain_size
        expected_functions = {
            signature: domain_size ** signature[1]
            for signature in function_signatures
        }
        expected_predicates = {
            signature: domain_size ** signature[1]
            for signature in predicate_signatures
        }
        for signature, values in function_items.items():
            if len(values) != expected_functions[signature]:
                raise ValueError("Function table has the wrong size.")
            if any(
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
                or value >= domain_size
                for value in values
            ):
                raise ValueError("Function table contains an invalid domain value.")
        for signature, values in predicate_items.items():
            if len(values) != expected_predicates[signature]:
                raise ValueError("Predicate table has the wrong size.")
            if any(not isinstance(value, bool) for value in values):
                raise ValueError("Predicate truth table contains a non-boolean.")
        holds, assignments, budget_exceeded = _verify_clauses_hold(
            clauses,
            function_items,
            predicate_items,
            domain_size,
            max_assignment_checks=max_assignment_checks,
        )
        if budget_exceeded:
            return FiniteModelVerification(
                valid=False,
                checked_clauses=0,
                checked_assignments=assignments,
                reason="Independent model checking exceeded its assignment budget.",
            )
        if not holds:
            return FiniteModelVerification(
                valid=False, checked_clauses=0, checked_assignments=assignments,
                reason="The supplied interpretation falsifies at least one clause.",
            )
        return FiniteModelVerification(
            valid=True,
            checked_clauses=len(clauses),
            checked_assignments=assignments,
            reason="Every clause holds for every assignment over the finite domain.",
        )
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError) as exc:
        return FiniteModelVerification(
            valid=False, checked_clauses=0, checked_assignments=0,
            reason=f"Invalid finite-model certificate: {exc}",
        )


def _enumerate_domain(
    clauses: tuple[Clause, ...],
    digest: str,
    domain_size: int,
    descriptors: list[tuple[str, str, int]],
    *,
    max_interpretations: int,
    max_assignment_checks: int,
    candidates_checked: int,
    assignment_checks_used: int,
) -> tuple[FiniteModelCertificate | None, int, bool, bool, int]:
    chosen_functions: dict[tuple[str, int], tuple[int, ...]] = {}
    chosen_predicates: dict[tuple[str, int], tuple[bool, ...]] = {}
    found: FiniteModelCertificate | None = None
    exhausted = False
    assignment_budget_exceeded = False

    def visit(position: int) -> None:
        nonlocal candidates_checked, found, exhausted, assignment_budget_exceeded
        nonlocal assignment_checks_used
        if found is not None or exhausted:
            return
        if position == len(descriptors):
            if candidates_checked >= max_interpretations:
                exhausted = True
                return
            remaining_checks = max_assignment_checks - assignment_checks_used
            if remaining_checks <= 0:
                exhausted = True
                assignment_budget_exceeded = True
                return
            candidates_checked += 1
            holds, checked, assignment_budget_exceeded = _clauses_hold(
                clauses,
                chosen_functions,
                chosen_predicates,
                domain_size,
                max_assignment_checks=remaining_checks,
            )
            assignment_checks_used += checked
            if assignment_budget_exceeded:
                exhausted = True
                return
            if holds:
                found = FiniteModelCertificate(
                    input_digest=digest,
                    domain_size=domain_size,
                    functions=tuple(
                        FiniteFunctionInterpretation(
                            symbol=symbol, arity=arity, values=values
                        )
                        for (symbol, arity), values
                        in sorted(chosen_functions.items())
                    ),
                    predicates=tuple(
                        FinitePredicateInterpretation(
                            symbol=symbol, arity=arity, truth_table=values
                        )
                        for (symbol, arity), values
                        in sorted(chosen_predicates.items())
                    ),
                )
            return

        kind, symbol, arity = descriptors[position]
        table_size = domain_size ** arity
        key = (symbol, arity)
        if kind == "function":
            for table in itertools.product(range(domain_size), repeat=table_size):
                chosen_functions[key] = tuple(table)
                visit(position + 1)
                if found is not None or exhausted:
                    break
            chosen_functions.pop(key, None)
        else:
            for table in itertools.product((False, True), repeat=table_size):
                chosen_predicates[key] = tuple(table)
                visit(position + 1)
                if found is not None or exhausted:
                    break
            chosen_predicates.pop(key, None)

    visit(0)
    return (
        found, candidates_checked, exhausted, assignment_budget_exceeded,
        assignment_checks_used,
    )


def find_finite_first_order_model(
    clauses: tuple[Clause, ...],
    *,
    max_domain_size: int = 2,
    max_interpretations: int = 20_000,
    max_assignment_checks: int = 100_000,
) -> FiniteModelSearchResult:
    """Enumerate finite structures under explicit domain and candidate budgets."""
    if not 1 <= max_domain_size <= 5:
        raise ValueError("max_domain_size must be between 1 and 5.")
    if not 1 <= max_interpretations <= 1_000_000:
        raise ValueError("max_interpretations must be between 1 and 1,000,000.")
    if not 1 <= max_assignment_checks <= 10_000_000:
        raise ValueError("max_assignment_checks must be between 1 and 10,000,000.")
    function_signatures, predicate_signatures = _signature(clauses)
    candidates_checked = 0
    assignment_checks_used = 0
    digest = _digest(clauses)

    for domain_size in range(1, max_domain_size + 1):
        if any(
            domain_size ** arity > 10_000
            for _, arity in function_signatures + predicate_signatures
        ):
            return FiniteModelSearchResult(
                status="budget_exhausted",
                candidates_checked=candidates_checked,
                assurance=(
                    "A function or predicate table exceeded the 10,000-cell "
                    "representation bound."
                ),
            )
        descriptors = [
            ("function", symbol, arity)
            for symbol, arity in function_signatures
        ] + [
            ("predicate", symbol, arity)
            for symbol, arity in predicate_signatures
        ]
        descriptors.sort(key=lambda item: (item[0], item[1], item[2]))
        (
            found, candidates_checked, exhausted, assignment_budget_exceeded,
            assignment_checks_used,
        ) = _enumerate_domain(
            clauses,
            digest,
            domain_size,
            descriptors,
            max_interpretations=max_interpretations,
            max_assignment_checks=max_assignment_checks,
            candidates_checked=candidates_checked,
            assignment_checks_used=assignment_checks_used,
        )
        if found is not None:
            return FiniteModelSearchResult(
                status="model_found",
                certificate=found,
                candidates_checked=candidates_checked,
                assurance=(
                    "A finite structure satisfying every input clause was found; "
                    "independent replay is still required."
                ),
            )
        if exhausted:
            reason = (
                "The clause-assignment budget was reached."
                if assignment_budget_exceeded
                else "The interpretation budget was reached."
            )
            return FiniteModelSearchResult(
                status="budget_exhausted",
                candidates_checked=candidates_checked,
                assurance=reason + " No conclusion about satisfiability follows.",
            )

    return FiniteModelSearchResult(
        status="no_model_within_bounds",
        candidates_checked=candidates_checked,
        assurance=(
            "All finite structures up to the configured domain size were checked. "
            "This does not prove that no larger or infinite model exists."
        ),
    )
