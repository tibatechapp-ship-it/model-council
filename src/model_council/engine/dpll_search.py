"""Deterministic DPLL search engine for propositional CNF satisfiability.

SAT answers include a model rechecked against every input clause. UNSAT means
the bounded DPLL search exhausted its decision tree; the trace is diagnostic,
not a separately checked formal proof certificate.
"""
from __future__ import annotations

from typing import Literal as TypingLiteral

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LogicLiteral(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    variable: str = Field(min_length=1, max_length=80)
    negated: bool = False


class LogicClause(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    literals: tuple[LogicLiteral, ...] = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_clause(self) -> LogicClause:
        seen: dict[str, bool] = {}
        for literal in self.literals:
            previous = seen.get(literal.variable)
            if previous is not None:
                if previous != literal.negated:
                    raise ValueError("A clause containing both polarities is tautological.")
                raise ValueError("Duplicate literals are not allowed in a clause.")
            seen[literal.variable] = literal.negated
        return self


class CNFProblem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    variables: tuple[str, ...] = Field(min_length=1, max_length=128)
    clauses: tuple[LogicClause, ...] = Field(max_length=2048)

    @model_validator(mode="after")
    def validate_problem(self) -> CNFProblem:
        if len(set(self.variables)) != len(self.variables):
            raise ValueError("CNF variables must be unique.")
        declared = set(self.variables)
        for clause in self.clauses:
            unknown = {item.variable for item in clause.literals} - declared
            if unknown:
                raise ValueError(f"Undeclared variables in CNF: {sorted(unknown)}")
        return self


class SearchEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: TypingLiteral["decision", "unit", "conflict", "backtrack", "solution"]
    variable: str | None = None
    value: bool | None = None
    detail: str


class SATSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TypingLiteral["sat", "unsat", "unknown"]
    model: dict[str, bool] | None = None
    decisions: int = Field(ge=0)
    propagations: int = Field(ge=0)
    conflicts: int = Field(ge=0)
    search_nodes: int = Field(ge=1)
    trace: tuple[SearchEvent, ...]
    assurance: TypingLiteral[
        "model_checked_against_all_clauses",
        "bounded_dpll_search_exhausted",
        "search_limit_reached",
    ]


class _SearchLimit(Exception):
    pass


class _Counters:
    def __init__(self, max_nodes: int) -> None:
        self.max_nodes = max_nodes
        self.nodes = 0
        self.decisions = 0
        self.propagations = 0
        self.conflicts = 0
        self.trace: list[SearchEvent] = []

    def visit(self) -> None:
        if self.nodes >= self.max_nodes:
            raise _SearchLimit
        self.nodes += 1


def _literal_value(literal: LogicLiteral, assignment: dict[str, bool]) -> bool | None:
    value = assignment.get(literal.variable)
    if value is None:
        return None
    return not value if literal.negated else value


def _clause_state(
    clause: LogicClause, assignment: dict[str, bool]
) -> tuple[bool, tuple[LogicLiteral, ...]]:
    remaining: list[LogicLiteral] = []
    for literal in clause.literals:
        value = _literal_value(literal, assignment)
        if value is True:
            return True, ()
        if value is None:
            remaining.append(literal)
    return False, tuple(remaining)


def _propagate(
    problem: CNFProblem,
    assignment: dict[str, bool],
    counters: _Counters,
) -> bool:
    """Apply unit propagation to a fixed point; return False on conflict."""
    changed = True
    while changed:
        changed = False
        for clause_index, clause in enumerate(problem.clauses):
            satisfied, remaining = _clause_state(clause, assignment)
            if satisfied:
                continue
            if not remaining:
                counters.conflicts += 1
                counters.trace.append(SearchEvent(
                    kind="conflict",
                    detail=f"Clause {clause_index} is false under current assignment.",
                ))
                return False
            if len(remaining) == 1:
                unit = remaining[0]
                value = not unit.negated
                existing = assignment.get(unit.variable)
                if existing is not None and existing != value:
                    counters.conflicts += 1
                    counters.trace.append(SearchEvent(
                        kind="conflict",
                        variable=unit.variable,
                        value=value,
                        detail=f"Unit clause {clause_index} conflicts with assignment.",
                    ))
                    return False
                if existing is None:
                    assignment[unit.variable] = value
                    counters.propagations += 1
                    counters.trace.append(SearchEvent(
                        kind="unit",
                        variable=unit.variable,
                        value=value,
                        detail=f"Unit propagation from clause {clause_index}.",
                    ))
                    changed = True
    return True


def _all_satisfied(problem: CNFProblem, assignment: dict[str, bool]) -> bool:
    return all(_clause_state(clause, assignment)[0] for clause in problem.clauses)


def _choose_variable(problem: CNFProblem, assignment: dict[str, bool]) -> str | None:
    unresolved: list[tuple[int, tuple[str, ...]]] = []
    for clause in problem.clauses:
        satisfied, remaining = _clause_state(clause, assignment)
        if not satisfied and remaining:
            names = tuple(sorted({item.variable for item in remaining}))
            unresolved.append((len(remaining), names))
    if not unresolved:
        return next((name for name in problem.variables if name not in assignment), None)
    _, candidates = min(unresolved, key=lambda item: (item[0], item[1]))
    return candidates[0]


def _search(
    problem: CNFProblem,
    assignment: dict[str, bool],
    counters: _Counters,
) -> dict[str, bool] | None:
    counters.visit()
    current = dict(assignment)
    if not _propagate(problem, current, counters):
        return None
    if _all_satisfied(problem, current):
        model = {
            name: current.get(name, False)
            for name in problem.variables
        }
        if not all(
            any(
                model[item.variable] != item.negated
                for item in clause.literals
            )
            for clause in problem.clauses
        ):
            raise RuntimeError("Internal SAT model validation failed.")
        counters.trace.append(SearchEvent(
            kind="solution",
            detail="Candidate assignment independently satisfies every input clause.",
        ))
        return model

    variable = _choose_variable(problem, current)
    if variable is None:
        return None
    for value in (False, True):
        counters.decisions += 1
        counters.trace.append(SearchEvent(
            kind="decision",
            variable=variable,
            value=value,
            detail="Deterministic DPLL branch; shortest unresolved clause first.",
        ))
        branch = dict(current)
        branch[variable] = value
        result = _search(problem, branch, counters)
        if result is not None:
            return result
        counters.trace.append(SearchEvent(
            kind="backtrack",
            variable=variable,
            value=value,
            detail="Branch exhausted without a satisfying assignment.",
        ))
    return None


def solve_cnf(
    problem: CNFProblem, *, max_search_nodes: int = 100_000
) -> SATSearchResult:
    """Run bounded deterministic DPLL and return SAT/UNSAT/UNKNOWN."""
    if not 1 <= max_search_nodes <= 1_000_000:
        raise ValueError("max_search_nodes must be between 1 and 1,000,000.")
    counters = _Counters(max_search_nodes)
    try:
        model = _search(problem, {}, counters)
    except _SearchLimit:
        return SATSearchResult(
            status="unknown",
            decisions=counters.decisions,
            propagations=counters.propagations,
            conflicts=counters.conflicts,
            search_nodes=counters.nodes,
            trace=tuple(counters.trace),
            assurance="search_limit_reached",
        )
    if model is None:
        return SATSearchResult(
            status="unsat",
            decisions=counters.decisions,
            propagations=counters.propagations,
            conflicts=counters.conflicts,
            search_nodes=counters.nodes,
            trace=tuple(counters.trace),
            assurance="bounded_dpll_search_exhausted",
        )
    return SATSearchResult(
        status="sat",
        model=model,
        decisions=counters.decisions,
        propagations=counters.propagations,
        conflicts=counters.conflicts,
        search_nodes=counters.nodes,
        trace=tuple(counters.trace),
        assurance="model_checked_against_all_clauses",
    )
